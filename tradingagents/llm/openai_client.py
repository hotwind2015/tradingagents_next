from __future__ import annotations

import logging
import time
import threading
from typing import Any

from openai import OpenAI

from tradingagents.config.settings import get_env_settings
from tradingagents.llm.base import LLMClient
from tradingagents.llm.rate_limiter import get_global_limiter, set_global_rpm
from tradingagents.utils import get_i18n

logger = logging.getLogger("tradingagents.llm")


class OpenAICompatibleClient(LLMClient):

    llm_id = "openai"
    
    # 请求计数（保留用于监控）
    _request_count = 0
    _request_count_lock = threading.Lock()
    
    def __init__(self, **kwargs):
        settings = get_env_settings()
        
        # 优先级：kwargs > 环境变量
        api_key = kwargs.get("api_key") or (settings.llm_api_key.get_secret_value() if settings.llm_api_key else None)
        base_url = kwargs.get("base_url") or settings.llm_base_url
        organization = kwargs.get("organization")
        
        # Rate limiting 配置（NVIDIA free tier: 40 RPM，建议 30-35 留余量）
        rpm = kwargs.get("rpm") or 30
        self._limiter = get_global_limiter(rpm)
        
        self.max_retries = kwargs.get("max_retries", 5)  # 增加重试次数
        self.retry_delay = kwargs.get("retry_delay", 30)  # 基础延迟 30s
        self.request_timeout = kwargs.get("request_timeout", 120)  # 增加到 120s
        self.max_tokens = kwargs.get("max_tokens", 1500)  # 减少输出长度加速响应
        
        if not api_key:
            error_msg = get_i18n().t("errors.llm_api_key_missing")
            logger.error(error_msg)
            raise ValueError(error_msg)
            
        client_kwargs = {
            "api_key": api_key, 
            "base_url": base_url,
            "timeout": self.request_timeout,
            "max_retries": 0,  # 我们自己处理重试
        }
        if organization:
            client_kwargs["organization"] = organization
            
        self.client = OpenAI(**client_kwargs)
        self.default_model = kwargs.get("model") or settings.llm_model

    def _throttle_request(self):
        """使用 RPM 限流器"""
        self._limiter.wait()
        
        with self._request_count_lock:
            OpenAICompatibleClient._request_count += 1
            count = OpenAICompatibleClient._request_count
            logger.debug(f"LLM 请求计数: {count}")

    @classmethod
    def get_request_count(cls) -> int:
        """获取总请求数"""
        with cls._request_count_lock:
            return cls._request_count
    
    @classmethod
    def reset_request_count(cls) -> None:
        """重置请求计数"""
        with cls._request_count_lock:
            cls._request_count = 0

    def invoke(self, prompt: str, model_config: dict[str, Any]) -> str:
        # 优先级：配方模型配置 > 环境变量(TRADINGAGENTS_LLM_MODEL) > 代码默认值
        model_name = model_config.get("model") or self.default_model

        i18n = get_i18n()
        
        logger.info(i18n.t("run.calling_llm", model_name=model_name))
        
        messages = model_config.get("messages", [{"role": "user", "content": prompt}])
        temperature = model_config.get("temperature", 0.2)
        max_tokens = model_config.get("max_tokens", self.max_tokens)
        tools = model_config.get("tools")
        
        last_exception = None
        for attempt in range(self.max_retries + 1):
            try:
                self._throttle_request()
                
                kwargs = {
                    "model": model_name,
                    "messages": messages,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                }
                if tools:
                    kwargs["tools"] = tools
                
                response = self.client.chat.completions.create(**kwargs)
                return response.choices[0].message.content or ""
            except Exception as e:
                last_exception = e
                error_str = str(e)
                
                # 判断是否为可重试的错误
                is_retryable = (
                    "429" in error_str or 
                    "RateLimit" in error_str or 
                    "rate_limit" in error_str.lower() or
                    "503" in error_str or
                    "502" in error_str or
                    "504" in error_str
                )
                
                if is_retryable and attempt < self.max_retries:
                    wait_time = self.retry_delay * (2 ** attempt)  # 指数退避
                    logger.warning(f"LLM 调用限流/错误，等待 {wait_time}s 后重试 (尝试 {attempt + 1}/{self.max_retries}): {e}")
                    time.sleep(wait_time)
                    continue
                else:
                    logger.error(f"LLM 调用失败: {e}")
                    raise
        
        # 理论上不会到达这里
        raise last_exception