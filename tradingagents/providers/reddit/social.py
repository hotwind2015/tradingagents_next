"""Reddit Social Sentiment Provider.

Provides:
- sentiment_social_reddit: Reddit posts mentioning a ticker
"""

from __future__ import annotations

import html
import json
import logging
import random
import re
import time
from datetime import UTC, datetime, timedelta
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from tradingagents.providers.base import DataRequest, RawEvidence

logger = logging.getLogger(__name__)

_ARCTIC_SHIFT = "https://arctic-shift.photon-reddit.com/api/posts/search?{qs}"
_UA = "tradingagents/0.2 (+https://github.com/TauricResearch/TradingAgents)"
_POST_FIELDS = "id,created_utc,title,selftext,subreddit,score,num_comments"

# Default subreddits ordered roughly by signal density for ticker-specific discussion
DEFAULT_SUBREDDITS = ("wallstreetbets", "stocks", "investing")

# Crypto is discussed in crypto communities
CRYPTO_SUBREDDITS = ("CryptoCurrency", "CryptoMarkets")
_COIN_SUBREDDITS = {"BTC": "Bitcoin", "ETH": "ethereum", "SOL": "solana"}

_FEED_PAGE = 100
_SCREEN_CHARS = 1000
_SEARCH_LOOKBACK = timedelta(days=7)

_RETRY_FALLBACK_SECONDS = 60.0


def _jitter(seconds: float, frac: float = 0.2) -> float:
    return seconds * (1.0 + random.uniform(-frac, frac))


def _retry_after_seconds(exc: HTTPError) -> float | None:
    try:
        val = exc.headers.get("Retry-After") if getattr(exc, "headers", None) else None
        return min(float(val), 60.0) if val is not None else None
    except (ValueError, TypeError, AttributeError):
        return None


def _strip_html(content: str) -> str:
    if not content:
        return ""
    if "<!-- SC_OFF -->" in content and "<!-- SC_ON -->" in content:
        content = content.split("<!-- SC_OFF -->")[1].split("<!-- SC_ON -->")[0]
    text = re.sub(r"<[^>]+>", " ", content)
    return " ".join(html.unescape(text).split())


def subreddits_for(ticker: str) -> tuple[str, ...]:
    """The subreddits searched for ticker: crypto communities for a crypto pair."""
    base = crypto_base(ticker)
    if not base:
        return DEFAULT_SUBREDDITS
    coin = _COIN_SUBREDDITS.get(base)
    return ((coin,) if coin else ()) + CRYPTO_SUBREDDITS


def crypto_base(ticker: str) -> str | None:
    """Extract crypto base from ticker (e.g., BTC-USD -> BTC)."""
    if not isinstance(ticker, str):
        return None
    compact = ticker.strip().upper().rstrip("+").replace("-", "")
    for quote in ("USDT", "USDC", "USD"):
        if compact.endswith(quote):
            base = compact[: -len(quote)]
            return base if base in {"BTC", "ETH", "SOL", "XRP", "ADA", "DOGE", "LTC", "BCH", "DOT", "AVAX", "LINK"} else None
    return None


def _in_window(created, start_dt, end_dt):
    if created is None:
        return False
    return start_dt.date() <= created.date() <= end_dt.date()


def _within_window(posts, start_date, end_date):
    """Keep only posts published in [start_date, end_date] (look-ahead safe)."""
    if not (start_date and end_date):
        return posts
    start_dt = datetime.strptime(start_date, "%Y-%m-%d")
    end_dt = datetime.strptime(end_date, "%Y-%m-%d")
    return [p for p in posts if _in_window(_posted_at(p), start_dt, end_dt)]


def _posted_at(post) -> datetime | None:
    """A post's created_utc epoch as a UTC datetime, or None when missing."""
    ts = post.get("created_utc")
    return datetime.fromtimestamp(ts, tz=UTC) if ts else None


def _coverage_dates(posts) -> list:
    dates = [_posted_at(p) for p in posts]
    if len(posts) < _FEED_PAGE:
        dates.append(datetime.now(UTC) - _SEARCH_LOOKBACK)
    return dates


def _match_terms(ticker: str) -> set[str]:
    """Terms used for local ticker matching against post title/selftext."""
    raw = (ticker or "").strip().casefold()
    terms = {raw} if raw else set()
    upper = raw.upper()
    for suffix in (".SZ", ".SH", ".BJ"):
        if upper.endswith(suffix):
            terms.add(raw[: -len(suffix)])
    base = crypto_base(ticker)
    if base:
        terms.add(base.casefold())
    return terms


def _ticker_matches(text: str | None, terms: set[str]) -> bool:
    if not text or not terms:
        return False
    folded = text.casefold()
    return any(term in folded for term in terms)


def _primary_search_term(ticker: str) -> str:
    raw = (ticker or "").strip().upper()
    for suffix in (".SZ", ".SH", ".BJ"):
        if raw.endswith(suffix):
            return raw[: -len(suffix)]
    base = crypto_base(ticker)
    return base or raw


def _apply_window(posts: list[dict], start_date: str | None, end_date: str | None) -> list[dict]:
    if start_date and end_date:
        return _within_window(posts, start_date, end_date)
    if not start_date:
        cutoff = datetime.now(UTC) - _SEARCH_LOOKBACK
        return [
            post
            for post in posts
            if post.get("created_utc")
            and datetime.fromtimestamp(post["created_utc"], tz=UTC) >= cutoff
        ]
    return posts


def _request_arctic(
    params: dict,
    sub: str,
    ticker: str,
    timeout: float,
    _retry: bool = True,
    quiet: bool = False,
) -> list[dict] | None:
    url = _ARCTIC_SHIFT.format(qs=urlencode(params))
    req = Request(url, headers={"User-Agent": _UA, "Accept": "application/json"})
    try:
        with urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read())
    except HTTPError as exc:
        if exc.code == 429 and _retry:
            retry_after = _retry_after_seconds(exc)
            wait = (
                retry_after
                if retry_after is not None
                else _jitter(_RETRY_FALLBACK_SECONDS)
            )
            logger.warning(
                "Arctic Shift 429 for r/%s · %s — backing off %.1fs then retrying once",
                sub,
                ticker,
                wait,
            )
            time.sleep(wait)
            return _request_arctic(
                params, sub, ticker, timeout, _retry=False, quiet=quiet
            )
        if not quiet:
            logger.warning(
                "Arctic Shift fetch failed for r/%s · %s: %s", sub, ticker, exc
            )
        return None
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        if _retry and isinstance(exc, OSError):
            logger.warning(
                "Arctic Shift transport error for r/%s · %s: %s — retrying once",
                sub,
                ticker,
                exc,
            )
            time.sleep(1.0)
            return _request_arctic(
                params, sub, ticker, timeout, _retry=False, quiet=quiet
            )
        if not quiet:
            logger.warning(
                "Arctic Shift fetch failed for r/%s · %s: %s", sub, ticker, exc
            )
        return None

    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        logger.warning(
            "Arctic Shift returned an unexpected payload for r/%s · %s",
            sub,
            ticker,
        )
        return None
    return rows


def _filter_posts(rows: list[dict], ticker: str, sub: str) -> list[dict]:
    terms = _match_terms(ticker)
    posts = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if not (
            _ticker_matches(row.get("title"), terms)
            or _ticker_matches(row.get("selftext"), terms)
        ):
            continue
        posts.append(
            {
                "title": row.get("title") or "",
                "created_utc": row.get("created_utc"),
                "selftext": _strip_html(row.get("selftext") or ""),
                "subreddit": row.get("subreddit") or sub,
                "score": row.get("score"),
                "num_comments": row.get("num_comments"),
            }
        )
    return posts


def _fetch_subreddit_posts(
    ticker: str,
    sub: str,
    limit: int,
    timeout: float,
    start_date: str | None = None,
    end_date: str | None = None,
    _retry: bool = True,
) -> list[dict] | None:
    base_params = {
        "subreddit": sub,
        "sort": "desc",
        "limit": max(1, min(int(limit), _FEED_PAGE)),
        "fields": _POST_FIELDS,
    }
    if start_date:
        base_params["after"] = start_date
    else:
        base_params["after"] = "7d"
    if end_date:
        base_params["before"] = end_date

    # Prefer Reddit's title search; it is much more specific than scanning
    # recent posts. Fall back to recent posts when the endpoint rejects
    # keyword search for a busy subreddit.
    term = _primary_search_term(ticker)
    if term:
        title_rows = _request_arctic(
            {**base_params, "title": term},
            sub,
            ticker,
            timeout,
            _retry,
            quiet=True,
        )
        if title_rows:
            filtered = _apply_window(
                _filter_posts(title_rows, ticker, sub),
                start_date,
                end_date,
            )
            if filtered:
                return filtered

    recent_params = dict(base_params)
    has_date_filter = "after" in recent_params or "before" in recent_params
    recent_rows = _request_arctic(
        recent_params, sub, ticker, timeout, _retry, quiet=has_date_filter
    )
    if recent_rows is None and has_date_filter:
        # Some very active subreddits reject date filters. Fall back to the
        # latest page and apply the date window locally.
        relaxed_params = {
            key: value
            for key, value in recent_params.items()
            if key not in {"after", "before"}
        }
        recent_rows = _request_arctic(
            relaxed_params, sub, ticker, timeout, _retry
        )
    if recent_rows is None:
        return None
    return _apply_window(
        _filter_posts(recent_rows, ticker, sub),
        start_date,
        end_date,
    )


class RedditSocialProvider:
    """Reddit social sentiment provider."""
    
    provider_id = "reddit_social"
    provides = {"sentiment_social_reddit"}
    plugin_type = "provider"

    def __init__(self, **kwargs):
        self.limit_per_sub = kwargs.get("limit_per_sub", 5)
        self.timeout = kwargs.get("timeout", 20.0)

    def fetch(self, req: DataRequest) -> list[RawEvidence]:
        ticker = req.ticker
        
        subreddits = list(req.params.get("subreddits") or subreddits_for(ticker))
        label = ", ".join(f"r/{s}" for s in subreddits)
        
        start_date = req.params.get("start_date")
        end_date = req.params.get("end_date")
        
        fetched: list[dict] = []
        failed_subreddits: list[str] = []
        for sub in subreddits:
            posts_for_sub = _fetch_subreddit_posts(
                ticker,
                sub,
                _FEED_PAGE,
                self.timeout,
                start_date,
                end_date,
            )
            if posts_for_sub is None:
                failed_subreddits.append(sub)
            else:
                fetched.extend(posts_for_sub)

        if failed_subreddits and len(failed_subreddits) == len(subreddits):
            return [RawEvidence(
                evidence_type="sentiment_social_reddit",
                provider=self.provider_id,
                method="arctic_shift",
                params=req.params,
                summary=f"<Reddit unavailable: fetch failed ({label}); this is not an absence of discussion>",
                raw_payload={"error": "fetch_failed", "subreddits": subreddits}
            )]
        
        window = bool(start_date and end_date)
        posts = _within_window(fetched, start_date, end_date)
        failed_set = {s.lower() for s in failed_subreddits}
        failed_label = ", ".join(f"r/{s}" for s in failed_subreddits)
        if not posts:
            gap = window and _coverage_gap(
                _coverage_dates(fetched), start_date, end_date,
                "Reddit search", f"discussion of {ticker.upper()}",
            )
            period = f"within {start_date}..{end_date}" if window else "in the past 7 days"
            unavailable = f"; unavailable: {failed_label}" if failed_subreddits else ""
            return [RawEvidence(
                evidence_type="sentiment_social_reddit",
                provider=self.provider_id,
                method="arctic_shift",
                params=req.params,
                summary=gap or f"<no Reddit posts found mentioning {ticker.upper()} across {label} {period}{unavailable}>",
                raw_payload={
                    "posts": [],
                    "subreddits": subreddits,
                    "failed_subreddits": failed_subreddits,
                }
            )]
        
        # Apply screening if available
        screen = req.params.get("screen")
        note = ""
        if screen:
            keep, note = screen([f"{p.get('title') or ''}\n{p.get('selftext') or ''}"[:_SCREEN_CHARS] for p in posts])
            posts = [p for p, kept in zip(posts, keep, strict=True) if kept]
        
        # Group by subreddit
        by_sub = {s.lower(): (s, []) for s in subreddits}
        for p in posts:
            sub = p.get("subreddit") or (subreddits[0] if len(subreddits) == 1 else "unknown")
            by_sub.setdefault(sub.lower(), (sub, []))[1].append(p)
        
        blocks = []
        for sub, sub_posts in by_sub.values():
            if sub.lower() in failed_set and not sub_posts:
                blocks.append(
                    f"r/{sub}: <fetch failed; this is not an absence of discussion>"
                )
                continue
            if not sub_posts:
                blocks.append(f"r/{sub}: <no posts found mentioning {ticker.upper()}>")
                continue
            sub_posts = sub_posts[:self.limit_per_sub]
            lines = [f"r/{sub} — {len(sub_posts)} recent posts mentioning {ticker.upper()}:"]
            for p in sub_posts:
                title = (p.get("title") or "").replace("\n", " ").strip()
                created = p.get("created_utc")
                created_str = time.strftime("%Y-%m-%d", time.gmtime(created)) if created else "?"
                selftext = (p.get("selftext") or "").replace("\n", " ").strip()
                if len(selftext) > 240:
                    selftext = selftext[:240] + "…"
                lines.append(f"  [{created_str}] {title}" + (f"\n    body excerpt: {selftext}" if selftext else ""))
            blocks.append("\n".join(lines))
        
        content = "\n\n".join(([note] if note else []) + blocks)
        
        summary = f"Reddit posts for {ticker.upper()} across {label}"
        if failed_subreddits:
            summary += f" (unavailable: {failed_label})"

        return [RawEvidence(
            evidence_type="sentiment_social_reddit",
            provider=self.provider_id,
            method="arctic_shift",
            params={"subreddits": subreddits, "limit_per_sub": self.limit_per_sub},
            summary=summary,
            raw_payload={
                "content": content,
                "subreddits": subreddits,
                "failed_subreddits": failed_subreddits,
                "post_count": len(posts),
            }
        )]


def _coverage_gap(dates, start_date, end_date, source, subject):
    """Generate a coverage gap message."""
    # Simplified version
    return None


RedditSocialProvider = RedditSocialProvider