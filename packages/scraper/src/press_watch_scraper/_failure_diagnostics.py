"""scraper CLIと巡回manifestで共用する安全な失敗分類"""

from typing import get_args
from urllib.error import HTTPError, URLError

from ._crawl_state_manifest import CrawlStateError
from ._env_press_html import (
    InvalidArchiveMonthUrlError,
    InvalidPressReleaseUrlError,
    SnapshotAccessError,
)
from ._env_press_http import (
    ROBOTS_BODY_TOO_LARGE,
    ROBOTS_DISALLOWED,
    ROBOTS_FETCH_FAILED,
    ROBOTS_HTTP_ERROR,
    ROBOTS_INCOMPLETE_BODY,
    ROBOTS_INVALID_RESPONSE,
    ROBOTS_REDIRECT_REJECTED,
    ROBOTS_UNEXPECTED_RESPONSE,
    UNSAFE_REDIRECT_REASON,
    InvalidFetchUrlError,
    SnapshotIncompleteBodyError,
    SnapshotPartialResponseError,
    SnapshotRedirectError,
    SnapshotResponseError,
)
from ._robots import RobotsCheckError
from ._url_validation import UrlValidationReason, _InvalidUrlError


_URL_REASONS = get_args(UrlValidationReason)
_CRAWL_REASONS = (
    'crawl state manifest version is unsupported',
    'crawl start URL does not match manifest',
    'crawl mode does not match manifest',
    'crawl month limit does not match manifest',
    'archive page plan does not match crawl state manifest',
    'crawl page cannot be reused. Use --refetch-invalid-pages',
    'crawl page requires --refetch-invalid-pages',
    'saved crawl page must not be a symlink',
    'crawl state directory must not be a symlink',
    'crawl state pages directory is invalid',
)

_FAILURES = (
    (RobotsCheckError, 'robots check failed'),
    (SnapshotRedirectError, 'snapshot redirect rejected'),
    (SnapshotPartialResponseError, 'partial snapshot response'),
    (SnapshotIncompleteBodyError, 'incomplete snapshot body'),
    (SnapshotResponseError, 'unexpected snapshot response'),
    (SnapshotAccessError, 'snapshot access restricted'),
    (InvalidFetchUrlError, 'invalid fetch URL'),
    (InvalidArchiveMonthUrlError, 'invalid archive month URL'),
    (InvalidPressReleaseUrlError, 'invalid press release URL'),
    (HTTPError, 'HTTP request failed'),
    (URLError, 'network request failed'),
    (CrawlStateError, 'crawl state operation failed'),
    (BrokenPipeError, 'output pipe closed'),
    (FileNotFoundError, 'file not found'),
    (PermissionError, 'file operation not permitted'),
    (OSError, 'I/O operation failed'),
    (UnicodeError, 'text decoding or encoding failed'),
    (ValueError, 'invalid value'),
    (RuntimeError, 'unexpected failure'),
)


UNEXPECTED_FAILURE = ('Exception', 'unexpected failure')
LEGACY_FAILURE_DIAGNOSTIC = ('Exception', 'previous crawl step failed')
FIXED_FAILURE_DIAGNOSTICS = frozenset(
    (kind.__name__, reason) for kind, reason in _FAILURES
) | {UNEXPECTED_FAILURE, LEGACY_FAILURE_DIAGNOSTIC}


def classify_failure(exc: Exception) -> tuple[str, str]:
    """例外の種類に応じて、あらかじめ定めた分類と失敗理由を返す

    Args:
        exc: 分類する例外

    Returns:
        外部入力や元の例外本文を含まない分類名と失敗理由
    """
    for kind, reason in _FAILURES:
        if isinstance(exc, kind):
            return kind.__name__, reason
    return UNEXPECTED_FAILURE


def describe_failure(exc: Exception) -> tuple[str, str]:
    """例外を分類し、表示を許可した情報だけで失敗理由を組み立てる

    Args:
        exc: 実行時の失敗

    Returns:
        例外の分類名と失敗理由
    """
    label, reason = classify_failure(exc)
    cause = exc.__cause__
    if getattr(exc, '_presswatch_progress_output_failed', False) is True:
        return label, 'progress output failed'
    if isinstance(exc, RobotsCheckError):
        # 例外の本文は表示せず、許可した理由と一致した場合だけ詳細を加える。
        for fixed_reason in (ROBOTS_DISALLOWED, ROBOTS_REDIRECT_REJECTED):
            if exc.args == (fixed_reason,):
                return label, fixed_reason
        if exc.args == (ROBOTS_HTTP_ERROR,) and isinstance(cause, HTTPError):
            return label, _with_http_status(ROBOTS_HTTP_ERROR, cause)
        if exc.args == (ROBOTS_FETCH_FAILED,):
            if getattr(cause, '_presswatch_progress_output_failed', False) is True:
                return label, 'progress output failed'
            if isinstance(cause, (URLError, OSError)):
                return label, ROBOTS_FETCH_FAILED
        if exc.args in (
            (ROBOTS_INVALID_RESPONSE,),
            (ROBOTS_UNEXPECTED_RESPONSE,),
            (ROBOTS_INCOMPLETE_BODY,),
            (ROBOTS_BODY_TOO_LARGE,),
        ):
            return label, ROBOTS_INVALID_RESPONSE
    if isinstance(exc, HTTPError):
        if isinstance(cause, _InvalidUrlError) and cause.reason in _URL_REASONS:
            return label, f'{UNSAFE_REDIRECT_REASON} validation={cause.reason}'
        return label, _with_http_status(reason, exc)
    if isinstance(exc, CrawlStateError):
        for fixed_reason in _CRAWL_REASONS:
            if exc.args == (fixed_reason,):
                return label, fixed_reason
    if (
        isinstance(exc, (
            CrawlStateError, InvalidFetchUrlError,
            InvalidArchiveMonthUrlError, InvalidPressReleaseUrlError,
        ))
        and isinstance(cause, _InvalidUrlError)
        and cause.reason in _URL_REASONS
    ):
        return label, f'{reason} validation={cause.reason}'
    return label, reason


def _with_http_status(reason: str, exc: HTTPError) -> str:
    """HTTPの数値ステータスだけを診断へ追加

    Args:
        reason: CLIが選んだエラーの理由
        exc: ステータスを持つHTTP例外

    Returns:
        HTTPステータスが有効ならその値を添えた理由、範囲外なら理由のみ
    """
    code = exc.code
    if type(code) is int and 100 <= code <= 599:
        return f'{reason} status={code}'
    return reason
