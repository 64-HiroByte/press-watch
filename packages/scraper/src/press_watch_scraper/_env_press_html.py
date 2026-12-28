"""環境省の一覧HTMLから記事と月別リンクを抽出し、保存時の制限案内を判定"""

from dataclasses import dataclass
from datetime import date
import re

from bs4 import BeautifulSoup
from bs4.element import AttributeValueList, Tag

from ._url_validation import _InvalidUrlError, _has_same_origin, _resolve_http_url


BASE_URL = 'https://www.env.go.jp'
ATTR_ARIA_LABEL = 'aria-label'
ATTR_CLASS = 'class'
ATTR_HREF = 'href'
PARSER = 'lxml'

CLASS_ARCHIVE_MONTH_LINK = 'c-table-month__col__link'
CLASS_PRESS_DATE_HEADING = 'p-press-release-list__heading'
CLASS_PRESS_RELEASE_BLOCK = 'p-press-release-list__block'
CLASS_PRESS_RELEASE_LINK = 'c-news-link__link'
CLASS_SOURCE_CATEGORY_TAG = 'p-news-link__tag'

SELECTOR_ARCHIVE_MONTH_LINK = f'.{CLASS_ARCHIVE_MONTH_LINK}'
SELECTOR_PRESS_DATE_HEADING = f'.{CLASS_PRESS_DATE_HEADING}'
SELECTOR_PRESS_RELEASE_BLOCK = f'.{CLASS_PRESS_RELEASE_BLOCK}'
SELECTOR_PRESS_RELEASE_LINK = f'.{CLASS_PRESS_RELEASE_LINK}'
SELECTOR_SOURCE_CATEGORY_TAG = f'.{CLASS_SOURCE_CATEGORY_TAG}'

_YEAR_PATTERN = r'(?P<year>\d{4})年'
_MONTH_PATTERN = r'(?P<month>0?[1-9]|1[0-2])月'
_DAY_PATTERN = r'(?P<day>0?[1-9]|[12]\d|3[01])日'

_DATE_HEADING_RE = re.compile(
    rf'{_YEAR_PATTERN}{_MONTH_PATTERN}{_DAY_PATTERN}発表'
)
_MONTH_LINK_RE = re.compile(rf'{_YEAR_PATTERN}{_MONTH_PATTERN}')


class SnapshotAccessError(ValueError):
    """全月保存でアクセス制限の案内を検出した場合の例外"""


class InvalidPressReleaseUrlError(ValueError):
    """報道発表詳細ページURLが不正な場合の例外"""


class InvalidArchiveMonthUrlError(ValueError):
    """月別アーカイブURLが不正な場合の例外"""


@dataclass(frozen=True)
class PressRelease:
    """環境省の報道発表一覧ページから取得した報道発表

    Attributes:
        title: 報道発表のタイトル
        published_at: 報道発表日
        url: 報道発表詳細ページの絶対URL
        source_categories: 取得元ページに表示されているカテゴリ
    """

    title: str
    published_at: date
    url: str
    source_categories: tuple[str, ...]


@dataclass(frozen=True)
class ArchiveMonthLink:
    """環境省の報道発表一覧ページから取得した月別リンク

    Attributes:
        year: アーカイブ対象の年
        month: アーカイブ対象の月
        url: 月別アーカイブページの絶対URL
    """

    year: int
    month: int
    url: str


def check_access_notice(html: str) -> None:
    """記事リンクの文言を除いて全月保存を中止する案内を検出

    Args:
        html: 保存前に復号した一覧または月別ページのHTML

    Raises:
        SnapshotAccessError: アクセス制限やメンテナンスの案内を検出した場合
    """
    soup = BeautifulSoup(html, PARSER)
    notice = re.compile(
        r'アクセス制限|アクセスが集中|メンテナンス中|access denied|service unavailable', re.I,
    )
    article_links = f'{SELECTOR_PRESS_RELEASE_BLOCK} a{SELECTOR_PRESS_RELEASE_LINK}'
    for link in soup.select(f'.p-press-release-list {article_links}'):
        link.decompose()
    joined_text = ''.join(line.strip() for line in soup.get_text(strip=True).splitlines())
    if notice.search(_tag_text(soup)) or notice.search(joined_text):
        raise SnapshotAccessError()


def parse_press_releases(
    html: str,
    base_url: str = BASE_URL,
    *,
    strict: bool = False,
) -> list[PressRelease]:
    """環境省の報道発表一覧HTMLから報道発表を抽出

    Args:
        html: 報道発表一覧ページのHTML
        base_url: 相対URLを絶対URLへ変換するための基準URL
        strict: 全月保存時に一覧構造と記事なしの明示を確認するか

    Returns:
        抽出した報道発表のリスト

    Raises:
        InvalidPressReleaseUrlError: 発表リンクのURLが保存条件を満たさない場合
        ValueError: 全月保存で一覧本文や記事0件の理由を確認できない場合
    """

    soup = BeautifulSoup(html, PARSER)
    items: list[PressRelease] = []

    for block in soup.select(SELECTOR_PRESS_RELEASE_BLOCK):
        # 日付見出しがないブロックは、発表日の判断ができないため扱わない。
        heading = block.select_one(SELECTOR_PRESS_DATE_HEADING)
        if heading is None:
            continue

        published_at = _parse_heading_date(_tag_text(heading))
        if published_at is None:
            continue

        for link in block.select(SELECTOR_PRESS_RELEASE_LINK):
            title = _tag_text(link)
            href = _attr_value(link, ATTR_HREF)
            if not title or href is None:
                continue
            try:
                release_url = _resolve_http_url(base_url, href)
            except _InvalidUrlError as exc:
                raise InvalidPressReleaseUrlError(
                    'invalid press release URL: '
                    f'validation={exc.reason}'
                ) from exc

            items.append(
                PressRelease(
                    title=title,
                    published_at=published_at,
                    url=release_url,
                    source_categories=_source_categories_for_link(
                        link,
                        block,
                    ),
                )
            )

    if strict:
        listing = soup.select_one('.p-press-release-list')
        if listing is None or (
            not items and not _is_empty_archive(listing, soup, base_url)
        ):
            raise ValueError('unconfirmed archive listing')
    return items


def _is_empty_archive(listing: Tag, soup: BeautifulSoup, base_url: str) -> bool:
    """月別表などの案内と区別して掲載なしの明示を確認

    Args:
        listing: 記事を抽出できなかった一覧
        soup: 月別ページ全体
        base_url: 巡回対象の月別URL

    Returns:
        掲載なしの表示を確認でき、見出しが対象年月と矛盾しない場合はTrue
    """
    if listing.find('details') is not None:
        return False
    heading = soup.find('h1')
    if heading is not None:
        month = _MONTH_LINK_RE.fullmatch(_tag_text(heading))
        if month is None or base_url != (
            f"{BASE_URL}/press/{month['year']}{int(month['month']):02d}.html"
        ):
            return False
    if not listing.find('a') and re.fullmatch(
        r'(?:該当する)?報道発表はありません。?', _tag_text(listing)
    ):
        return True
    if heading is None:
        return False
    # 掲載なしの本文と同じ一覧内に月別表と付属機関の案内が続く。
    for nav in listing.select(
        ':scope > .c-table-month, :scope > .c-table-old-month__block, '
        ':scope > .p-press-release-list__affiliated-organization'
    ):
        nav.decompose()
    return (
        listing.find('a') is None
        and _tag_text(listing) in {
            '現在、掲載情報はありません。', '現在、掲載情報はありません。 月別一覧',
        }
    )


def parse_archive_month_links(
    html: str,
    base_url: str = BASE_URL,
    *,
    strict: bool = False,
) -> list[ArchiveMonthLink]:
    """環境省の報道発表一覧HTMLから月別リンクを抽出

    Args:
        html: 報道発表一覧ページのHTML
        base_url: 相対URLを絶対URLへ変換するための基準URL
        strict: 公式一覧の全月保存用に所属と年月別の送信先を検査するか

    Returns:
        抽出した月別アーカイブリンクのリスト

    Raises:
        InvalidArchiveMonthUrlError: 月別リンクが巡回条件を満たさない場合
    """

    soup = BeautifulSoup(html, PARSER)
    items: list[ArchiveMonthLink] = []

    links = soup.select(SELECTOR_ARCHIVE_MONTH_LINK)
    if strict:
        entries = soup.select('.c-table-month a, .c-table-month__table a')
        if not entries or links != entries:
            raise InvalidArchiveMonthUrlError('unconfirmed archive links')
    for link in links:
        href = _attr_value(link, ATTR_HREF)
        aria_label = _attr_value(link, ATTR_ARIA_LABEL) or ''
        # 巡回順を決めるため、aria-labelの年月表記を使う。
        match = _MONTH_LINK_RE.fullmatch(aria_label)
        if href is None or match is None:
            if strict:
                raise InvalidArchiveMonthUrlError('incomplete archive link')
            continue
        try:
            archive_url = _resolve_http_url(base_url, href)
        except _InvalidUrlError as exc:
            raise InvalidArchiveMonthUrlError(
                'invalid archive month URL: '
                f'validation={exc.reason}'
            ) from exc
        if not _has_same_origin(
            base_url,
            archive_url,
        ):
            raise InvalidArchiveMonthUrlError(
                'invalid archive month URL: '
                'validation=cross_origin'
            ) from _InvalidUrlError('cross_origin')

        year = int(match.group('year'))
        month = int(match.group('month'))
        if strict and (row := link.find_parent('tr')) is not None:
            year_cell = row.find(['th', 'td'])
            if year_cell is None or _tag_text(year_cell) != f'{year}年':
                raise InvalidArchiveMonthUrlError('unexpected archive year')
        if strict and (
            archive_url != f'{BASE_URL}/press/{year:04d}{month:02d}.html'
            or not re.fullmatch(rf'(?:{year}年)?(?:{month:02d}|{month})月', _tag_text(link))
            or '?' in href or '#' in href
        ):
            raise InvalidArchiveMonthUrlError('unexpected archive path')
        items.append(
            ArchiveMonthLink(
                year=year,
                month=month,
                url=archive_url,
            )
        )

    return items


def _attr_value(tag: Tag, name: str) -> str | None:
    """BeautifulSoupの属性値を文字列として取得

    Args:
        tag: 属性を取得するHTMLタグ
        name: 取得する属性名

    Returns:
        文字列化した属性値、属性がない場合はNone
    """

    value = tag.get(name)
    if isinstance(value, str):
        return value
    if isinstance(value, AttributeValueList):
        return ' '.join(str(part) for part in value)
    return None


def _normalize_text(value: str) -> str:
    """スクレイピングした文字列の連続空白を1つに整理

    Args:
        value: 正規化する文字列

    Returns:
        連続空白を整理した文字列
    """

    return ' '.join(value.split())


def _tag_text(tag: Tag) -> str:
    """HTMLタグから表示テキストを抽出して正規化

    Args:
        tag: テキストを抽出するHTMLタグ

    Returns:
        正規化した表示テキスト
    """

    return _normalize_text(tag.get_text(separator=' ', strip=True))


def _source_categories_for_link(link: Tag, block: Tag) -> tuple[str, ...]:
    """報道発表リンクに対応する取得元カテゴリを抽出

    Args:
        link: 報道発表詳細ページへのリンク
        block: 日付ごとの報道発表ブロック

    Returns:
        リンクに近い発表要素内のカテゴリ一覧
    """

    container = _press_release_container(link, block)
    return tuple(
        category
        for tag in container.select(SELECTOR_SOURCE_CATEGORY_TAG)
        if (category := _tag_text(tag))
    )


def _press_release_container(link: Tag, block: Tag) -> Tag:
    """報道発表リンクに対応する最小のHTML要素を取得

    Args:
        link: 報道発表詳細ページへのリンク
        block: 日付ごとの報道発表ブロック

    Returns:
        リンクを含むli要素、見つからない場合はリンク自身
    """

    for parent in link.parents:
        if parent is block:
            break
        if isinstance(parent, Tag) and parent.name == 'li':
            return parent

    return link


def _parse_heading_date(value: str) -> date | None:
    """報道発表日の見出し文字列から日付を抽出

    Args:
        value: 報道発表日の見出し文字列

    Returns:
        抽出した日付、無効な日付の場合はNone
    """

    match = _DATE_HEADING_RE.fullmatch(value)
    if not match:
        return None

    year = int(match.group('year'))
    month = int(match.group('month'))
    day = int(match.group('day'))

    try:
        return date(year, month, day)
    except ValueError:
        return None
