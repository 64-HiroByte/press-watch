"""scraper CLIの起動準備、取得条件の変換と結果の復元"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date
import json
import os
from pathlib import Path
import shutil
import tempfile

from . import _scraper_process
from ._fetch_arguments import ParsedArgs, uses_archive_crawl


SCRAPER_COMMAND_PREFIX = (
    "uv",
    "run",
    "--locked",
    "python",
    "-m",
    "press_watch_scraper",
)
SCRAPER_ENV_KEYS = (
    "HOME",
    "PATH",
    "TMPDIR",
    "LANG",
    "LC_ALL",
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
    "XDG_CACHE_HOME",
    "UV_CACHE_DIR",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "NO_PROXY",
    "http_proxy",
    "https_proxy",
    "no_proxy",
)


class ScraperFailure(RuntimeError):
    """scraperの異常終了時に終了コードと専用パイプの診断を保持する例外"""

    def __init__(self, code: int, diagnostic: str) -> None:
        """CLIの表示用に終了コードと診断を分けて保持

        Args:
            code: scraperの終了コード
            diagnostic: 専用パイプから受け取ったエラー。診断がなければ空文字列
        """
        super().__init__(code)
        self.code = code
        self.diagnostic = diagnostic


@dataclass(frozen=True)
class ScraperCliRelease:
    """scraper CLI のJSONから復元した報道発表

    Attributes:
        title: 報道発表のタイトル
        published_at: 報道発表日
        url: 報道発表詳細ページのURL
        source_categories: 取得元ページに表示されたカテゴリ
    """

    title: str
    published_at: date
    url: str
    source_categories: tuple[str, ...]


@dataclass(frozen=True)
class CollectedPressReleases:
    """記事取得・保存コマンドがDBへ渡す取得結果

    Attributes:
        source_url: scraper CLIで指定された取得元URLまたはファイルパス
        releases: DB保存serviceへ渡す報道発表
        fetched_page_urls: scraper CLIが取得対象として解析したページURL
        stop_reason: 月別巡回が正常終了した理由
    """

    source_url: str
    releases: tuple[ScraperCliRelease, ...]
    fetched_page_urls: tuple[str, ...]
    stop_reason: str | None

    @property
    def fetched_count(self) -> int:
        """取得件数

        Returns:
            scraper CLIから受け取った報道発表の件数
        """

        return len(self.releases)


def scraper_is_ready() -> bool:
    """定期取得の準備時にscraperの実行環境を確認

    Returns:
        PATHでuvが見つかり、scraper用Pythonのファイルが存在する場合はTrue
    """

    return bool(shutil.which("uv")) and (
        _scraper_package_dir() / ".venv/bin/python"
    ).is_file()


def collect_releases_from_scraper_cli(
    args: ParsedArgs,
    stderr: object,
    known_release_urls: Collection[str],
) -> CollectedPressReleases:
    """既存scraper CLIを実行してJSONスナップショットを取得

    Args:
        args: 記事取得・保存コマンドで受け取ったCLI引数
        stderr: verbose時にscraper CLIの進捗を転送する出力先
        known_release_urls: scraper 側で取得済みとして扱う報道発表URL

    Returns:
        scraper CLIのstdout JSONから復元した取得結果

    Raises:
        ScraperFailure: scraper CLIが異常終了した場合
        RuntimeError: 取得結果や診断の読み取り、または進捗の転送に失敗した場合
        json.JSONDecodeError: scraper CLIのstdoutがJSONとして読めない場合
        KeyError: scraper CLIのJSONに必要なキーがない場合
        ValueError: 報道発表日を日付に変換できない場合
        OSError: 一時ファイルの操作や子プロセスの起動に失敗した場合
    """

    scraper_dir = _scraper_package_dir()
    env = _scraper_env(scraper_dir)
    known_release_urls_file: Path | None = None
    try:
        if known_release_urls and uses_archive_crawl(args):
            known_release_urls_file = _write_known_release_urls_file(
                known_release_urls,
            )
        command = _scraper_command(
            args,
            known_release_urls_file=known_release_urls_file,
        )
        completed = _scraper_process.run_scraper_process(
            command,
            cwd=scraper_dir,
            env=env,
            progress_output=stderr,
            forward_progress=args.verbose,
            public_arguments_start=len(SCRAPER_COMMAND_PREFIX),
        )
    finally:
        if known_release_urls_file is not None:
            known_release_urls_file.unlink(missing_ok=True)

    if completed.returncode != 0:
        raise ScraperFailure(completed.returncode, completed.stderr)

    return _parse_scraper_snapshot(completed.stdout)


def _scraper_command(
    args: ParsedArgs,
    *,
    known_release_urls_file: Path | None = None,
) -> list[str]:
    """scraper CLIを呼び出すコマンド列を組み立てる

    Args:
        args: scraper CLIへ渡す取得条件
        known_release_urls_file: scraper CLIへ渡す既知URLファイル

    Returns:
        scraper子プロセスへ渡すコマンド引数列
    """

    command = [
        *SCRAPER_COMMAND_PREFIX,
        "--url",
        args.url,
    ]
    if args.from_file is not None:
        command.extend(["--from-file", str(args.from_file.resolve())])
    if args.archive_month_limit is not None:
        command.extend(
            ["--archive-month-limit", str(args.archive_month_limit)]
        )
    if args.all_archive_months:
        command.append("--all-archive-months")
    if known_release_urls_file is not None:
        command.extend(
            ["--known-release-urls-file", str(known_release_urls_file)]
        )
    if args.verbose:
        command.append("--verbose")
    return command


def _write_known_release_urls_file(
    known_release_urls: Collection[str],
) -> Path:
    """scraper CLIへ渡す既知URLファイルを作成

    Args:
        known_release_urls: DB保存済みとして扱う報道発表詳細ページURL

    Returns:
        改行区切りで既知URLを書き出した一時ファイルのパス
    """

    path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            delete=False,
        ) as file:
            path = Path(file.name)
            for source_url in sorted(set(known_release_urls)):
                file.write(f"{source_url}\n")
    except Exception:
        if path is not None:
            path.unlink(missing_ok=True)
        raise

    if path is None:
        raise RuntimeError("known release URL temporary file was not created")
    return path


def _scraper_env(scraper_dir: Path) -> dict[str, str]:
    """scraper CLIに必要な環境変数を作成

    Args:
        scraper_dir: scraperパッケージのディレクトリ

    Returns:
        実行環境とHTTP取得に必要な値へ限定した環境変数
    """

    env = {
        key: value
        for key in SCRAPER_ENV_KEYS
        if (value := os.environ.get(key)) is not None
    }
    scraper_src = str(scraper_dir / "src")
    env["PYTHONPATH"] = scraper_src
    env["PYTHONUTF8"] = "1"
    return env


def _scraper_package_dir() -> Path:
    """リポジトリ内のscraperパッケージディレクトリを返す

    Returns:
        `packages/scraper` の絶対パス
    """

    repo_root = Path(__file__).resolve().parents[5]
    return repo_root / "packages" / "scraper"


def _parse_scraper_snapshot(json_text: str) -> CollectedPressReleases:
    """scraper CLIのJSONを記事取得・保存コマンド用のデータへ変換

    Args:
        json_text: scraper CLIがstdoutへ出したJSONスナップショット

    Returns:
        DB保存serviceへ渡せる形に復元した取得結果

    Raises:
        json.JSONDecodeError: JSONとして読めない場合
        KeyError: 必要なキーがJSONに存在しない場合
        ValueError: `published_at` が日付文字列として読めない場合
    """

    payload = json.loads(json_text)
    releases = tuple(
        ScraperCliRelease(
            title=str(item["title"]),
            published_at=date.fromisoformat(str(item["published_at"])),
            url=str(item["url"]),
            source_categories=tuple(item.get("source_categories") or ()),
        )
        for item in payload["items"]
    )

    return CollectedPressReleases(
        source_url=str(payload["source_url"]),
        releases=releases,
        fetched_page_urls=tuple(payload.get("fetched_page_urls") or ()),
        stop_reason=payload.get("stop_reason"),
    )
