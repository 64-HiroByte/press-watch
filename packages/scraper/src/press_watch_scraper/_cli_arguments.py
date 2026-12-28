"""scraper CLIの公開引数の解析と実行前の組み合わせ検証"""

from argparse import Namespace
from pathlib import Path

from ._cli_diagnostics import DiagnosticParser
from ._env_press_http import PRESS_INDEX_URL


def parse_arguments(arguments: list[str], diagnostics) -> Namespace:
    """公開引数を解析し、巡回条件と出力先の組み合わせを検証

    Args:
        arguments: 内部引数を除いたCLI引数
        diagnostics: 引数エラーの診断先

    Returns:
        未指定のURLに公式一覧を補った引数。月別ページ数の未指定はNoneのまま保持

    Raises:
        SystemExit: ヘルプ表示、引数の拒否、または診断の出力に失敗した場合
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
    return args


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
