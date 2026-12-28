"""HTTP URLの解決、文字列の検証とオリジンの比較"""

import re
from typing import Literal
from urllib.parse import urljoin, urlsplit


HTTP_URL_SCHEMES = frozenset({'http', 'https'})
UNSAFE_ASCII_URL_CHARACTERS = frozenset('<>"\\^`{|}')
INVALID_PERCENT_ESCAPE_RE = re.compile(r'%(?![0-9A-Fa-f]{2})')

UrlValidationReason = Literal[
    'unsupported_scheme',
    'credentials_not_allowed',
    'non_ascii_character',
    'unsafe_character',
    'invalid_percent_escape',
    'invalid_host_or_port',
    'cross_origin',
]


class _InvalidUrlError(ValueError):
    """URL検証の固定理由コードを保持する内部例外"""

    def __init__(self, reason: UrlValidationReason) -> None:
        """URL検証理由を保持

        Args:
            reason: URLを拒否した固定理由コード
        """

        self.reason = reason
        super().__init__(reason)


def _resolve_http_url(base_url: str, href: str) -> str:
    """相対URLをHTTPまたはHTTPSの絶対URLへ変換

    Args:
        base_url: 相対URLを解決する基準URL
        href: HTMLのhref属性値

    Returns:
        HTTPまたはHTTPSの絶対URL

    Raises:
        _InvalidUrlError: URLが保存・取得条件を満たさない場合
    """

    for value in (base_url, href):
        reason = _unsafe_url_reason(value)
        if reason is not None:
            raise _InvalidUrlError(reason)

    try:
        resolved_url = urljoin(base_url, href)
        parsed_url = urlsplit(resolved_url)
        _ = parsed_url.port
    except ValueError as exc:
        raise _InvalidUrlError('invalid_host_or_port') from exc

    if parsed_url.scheme.lower() not in HTTP_URL_SCHEMES:
        raise _InvalidUrlError('unsupported_scheme')
    if parsed_url.username is not None or parsed_url.password is not None:
        raise _InvalidUrlError('credentials_not_allowed')
    if parsed_url.hostname is None or '%' in parsed_url.netloc:
        raise _InvalidUrlError('invalid_host_or_port')
    return resolved_url


def _unsafe_url_reason(value: str) -> UrlValidationReason | None:
    """ASCII URIとして扱わない理由を判定

    Args:
        value: URLまたはhref属性値

    Returns:
        URLを拒否する固定理由コード、有効な文字列の場合はNone
    """

    if not value.isascii():
        return 'non_ascii_character'
    if any(
        character.isspace()
        or ord(character) < 0x20
        or ord(character) == 0x7F
        or character in UNSAFE_ASCII_URL_CHARACTERS
        for character in value
    ):
        return 'unsafe_character'
    if INVALID_PERCENT_ESCAPE_RE.search(value) is not None:
        return 'invalid_percent_escape'
    return None


def _has_same_origin(base_url: str, target_url: str) -> bool:
    """2つのURLが同一オリジンか判定

    Args:
        base_url: 比較基準のURL
        target_url: 比較対象のURL

    Returns:
        スキーム、ホスト、ポートが一致する場合はTrue
    """

    base_origin = _url_origin(base_url)
    target_origin = _url_origin(target_url)
    return base_origin is not None and base_origin == target_origin


def _url_origin(url: str) -> tuple[str, str, int] | None:
    """URLから同一オリジン判定用の値を取得

    Args:
        url: 判定対象のURL

    Returns:
        スキーム、ホスト、ポートの組、不正なURLの場合はNone
    """

    try:
        parsed_url = urlsplit(url)
        scheme = parsed_url.scheme.lower()
        hostname = parsed_url.hostname
        if scheme not in HTTP_URL_SCHEMES or hostname is None:
            return None
        port = parsed_url.port
    except ValueError:
        return None

    if port is None:
        port = 443 if scheme == 'https' else 80
    return scheme, hostname, port
