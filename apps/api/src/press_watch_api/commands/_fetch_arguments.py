"""記事取得・保存と定期取得で共通の取得条件"""

import argparse
from pathlib import Path
from typing import Protocol

from ._cli_diagnostics import DiagnosticParser


DEFAULT_KNOWN_RELEASE_MONTHS = 3


class ParsedArgs(Protocol):
    """両コマンドで使う取得引数

    Attributes:
        url: scraper CLIへ渡す報道発表一覧ページURL
        from_file: scraper CLIへ渡す保存済みHTMLのパス
        archive_month_limit: scraper CLIへ渡す月別ページ取得上限
        all_archive_months: scraper CLIへすべての月別ページ取得を指定するか
        known_release_months: 既知URLとしてDBから取得する直近月数
        verbose: scraperの進捗を標準エラー出力に表示するかどうか
    """

    url: str
    from_file: Path | None
    archive_month_limit: int | None
    all_archive_months: bool
    known_release_months: int
    verbose: bool


def build_fetch_parser(diagnostics) -> DiagnosticParser:
    """記事取得・保存コマンドの引数定義を生成

    Args:
        diagnostics: 引数エラーの出力先

    Returns:
        `fetch_and_save_env_press` のCLI引数を解釈するparser
    """

    parser = DiagnosticParser(
        diagnostics,
        description=(
            "Fetch Ministry of the Environment press releases "
            "and save them to the database."
        ),
    )
    parser.add_argument(
        "--url",
        default="https://www.env.go.jp/press/index.html",
        help="HTTP(S) press list page URL to fetch.",
    )
    parser.add_argument(
        "--from-file",
        type=Path,
        help="Parse a saved HTML file through the scraper CLI.",
    )
    parser.add_argument(
        "--archive-month-limit",
        type=int,
        help="Number of archive month pages to fetch.",
    )
    parser.add_argument(
        "--all-archive-months",
        action="store_true",
        help="Fetch all archive month pages found on the index page.",
    )
    parser.add_argument(
        "--known-release-months",
        type=int,
        default=DEFAULT_KNOWN_RELEASE_MONTHS,
        help=(
            "Number of recent published months whose saved URLs are treated "
            "as known during archive crawling. Defaults to 3."
        ),
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Write scraper progress messages to stderr.",
    )
    return parser


def validate_fetch_args(
    parser: DiagnosticParser,
    args: argparse.Namespace,
) -> None:
    """記事取得・保存コマンドの引数組み合わせを検証

    Args:
        parser: エラー表示に使うCLI parser
        args: argparseで解釈済みのCLI引数

    Raises:
        SystemExit: argparseのエラーとして不正な組み合わせを拒否する場合
    """

    if args.from_file is not None and args.all_archive_months:
        parser.reject(
            "--from-file cannot be used with --all-archive-months."
        )
    if args.all_archive_months and args.archive_month_limit is not None:
        parser.reject(
            "--archive-month-limit cannot be used with --all-archive-months."
        )
    if args.known_release_months <= 0:
        parser.reject("--known-release-months must be greater than 0.")


def uses_archive_crawl(args: ParsedArgs) -> bool:
    """月別アーカイブ巡回を行う引数か判定

    Args:
        args: 記事取得・保存コマンドで受け取ったCLI引数

    Returns:
        scraper CLIで月別アーカイブへ進む場合はTrue
    """

    return args.all_archive_months or (
        args.archive_month_limit is not None
        and args.archive_month_limit > 0
    )
