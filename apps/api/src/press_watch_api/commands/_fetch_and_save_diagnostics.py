"""取得・保存CLIの操作別の固定診断"""

from sqlalchemy.exc import IntegrityError, SQLAlchemyError, StatementError

from press_watch_api.services.fixed_category_classification import FixedCategoryClassificationError

from ._cli_diagnostics import write_error_line as _write_error_line
from ._scraper_process import (
    SCRAPER_DIAGNOSTIC_READ_FAILED,
    SCRAPER_PROGRESS_OUTPUT_FAILED,
    SCRAPER_STDOUT_READ_FAILED,
)


SCRAPER_COMMAND_FAILED_REASON = "scraper command failed"
POST_COMMIT_OUTPUT_FAILED_REASON = (
    "database commit succeeded but result output failed"
)
DATABASE_CONFIGURATION_FAILED_REASON = (
    "database configuration could not be loaded"
)
DATABASE_OPERATION_FAILED_REASON = "database operation failed"


class ScraperFailure(RuntimeError):
    """終了コードとscraperの専用FDから受け取った固定診断"""

    def __init__(self, code: int, diagnostic: str):
        """子の異常終了を表す固定メッセージの組み立て

        Args:
            code: 子の終了コード
            diagnostic: 専用FDから受領した固定診断
        """
        self.diagnostic = f"{SCRAPER_COMMAND_FAILED_REASON}: exit_code={code}"
        if diagnostic:
            self.diagnostic += f" stderr={diagnostic}"
        super().__init__(self.diagnostic)


def print_runtime_error(
    output: object,
    target: str,
    exc: Exception,
) -> None:
    """実行時エラーをCLI向けの簡潔な形式でstderrへ出力

    Args:
        output: エラー文字列を書き込む出力先
        target: 固定の操作名
        exc: stderrへ種類と理由を出す例外
    """

    if isinstance(exc, ScraperFailure):
        reason = exc.diagnostic
    elif isinstance(exc, FixedCategoryClassificationError):
        allowed_reasons = (
            ("fixed category CSV could not be loaded",),
            ("fixed category definitions are not ready",),
            ("fixed category definitions do not match bundled CSV",),
        )
        reason = _fixed_reason(exc, allowed_reasons, "fixed category classification failed")
    elif isinstance(exc, SQLAlchemyError):
        reason = DATABASE_OPERATION_FAILED_REASON
    elif type(exc) is RuntimeError:
        reason = _fixed_reason(exc, (
            (DATABASE_CONFIGURATION_FAILED_REASON,),
            ("archive crawl returned no month pages",),
            (SCRAPER_PROGRESS_OUTPUT_FAILED,),
            (SCRAPER_STDOUT_READ_FAILED,),
            (SCRAPER_DIAGNOSTIC_READ_FAILED,),
        ), "unexpected failure")
    else:
        reason = "unexpected failure"
    _write_error_line(
        output,
        (
            "error: "
            f"target={target} "
            f"exception={_exception_label(exc)} "
            f"reason={reason}"
        ),
    )


def print_post_commit_output_error(
    output: object,
    target: str,
    exc: Exception,
) -> None:
    """DB確定後の実行結果出力失敗をstderrへ出力

    Args:
        output: エラー文字列を書き込む出力先
        target: 固定の操作名
        exc: stdoutへの出力で発生した例外
    """

    _write_error_line(
        output,
        (
            "error: "
            f"target={target} "
            f"exception={_exception_label(exc)} "
            f"reason={POST_COMMIT_OUTPUT_FAILED_REASON}"
        ),
    )


def print_session_cleanup_error(
    output: object,
    target: str,
    exc: Exception,
    *,
    operation: str,
    committed: bool,
) -> None:
    """終了処理の失敗を、DB例外の詳細を含めず報告

    Args:
        output: 診断を書き込む出力先
        target: 固定の操作名
        exc: rollbackまたはcloseで発生した例外
        operation: 失敗した終了処理の名前
        committed: commit呼び出しが正常終了したか
    """

    _write_error_line(
        output,
        (
            "error: "
            f"target={target} operation={operation} "
            f"committed={str(committed).lower()} "
            f"exception={_exception_label(exc)} "
            f"reason={DATABASE_OPERATION_FAILED_REASON}"
        ),
    )


def _exception_label(exc: Exception) -> str:
    """既知の例外を固定名に分類

    Args:
        exc: 診断対象の例外

    Returns:
        安全な例外分類
    """
    for kind in (
        BrokenPipeError, FileNotFoundError, PermissionError, OSError,
        IntegrityError, StatementError, SQLAlchemyError, FixedCategoryClassificationError,
        ValueError, RuntimeError,
    ):
        if isinstance(exc, kind):
            return kind.__name__
    return "Exception"


def _fixed_reason(exc: Exception, allowed: tuple[tuple[str], ...], default: str) -> str:
    """既知の理由に対応する固定文字列を選択

    Args:
        exc: 分類する例外
        allowed: CLIで表示可能な固定理由
        default: 一致しない場合の固定理由

    Returns:
        診断に使う固定理由
    """
    for candidate in allowed:
        if exc.args == candidate:
            return candidate[0]
    return default
