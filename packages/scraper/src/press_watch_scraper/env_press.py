"""環境省の報道発表一覧から巡回対象を選び、月別の取得結果を集約"""

from collections.abc import Callable, Collection
from dataclasses import dataclass
from time import sleep
from typing import Literal, Protocol

# 分離前から利用できた取得関数や例外は、従来のimport先からも参照できるようにする。
from ._env_press_html import (
    BASE_URL,
    ArchiveMonthLink,
    InvalidArchiveMonthUrlError,
    InvalidPressReleaseUrlError,
    PressRelease,
    SnapshotAccessError,
    parse_archive_month_links,
    parse_press_releases,
)
from ._env_press_http import (
    CHARSET,
    PRESS_INDEX_URL,
    REQUEST_INTERVAL_SECONDS,
    UNSAFE_REDIRECT_REASON,
    USER_AGENT,
    InvalidFetchUrlError,
    RobotsCheckError,
    SnapshotIncompleteBodyError,
    SnapshotPartialResponseError,
    SnapshotRedirectError,
    SnapshotResponseError,
    fetch_press_page_html,
    prepare_fetcher,
)


CrawlStopReason = Literal[
    'archive_month_limit_reached',
    'duplicate_release_detected',
    'archive_month_links_exhausted',
]


@dataclass(frozen=True)
class PressReleaseCrawlResult:
    """月別アーカイブページ巡回で取得した報道発表

    Attributes:
        releases: 月別アーカイブページから取得した報道発表
        archive_month_links: 巡回候補として抽出した月別リンク
        fetched_page_urls: 報道発表の取得対象として解析した月別ページURL
        stop_reason: 正常に巡回を終了した理由
    """

    releases: tuple[PressRelease, ...]
    archive_month_links: tuple[ArchiveMonthLink, ...]
    fetched_page_urls: tuple[str, ...]
    stop_reason: CrawlStopReason


class CrawlStateObserver(Protocol):
    """月別巡回のページ計画と解析状態を受け取るobserver"""

    def register_archive_pages(
        self,
        archive_links: tuple[ArchiveMonthLink, ...],
    ) -> None:
        """巡回対象の月別ページを登録

        Args:
            archive_links: 実際に巡回する年月降順の月別リンク
        """

        ...

    def mark_parsing(self, url: str) -> None:
        """ページ解析開始を記録

        Args:
            url: 解析を開始するページURL
        """

        ...

    def mark_parsed(self, url: str) -> None:
        """ページ解析成功を記録

        Args:
            url: 解析に成功したページURL
        """

        ...

    def mark_parse_failed(self, url: str, exc: Exception) -> None:
        """ページ解析失敗を記録

        Args:
            url: 解析に失敗したページURL
            exc: 解析処理が送出した例外
        """

        ...


def crawl_press_releases(
    start_url: str = PRESS_INDEX_URL,
    archive_month_limit: int = 0,
    all_archive_months: bool = False,
    fetcher: Callable[[str], str] | None = None,
    known_release_urls: Collection[str] | None = None,
    request_interval_seconds: float = REQUEST_INTERVAL_SECONDS,
    sleeper: Callable[[float], None] = sleep,
    progress: Callable[[str], None] | None = None,
    observer: CrawlStateObserver | None = None,
    snapshot_urls: set[str] | None = None,
) -> PressReleaseCrawlResult:
    """月別アーカイブページを巡回して報道発表を取得

    Args:
        start_url: 月別リンクを抽出する報道発表一覧ページURL
        archive_month_limit: 取得する月別アーカイブページ数
        all_archive_months: 月別リンク候補をすべて巡回するかどうか
        fetcher: URLを受け取りHTMLを返す取得関数
        known_release_urls: 取得済みとして扱う報道発表詳細ページURL
        request_interval_seconds: HTTP要求開始の最小間隔
        sleeper: 不足する要求間隔の待機に使う関数
        progress: 月別ページの処理状況を通知する関数
        observer: ページ計画と解析状態を通知するobserver
        snapshot_urls: 公式一覧の全月保存時に検査済みの月別URLを登録する集合

    Returns:
        月別アーカイブページから取得した報道発表と巡回情報

    Raises:
        ValueError: 月別ページ数や待機秒数が不正、または全月保存の一覧検査に失敗した場合
    """

    if archive_month_limit < 0:
        raise ValueError(
            'archive_month_limit must be greater than or equal to 0'
        )
    if all_archive_months and archive_month_limit > 0:
        raise ValueError(
            'archive_month_limit cannot be used with all_archive_months'
        )
    if request_interval_seconds <= 0:
        raise ValueError(
            'request_interval_seconds must be greater than 0'
        )
    if fetcher is None:
        fetcher = prepare_fetcher(
            interval_seconds=request_interval_seconds,
            sleeper=sleeper,
            progress=progress,
            snapshot_urls=snapshot_urls,
        )

    # 月別巡回では、index.htmlからは月別リンクだけを拾う。
    # 報道発表データは各月別ページから取得する。
    index_html = fetcher(start_url)
    if observer is not None:
        observer.mark_parsing(start_url)
    try:
        archive_month_links = parse_archive_month_links(
            index_html,
            base_url=start_url,
            strict=snapshot_urls is not None,
        )
        if snapshot_urls is not None:
            snapshot_urls.update(link.url for link in archive_month_links)
    except Exception as exc:
        if observer is not None:
            observer.mark_parse_failed(start_url, exc)
        raise
    if observer is not None:
        observer.mark_parsed(start_url)
    unique_archive_links = _unique_archive_month_links(archive_month_links)
    selected_archive_links = _select_archive_month_links(
        archive_month_links,
        limit=None if all_archive_months else archive_month_limit,
    )
    if observer is not None:
        observer.register_archive_pages(tuple(selected_archive_links))

    releases: list[PressRelease] = []
    fetched_page_urls: list[str] = []
    known_urls = set(known_release_urls or set())
    # 同じ発表かどうかは、タイトルや日付ではなく詳細ページURLで判断する。
    seen_release_urls: set[str] = set(known_urls)
    stop_reason: CrawlStopReason | None = None

    archive_page_count = len(selected_archive_links)
    for page_number, archive_link in enumerate(
        selected_archive_links,
        start=1,
    ):
        if progress is not None:
            progress(
                f'archive page {page_number}/{archive_page_count}: '
                f'{archive_link.year:04d}-{archive_link.month:02d}'
            )
        page_releases = _fetch_archive_page_releases(
            archive_link,
            fetcher,
            observer=observer,
            strict=snapshot_urls is not None,
        )
        fetched_page_urls.append(archive_link.url)

        # 新しい月から順に見るため、既知URLだけの月に着いたら
        # それより古い月も取得済みとみなして巡回を止める。
        if _contains_only_known_releases(page_releases, known_urls):
            stop_reason = 'duplicate_release_detected'
            break

        _append_unseen_releases(
            releases,
            page_releases,
            seen_release_urls,
        )

    # stop_reasonには正常に止まった理由だけを入れる。
    # 取得や解析の失敗は、ここでは止めずに呼び出し元へ伝える。
    if stop_reason is None:
        stop_reason = _crawl_stop_reason_after_selected_pages(
            selected_archive_links,
            unique_archive_links,
        )

    return PressReleaseCrawlResult(
        releases=tuple(releases),
        archive_month_links=tuple(archive_month_links),
        fetched_page_urls=tuple(fetched_page_urls),
        stop_reason=stop_reason,
    )


def _fetch_archive_page_releases(
    archive_link: ArchiveMonthLink,
    fetcher: Callable[[str], str],
    *,
    observer: CrawlStateObserver | None = None,
    strict: bool = False,
) -> list[PressRelease]:
    """月別ページを取得して報道発表を抽出

    Args:
        archive_link: 取得対象の月別リンク
        fetcher: URLを受け取りHTMLを返す取得関数
        observer: ページ解析状態を通知するobserver
        strict: 全月保存時に一覧構造と空月の明示を確認するか

    Returns:
        月別ページから抽出した報道発表
    """

    html = fetcher(archive_link.url)
    if observer is not None:
        observer.mark_parsing(archive_link.url)
    try:
        if strict:
            releases = parse_press_releases(html, base_url=archive_link.url, strict=True)
        else:
            releases = parse_press_releases(html, base_url=archive_link.url)
    except Exception as exc:
        if observer is not None:
            observer.mark_parse_failed(archive_link.url, exc)
        raise
    if observer is not None:
        observer.mark_parsed(archive_link.url)
    return releases


def _contains_only_known_releases(
    releases: list[PressRelease],
    known_release_urls: Collection[str],
) -> bool:
    """月別ページ内の発表がすべて取得済みか判定

    Args:
        releases: 月別ページから抽出した報道発表
        known_release_urls: 取得済みとして扱う報道発表詳細ページURL

    Returns:
        発表が1件以上あり、すべて取得済みURLの場合はTrue
    """

    return bool(releases) and all(
        release.url in known_release_urls for release in releases
    )


def _append_unseen_releases(
    destination: list[PressRelease],
    releases: list[PressRelease],
    seen_release_urls: set[str],
) -> None:
    """未見の報道発表だけを追加

    Args:
        destination: 追加先の報道発表リスト
        releases: 追加候補の報道発表
        seen_release_urls: 追加済みとして扱う報道発表詳細ページURL
    """

    for release in releases:
        if release.url in seen_release_urls:
            continue
        seen_release_urls.add(release.url)
        destination.append(release)


def _crawl_stop_reason_after_selected_pages(
    selected_archive_links: list[ArchiveMonthLink],
    archive_month_links: list[ArchiveMonthLink],
) -> CrawlStopReason:
    """選択済み月別ページを巡回し終えた場合の停止理由を判定

    Args:
        selected_archive_links: 実際に巡回対象として選んだ月別リンク
        archive_month_links: URL重複を除外した月別リンク候補

    Returns:
        月別ページ数上限または候補枯渇を表す停止理由
    """

    if len(selected_archive_links) < len(archive_month_links):
        return 'archive_month_limit_reached'
    return 'archive_month_links_exhausted'


def _unique_archive_month_links(
    archive_month_links: list[ArchiveMonthLink],
) -> list[ArchiveMonthLink]:
    """月別リンクの表示順を保ちながらURL重複を除外

    Args:
        archive_month_links: 月別リンク候補

    Returns:
        URL重複を除外した月別リンク
    """

    items: list[ArchiveMonthLink] = []
    seen_urls: set[str] = set()

    for link in archive_month_links:
        # 同じ月別ページが複数箇所に出ても、取得は1回だけにする。
        if link.url in seen_urls:
            continue
        seen_urls.add(link.url)
        items.append(link)

    return items


def _select_archive_month_links(
    archive_month_links: list[ArchiveMonthLink],
    limit: int | None,
) -> list[ArchiveMonthLink]:
    """年月の新しい順で巡回対象の月別リンクを選択

    Args:
        archive_month_links: 月別リンク候補
        limit: 返す月別リンク数、Noneの場合は全件

    Returns:
        URL重複を除外し、年月降順に並べた月別リンク
    """

    unique_links = _unique_archive_month_links(archive_month_links)
    # HTML上の並びに依存せず、年月の新しい順に巡回する。
    latest_first_links = sorted(
        unique_links,
        key=lambda link: (link.year, link.month),
        reverse=True,
    )
    if limit is None:
        return latest_first_links
    return latest_first_links[:limit]
