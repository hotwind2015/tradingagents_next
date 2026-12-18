"""run 目录进程锁。

同一 run 目录同一时间只允许一个活动的 ``run`` / ``run --resume`` 进程。
锁基于操作系统文件锁（POSIX ``fcntl.flock`` / Windows ``msvcrt.locking``），
进程异常退出时由操作系统自动释放，因此不需要额外的残留锁清理流程。

``adjust`` 通过尝试获取同一把锁判断该 run 是否正在执行：获取失败说明有活动
进程，应拒绝修正；获取成功说明没有活动进程，可以安全失效下游缓存。锁文件
``.run.lock`` 本身不保存业务数据，PID、启动时间和命令行等诊断信息单独写入
``.run.lock.info``。
"""

from __future__ import annotations

import atexit
import json
import os
import socket
import sys
from datetime import datetime
from pathlib import Path
from typing import IO, Any

from tradingagents.utils import get_i18n

LOCK_FILENAME = ".run.lock"
LOCK_INFO_FILENAME = ".run.lock.info"


class RunLockedError(RuntimeError):
    """目标 run 正被另一个进程占用。"""

    def __init__(self, run_dir: str | Path, holder: dict[str, Any] | None = None):
        self.run_dir = Path(run_dir)
        self.run_id = self.run_dir.name
        self.holder = holder or {}
        i18n = get_i18n()
        message = i18n.t("errors.run_locked", run_id=self.run_id)
        if self.holder:
            message += f" ({self.describe_holder()})"
        super().__init__(message)

    def describe_holder(self) -> str:
        """返回锁持有者的简短诊断信息。"""
        if not self.holder:
            return ""
        parts = []
        if self.holder.get("pid"):
            parts.append(f"pid={self.holder['pid']}")
        if self.holder.get("host"):
            parts.append(f"host={self.holder['host']}")
        if self.holder.get("started_at"):
            parts.append(f"started_at={self.holder['started_at']}")
        return ", ".join(parts)


def _lock_exclusive(file_obj: IO[str]) -> None:
    """对已打开的文件尝试获取非阻塞排他锁。"""
    if os.name == "nt":
        import msvcrt

        file_obj.seek(0)
        msvcrt.locking(file_obj.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(file_obj.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(file_obj: IO[str]) -> None:
    """释放 ``_lock_exclusive`` 获取的锁。"""
    if os.name == "nt":
        import msvcrt

        file_obj.seek(0)
        msvcrt.locking(file_obj.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(file_obj.fileno(), fcntl.LOCK_UN)


def _current_holder() -> dict[str, Any]:
    command = " ".join(sys.argv)
    if len(command) > 240:
        command = command[:237] + "..."
    return {
        "pid": os.getpid(),
        "host": socket.gethostname(),
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "command": command,
    }


def read_lock_holder(run_dir: str | Path) -> dict[str, Any]:
    """读取锁持有者诊断信息；不存在或无法解析时返回空字典。

    诊断信息单独存放在 ``.run.lock.info``，因为 Windows 的字区间锁会阻止
    其他进程读取被锁定的 ``.run.lock`` 内容。
    """
    path = Path(run_dir) / LOCK_INFO_FILENAME
    try:
        payload = json.loads(path.read_text(encoding="utf-8") or "{}")
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def append_run_log(
    run_dir: str | Path,
    message: str,
    *,
    logger_name: str = "tradingagents",
    level: str = "ERROR",
    create: bool = False,
) -> None:
    """在日志系统初始化前/外，把并发事件追加到 ``run.log``。"""
    path = Path(run_dir)
    if not path.exists():
        if not create:
            return
        path.mkdir(parents=True, exist_ok=True)
    try:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S,%f")[:-3]
        with (path / "run.log").open("a", encoding="utf-8") as handle:
            handle.write(f"{timestamp} [{level}] {logger_name}: {message}\n")
    except OSError:
        # 日志写入失败不应掩盖真正的并发错误。
        pass


class RunLock:
    """一个 run 目录的进程锁。

    ``create=True`` 用于新建 run：允许创建运行目录。
    ``create=False`` 用于 ``adjust`` 等只读场景：目录不存在时抛出
    ``FileNotFoundError``，不会意外创建空 run。
    """

    def __init__(self, run_dir: str | Path, *, create: bool = False):
        self.run_dir = Path(run_dir)
        self.path = self.run_dir / LOCK_FILENAME
        self.info_path = self.run_dir / LOCK_INFO_FILENAME
        self._create = create
        self._file: IO[str] | None = None
        self._atexit_registered = False

    def acquire(self) -> "RunLock":
        """获取锁；失败时抛出 ``RunLockedError``。"""
        if self._file is not None:
            return self
        if self._create:
            self.run_dir.mkdir(parents=True, exist_ok=True)
        if not self.run_dir.exists():
            raise FileNotFoundError(
                get_i18n().t("errors.run_dir_not_found", path=self.run_dir)
            )

        file_obj = self.path.open("a+", encoding="utf-8")
        try:
            _lock_exclusive(file_obj)
        except OSError as exc:
            file_obj.close()
            raise RunLockedError(self.run_dir, read_lock_holder(self.run_dir)) from exc

        self._file = file_obj
        self._write_metadata()
        if not self._atexit_registered:
            atexit.register(self.release)
            self._atexit_registered = True
        return self

    def _write_metadata(self) -> None:
        holder = _current_holder()
        try:
            self.info_path.write_text(
                json.dumps(holder, ensure_ascii=False), encoding="utf-8"
            )
        except OSError:
            # 诊断信息写入失败不应阻断锁本身。
            pass

    def release(self) -> None:
        """释放锁；重复调用安全。"""
        file_obj = self._file
        if file_obj is None:
            return
        self._file = None
        try:
            _unlock(file_obj)
        finally:
            file_obj.close()
            try:
                self.info_path.unlink()
            except OSError:
                pass

    @property
    def acquired(self) -> bool:
        return self._file is not None

    def __enter__(self) -> "RunLock":
        return self.acquire()

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.release()
