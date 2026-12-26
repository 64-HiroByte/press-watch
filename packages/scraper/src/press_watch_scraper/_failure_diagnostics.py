"""scraper CLIと巡回manifestで共用する安全な失敗分類"""

from urllib.error import HTTPError, URLError

from ._crawl_state_manifest import CrawlStateError
from .env_press import (
    InvalidArchiveMonthUrlError,
    InvalidFetchUrlError,
    InvalidPressReleaseUrlError,
    RobotsCheckError,
    SnapshotAccessError,
    SnapshotIncompleteBodyError,
    SnapshotPartialResponseError,
    SnapshotRedirectError,
    SnapshotResponseError,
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
