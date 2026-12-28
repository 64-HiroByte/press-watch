"""スクレイパーパッケージをCLIとして実行する入口"""

from dataclasses import asdict
import json
from pathlib import Path
import sys
from time import monotonic, sleep

from ._cli_diagnostics import (
    DiagnosticParser,
    DiscardStream,
    diagnostic_stream,
    write_diagnostic,
    write_text,
)
from ._env_press_html import (
    ArchiveMonthLink,
    PressRelease,
    parse_archive_month_links,
    parse_press_releases,
)
from ._failure_diagnostics import describe_failure
from .crawl_state import CrawlState, cleanup_crawl_state
from .env_press import (
    CHARSET,
    PRESS_INDEX_URL,
    CrawlStopReason,
    REQUEST_INTERVAL_SECONDS,
    _RequestRateLimiter,
    crawl_press_releases,
    fetch_press_page_html,
)


JSON_OUTPUT_ENCODING = 'utf-8'
OUTPUT_PARENT_NOT_FOUND_REASON = 'output parent directory does not exist'


def main() -> int:
    """報道発表一覧HTMLを取得または読み込み、解析結果をJSONで出力

    Returns:
        正常終了時は0、実行時失敗は1
    """

    with diagnostic_stream(sys.argv[1:], sys.stderr) as (arguments, diagnostics):
        return _run(arguments, diagnostics)


def _run(arguments, diagnostics) -> int:
    """公開引数を検証し、取得結果と診断メッセージを出力

    Args:
        arguments: 内部引数を除いたCLI引数
        diagnostics: 診断メッセージを書き込むストリーム

    Returns:
        成功時は0、実行時失敗は1
    """
    parser = DiagnosticParser(
        diagnostics,
        description='Fetch one Ministry of the Environment press list page.',
    )
    parser.add_argument(
        '--url',
        help='HTTP(S) press list page URL to fetch.',
    )
    parser.add_argument(
        '--from-file',
        type=Path,
        help='Parse a saved HTML file instead of fetching.',
    )
    parser.add_argument(
        '--archive-month-limit',
        type=int,
        help='Number of archive month pages to fetch after the index page.',
    )
    parser.add_argument(
        '--all-archive-months',
        action='store_true',
        help='Fetch all archive month pages found on the index page.',
    )
    parser.add_argument(
        '--known-release-urls-file',
        type=Path,
        help='Read known press release URLs from this newline-delimited file.',
    )
    parser.add_argument(
        '--crawl-state-dir',
        type=Path,
        help='Store local archive crawl state in this directory.',
    )
    parser.add_argument(
        '--resume',
        action='store_true',
        help='Resume from an existing crawl state manifest.',
    )
    parser.add_argument(
        '--refetch-invalid-pages',
        action='store_true',
        help='Refetch invalid saved pages during an explicit resume.',
    )
    parser.add_argument(
        '--cleanup-crawl-state',
        type=Path,
        help='Remove a validated completed local crawl state.',
    )
    parser.add_argument(
        '--output',
        type=Path,
        help='Write the same JSON snapshot as stdout to this path.',
    )
    parser.add_argument(
        '--verbose',
        action='store_true',
        help='Write progress messages to stderr.',
    )
    parser.add_argument(
        '--no-stdout-json',
        action='store_true',
        help='Do not write the JSON snapshot to stdout.',
    )
    args = parser.parse_args(arguments)
    url_was_explicitly_provided = args.url is not None

    archive_month_limit = args.archive_month_limit
    if archive_month_limit is not None and archive_month_limit < 0:
        parser.reject(
            '--archive-month-limit must be greater than or equal to 0.'
        )
    if args.from_file is not None and args.all_archive_months:
        parser.reject('--from-file cannot be used with --all-archive-months.')
    has_archive_month_limit = (
        archive_month_limit is not None and archive_month_limit > 0
    )
    if args.from_file is not None and has_archive_month_limit:
        parser.reject('--from-file cannot be used with --archive-month-limit.')
    if args.all_archive_months and archive_month_limit is not None:
        parser.reject(
            '--archive-month-limit cannot be used with --all-archive-months.'
        )
    if args.known_release_urls_file is not None and not (
        args.all_archive_months or has_archive_month_limit
    ):
        parser.reject(
            '--known-release-urls-file requires '
            '--archive-month-limit greater than 0 or --all-archive-months.'
        )
    if args.resume and args.crawl_state_dir is None:
        parser.reject('--resume requires --crawl-state-dir.')
    if args.refetch_invalid_pages and not args.resume:
        parser.reject('--refetch-invalid-pages requires --resume.')
    if (
        args.crawl_state_dir is not None
        and args.known_release_urls_file is not None
    ):
        parser.reject(
            '--known-release-urls-file cannot be used with '
            '--crawl-state-dir.'
        )
    if args.crawl_state_dir is not None and args.from_file is not None:
        parser.reject('--from-file cannot be used with --crawl-state-dir.')
    if args.crawl_state_dir is not None and not (
        args.all_archive_months or has_archive_month_limit
    ):
        parser.reject(
            '--crawl-state-dir requires --archive-month-limit greater than 0 '
            'or --all-archive-months.'
        )
    if args.cleanup_crawl_state is not None and any(
        (
            args.from_file is not None,
            url_was_explicitly_provided,
            archive_month_limit is not None,
            args.all_archive_months,
            args.known_release_urls_file is not None,
            args.crawl_state_dir is not None,
            args.resume,
            args.refetch_invalid_pages,
            args.output is not None,
            args.no_stdout_json,
        )
    ):
        parser.reject(
            '--cleanup-crawl-state cannot be combined with crawl or output '
            'options.'
        )
    if args.url is None:
        args.url = PRESS_INDEX_URL
    if args.no_stdout_json and args.output is None:
        parser.reject('--no-stdout-json requires --output.')
    if (
        args.crawl_state_dir is not None
        and args.output is not None
        and _is_path_within(args.output, args.crawl_state_dir)
    ):
        parser.reject('--output must be outside --crawl-state-dir.')

    input_operation = '--from-file' if args.from_file is not None else '--url'
    error_target = input_operation

    if args.cleanup_crawl_state is not None:
        error_target = '--cleanup-crawl-state'
        try:
            cleanup_crawl_state(args.cleanup_crawl_state)
        except Exception as exc:
            _print_runtime_error(error_target, exc, diagnostics)
            return 1
        write_diagnostic(diagnostics, 'deleted crawl state\n')
        return 0

    def progress(message: str) -> None:
        """詳細表示が有効な場合に取得進捗を通知

        Args:
            message: 取得処理が組み立てた固定形式の進捗
        """
        _print_progress(args.verbose, message, diagnostics)

    try:
        if args.output is not None:
            error_target = '--output'
            _validate_output_path(args.output)
            error_target = input_operation

        archive_month_limit_value = archive_month_limit or 0
        known_release_urls: tuple[str, ...] = ()
        if args.known_release_urls_file is not None:
            error_target = '--known-release-urls-file'
            known_release_urls = _read_known_release_urls(
                args.known_release_urls_file,
            )
            error_target = input_operation

        if args.all_archive_months or archive_month_limit_value > 0:
            source_url = args.url
            snapshot_urls = (
                {PRESS_INDEX_URL}
                if args.url == PRESS_INDEX_URL and args.all_archive_months
                and args.crawl_state_dir is not None
                else None
            )

            rate_limiter = _RequestRateLimiter(
                interval_seconds=REQUEST_INTERVAL_SECONDS,
                clock=monotonic,
                sleeper=sleep,
                progress=progress,
            )

            def network_fetcher(url: str) -> str:
                """巡回で使う間隔制限を適用してページを取得

                Args:
                    url: 巡回対象のページURL

                Returns:
                    取得したページのHTML
                """
                if snapshot_urls is None:
                    return fetch_press_page_html(url, rate_limiter=rate_limiter)
                return fetch_press_page_html(
                    url,
                    rate_limiter=rate_limiter,
                    snapshot_urls=snapshot_urls,
                )

            crawl_state: CrawlState | None = None
            if args.crawl_state_dir is not None:
                error_target = '--crawl-state-dir'
                if args.resume:
                    crawl_state = CrawlState.resume(
                        args.crawl_state_dir,
                        start_url=args.url,
                        archive_month_limit=archive_month_limit_value,
                        all_archive_months=args.all_archive_months,
                        refetch_invalid_pages=args.refetch_invalid_pages,
                    )
                else:
                    crawl_state = CrawlState.create(
                        args.crawl_state_dir,
                        start_url=args.url,
                        archive_month_limit=archive_month_limit_value,
                        all_archive_months=args.all_archive_months,
                    )
                error_target = input_operation

            def fetcher(url: str) -> str:
                """保存済みページを再利用し、必要な場合だけ取得

                Args:
                    url: 巡回対象のページURL

                Returns:
                    再利用または取得したページのHTML
                """
                if crawl_state is None:
                    return network_fetcher(url)
                return crawl_state.load_or_fetch(
                    url,
                    network_fetcher,
                    progress=progress,
                )

            crawl_result = crawl_press_releases(
                start_url=args.url,
                archive_month_limit=archive_month_limit_value,
                all_archive_months=args.all_archive_months,
                fetcher=fetcher,
                known_release_urls=known_release_urls,
                request_interval_seconds=REQUEST_INTERVAL_SECONDS,
                sleeper=sleep,
                progress=progress,
                observer=crawl_state,
                snapshot_urls=snapshot_urls,
            )
            if crawl_state is not None:
                crawl_state.mark_complete(crawl_result.stop_reason)
            releases = crawl_result.releases
            archive_month_links = crawl_result.archive_month_links
            fetched_page_urls = crawl_result.fetched_page_urls
            stop_reason = crawl_result.stop_reason
        elif args.from_file is not None:
            _print_progress(args.verbose, 'reading file: --from-file', diagnostics)
            html = args.from_file.read_text(encoding=CHARSET)
            source_url = str(args.from_file)
            base_url = PRESS_INDEX_URL
            releases = parse_press_releases(html, base_url=base_url)
            archive_month_links = parse_archive_month_links(
                html,
                base_url=base_url,
            )
            fetched_page_urls: list[str] = []
            stop_reason = None
        else:
            rate_limiter = _RequestRateLimiter(
                interval_seconds=REQUEST_INTERVAL_SECONDS,
                clock=monotonic,
                sleeper=sleep,
                progress=progress,
            )
            html = fetch_press_page_html(
                args.url,
                rate_limiter=rate_limiter,
            )
            source_url = args.url
            base_url = args.url
            releases = parse_press_releases(html, base_url=base_url)
            archive_month_links = parse_archive_month_links(
                html,
                base_url=base_url,
            )
            fetched_page_urls = [source_url]
            stop_reason = None

        json_output = _build_snapshot_json(
            source_url=source_url,
            releases=releases,
            archive_month_links=archive_month_links,
            fetched_page_urls=fetched_page_urls,
            stop_reason=stop_reason,
        )

        if args.output is not None:
            error_target = '--output'
            args.output.write_text(
                json_output,
                encoding=JSON_OUTPUT_ENCODING,
            )

        if not args.no_stdout_json:
            error_target = 'stdout'
            _write_stdout_json(json_output)
        return 0
    except Exception as exc:
        _print_runtime_error(error_target, exc, diagnostics)
        return 1


def _build_snapshot_json(
    *,
    source_url: str,
    releases: list[PressRelease] | tuple[PressRelease, ...],
    archive_month_links: list[ArchiveMonthLink] | tuple[ArchiveMonthLink, ...],
    fetched_page_urls: list[str] | tuple[str, ...],
    stop_reason: CrawlStopReason | None,
) -> str:
    """CLIが出力するJSONスナップショット文字列を生成

    Args:
        source_url: CLI入力元としてJSONへ記録するURLまたはファイルパス
        releases: JSONのitemsへ変換する報道発表
        archive_month_links: JSONへ含める月別リンク候補
        fetched_page_urls: 報道発表取得対象として解析したページURL
        stop_reason: 月別巡回が正常終了した理由

    Returns:
        stdoutと `--output` に共通で使う改行付きJSON文字列
    """

    items = [
        {
            **asdict(item),
            'published_at': item.published_at.isoformat(),
        }
        for item in releases
    ]
    archive_month_link_items = [
        asdict(item) for item in archive_month_links
    ]

    json_text = json.dumps(
        {
            'source_url': source_url,
            'count': len(releases),
            'archive_month_link_count': len(archive_month_links),
            'archive_month_links': archive_month_link_items,
            'fetched_page_urls': fetched_page_urls,
            'stop_reason': stop_reason,
            'items': items,
        },
        ensure_ascii=False,
        indent=2,
    )
    return f'{json_text}\n'


def _validate_output_path(path: Path) -> None:
    """JSONスナップショット出力先の事前検証

    Args:
        path: `--output` に指定された出力先パス

    Raises:
        FileNotFoundError: 親ディレクトリが存在しない場合
    """

    if not path.parent.exists():
        raise FileNotFoundError(OUTPUT_PARENT_NOT_FOUND_REASON)


def _is_path_within(path: Path, directory: Path) -> bool:
    """パスが指定ディレクトリ自身または配下を指すか判定

    Args:
        path: 判定するパス
        directory: 基準となるディレクトリ

    Returns:
        同一パスまたは配下ならTrue
    """

    resolved_path = path.resolve(strict=False)
    resolved_directory = directory.resolve(strict=False)
    return (
        resolved_path == resolved_directory
        or resolved_directory in resolved_path.parents
    )


def _read_known_release_urls(path: Path) -> tuple[str, ...]:
    """既知URLファイルから報道発表詳細ページURLを読み込む

    Args:
        path: 改行区切りの既知URLファイル

    Returns:
        空行を除外した既知URLのタプル
    """

    return tuple(
        line
        for raw_line in path.read_text(
            encoding=JSON_OUTPUT_ENCODING,
        ).splitlines()
        if (line := raw_line.strip())
    )


def _print_progress(enabled: bool, message: str, diagnostics) -> None:
    """指定された出力先に進捗メッセージを書き込む

    取得中の出力失敗には識別情報を付け、巡回状態の記録に使う例外型を保つ。

    Args:
        enabled: 進捗を出力するかどうか
        message: 進捗メッセージ
        diagnostics: 単独実行時は標準エラー出力、記事取得・保存コマンドからの起動時は専用パイプ

    Raises:
        OSError: 書込みまたはflushが失敗した場合
        AttributeError: 診断先が欠落している場合
        ValueError: 診断先がすでに閉じている場合
    """

    if enabled:
        try:
            write_text(diagnostics, f'{message}\n')
        except (AttributeError, OSError, ValueError) as exc:
            exc._presswatch_progress_output_failed = True
            raise


def _write_stdout_json(json_text: str) -> None:
    """JSONスナップショットをstdoutへ書き出してflush

    Args:
        json_text: stdoutへ出す改行付きJSON文字列
    """

    write_text(sys.stdout, json_text)


def _print_runtime_error(target: str, exc: Exception, diagnostics) -> None:
    """実行時の失敗を安全な分類と操作名で出力

    Args:
        target: 失敗した操作を表す固定名
        exc: 分類する例外
        diagnostics: 診断メッセージの出力先
    """
    label, reason = describe_failure(exc)
    write_diagnostic(diagnostics, f'error: target={target} exception={label} reason={reason}\n')


if __name__ == '__main__':
    standard_error = sys.stderr
    sys.stderr = DiscardStream()
    try:
        with diagnostic_stream(sys.argv[1:], standard_error) as (arguments, diagnostics):
            raise SystemExit(_run(arguments, diagnostics))
    except OSError:
        raise SystemExit(1) from None
