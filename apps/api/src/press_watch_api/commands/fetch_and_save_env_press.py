"""環境省の報道発表を取得してDBへ保存する記事取得・保存コマンド"""

from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
import json
import sys
from typing import Protocol

from sqlalchemy.orm import Session

from press_watch_api.config import DATABASE_URL_ENV
from press_watch_api.db import get_session_factory
from press_watch_api.services.known_release_urls import list_known_release_urls_for_crawl
from press_watch_api.services.press_release_save import save_press_releases

from ._cli_diagnostics import process_diagnostics, write_text
from ._fetch_arguments import (
    ParsedArgs,
    build_fetch_parser,
    uses_archive_crawl,
    validate_fetch_args,
)
from ._fetch_and_save_diagnostics import (
    DATABASE_CONFIGURATION_FAILED_REASON,
    print_post_commit_output_error,
    print_runtime_error,
    print_session_cleanup_error,
)
from ._scraper_cli import CollectedPressReleases, collect_releases_from_scraper_cli


class SessionFactory(Protocol):
    """DBセッションを生成する関数

    テストではMockセッションを返す関数に差し替え、通常実行では
    `press_watch_api.db.get_session_factory()` の返り値を使う。
    """

    def __call__(self) -> Session:
        """SQLAlchemyセッションを生成

        Returns:
            取得・保存処理で使うDBセッション
        """


@dataclass(frozen=True)
class FetchAndSaveResult:
    """記事取得・保存コマンドの実行結果

    Attributes:
        source_url: 取得対象のURLまたはファイルパス
        fetched_count: scraper CLIから受け取った件数
        saved_count: DBへ新規保存した件数
        skipped_count: 既存source_urlと重複して保存しなかった件数
        fetched_page_urls: scraper CLIが取得対象として解析したページURL
        stop_reason: 月別巡回が正常終了した理由
    """

    source_url: str
    fetched_count: int
    saved_count: int
    skipped_count: int
    fetched_page_urls: tuple[str, ...]
    stop_reason: str | None

    def to_json_dict(self) -> dict[str, object]:
        """stdoutへ出すJSON用の辞書へ変換

        Returns:
            記事取得・保存コマンドの結果として出力するJSON互換の辞書
        """

        return {
            "source_url": self.source_url,
            "fetched_count": self.fetched_count,
            "saved_count": self.saved_count,
            "skipped_count": self.skipped_count,
            "fetched_page_urls": list(self.fetched_page_urls),
            "stop_reason": self.stop_reason,
        }


CollectReleases = Callable[
    [ParsedArgs, object, Collection[str]],
    CollectedPressReleases,
]


def main(
    argv: Sequence[str] | None = None,
    *,
    session_factory: SessionFactory | None = None,
    collect_releases: CollectReleases | None = None,
    stdout: object | None = None,
    stderr: object | None = None,
) -> int:
    """記事取得・保存コマンドを実行

    Args:
        argv: プログラム名を除くCLI引数
        session_factory: DBセッションを生成する関数
        collect_releases: scraper 取得結果を返す関数
        stdout: 実行結果JSONの出力先
        stderr: エラーの出力先

    Returns:
        正常終了時は0、実行時失敗時は1
    """

    output = sys.stdout if stdout is None else stdout
    error_output = sys.stderr if stderr is None else stderr
    parser = build_fetch_parser(error_output)
    args = parser.parse_args(argv)
    validate_fetch_args(parser, args)
    collect_releases = collect_releases or collect_releases_from_scraper_cli
    error_target = DATABASE_URL_ENV

    session: Session | None = None
    committed = False
    exit_code = 0
    try:
        if session_factory is None:
            try:
                session_factory = _load_session_factory()
            except Exception as exc:
                raise RuntimeError(
                    DATABASE_CONFIGURATION_FAILED_REASON
                ) from exc
        error_target = _error_target(args)
        known_release_urls = _load_known_release_urls(
            session_factory,
            args,
        )
        collected = collect_releases(
            args,
            error_output,
            known_release_urls,
        )
        if uses_archive_crawl(args) and not collected.fetched_page_urls:
            raise RuntimeError("archive crawl returned no month pages")
        session = session_factory()
        save_result = save_press_releases(
            session,
            collected.releases,
        )
        result = FetchAndSaveResult(
            source_url=collected.source_url,
            fetched_count=collected.fetched_count,
            saved_count=save_result.saved_count,
            skipped_count=save_result.skipped_count,
            fetched_page_urls=collected.fetched_page_urls,
            stop_reason=collected.stop_reason,
        )
        session.commit()
        committed = True
        _write_json(output, result.to_json_dict())
    except Exception as exc:
        exit_code = 1
        rollback_error: Exception | None = None
        if session is not None and not committed:
            try:
                session.rollback()
            except Exception as cleanup_error:
                rollback_error = cleanup_error
        if committed:
            print_post_commit_output_error(
                error_output,
                error_target,
                exc,
            )
        else:
            print_runtime_error(error_output, error_target, exc)
        if rollback_error is not None:
            print_session_cleanup_error(
                error_output,
                error_target,
                rollback_error,
                operation="rollback",
                committed=committed,
            )
    finally:
        if session is not None:
            try:
                session.close()
            except Exception as exc:
                exit_code = 1
                print_session_cleanup_error(
                    error_output,
                    error_target,
                    exc,
                    operation="close",
                    committed=committed,
                )

    return exit_code


def _load_session_factory() -> SessionFactory:
    """DB設定を読み込み、コマンド実行用のセッション生成関数を返す

    Returns:
        DB接続設定を反映したSQLAlchemyセッション生成関数
    """

    return get_session_factory()


def _load_known_release_urls(
    session_factory: SessionFactory,
    args: ParsedArgs,
) -> tuple[str, ...]:
    """月別巡回の既知URLを短時間のDB Sessionで取得

    Args:
        session_factory: DBセッションを生成する関数
        args: 記事取得・保存コマンドで受け取ったCLI引数

    Returns:
        scraper 側へ取得済みとして渡す報道発表URL
    """

    if not uses_archive_crawl(args):
        return ()

    session = session_factory()
    try:
        return list_known_release_urls_for_crawl(
            session,
            month_count=args.known_release_months,
        )
    finally:
        # scraper のHTTP巡回中にDBトランザクションを保持しない。
        session.close()


def _write_json(output: object, payload: dict[str, object]) -> None:
    """実行結果JSONをstdoutへ書き出す

    Args:
        output: JSON文字列を書き込む出力先
        payload: JSONとして出力する実行結果
    """

    json_text = json.dumps(
        payload,
        ensure_ascii=False,
        indent=2,
    )
    write_text(output, f"{json_text}\n")


def _error_target(args: ParsedArgs) -> str:
    """失敗時stderrに表示する対象を決める

    Args:
        args: 記事取得・保存コマンドで受け取ったCLI引数

    Returns:
        ファイル入力またはURL指定を示す固定の操作名
    """

    if args.from_file is not None:
        return "--from-file"
    return "--url"


if __name__ == "__main__":
    try:
        with process_diagnostics() as diagnostics:
            if diagnostics is None:
                sys.stderr = None
            raise SystemExit(main(stderr=diagnostics))
    except OSError:
        raise SystemExit(1) from None
