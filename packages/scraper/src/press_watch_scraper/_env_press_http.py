"""環境省の報道発表ページのHTTP取得と送信前・保存前の検査"""

from collections.abc import Callable
from email.message import Message
from functools import partial
import http.client
import re
from time import monotonic, sleep
from typing import Any, NoReturn
from urllib.error import HTTPError
from urllib.parse import urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser
from urllib.request import (
    HTTPHandler,
    HTTPRedirectHandler,
    HTTPSHandler,
    Request,
    build_opener,
)

from ._env_press_html import BASE_URL, check_access_notice
from ._robots import RobotsCheckError, parse_robots
from ._url_validation import (
    UrlValidationReason,
    _has_same_origin,
    _InvalidUrlError,
    _resolve_http_url,
    _url_origin,
)


PRESS_INDEX_URL = f'{BASE_URL}/press/index.html'
USER_AGENT = f'PressWatchScraper/0.1 (+{PRESS_INDEX_URL})'

CHARSET = 'utf-8'
USER_AGENT_HEADER = 'User-Agent'
REQUEST_INTERVAL_SECONDS = 3.0
UNSAFE_REDIRECT_REASON = 'redirect target rejected'
MAX_ROBOTS_BODY_BYTES = 512 * 1024

ROBOTS_DISALLOWED = 'robots check failed: disallowed'
ROBOTS_REDIRECT_REJECTED = 'robots check failed: redirect rejected'
ROBOTS_HTTP_ERROR = 'robots check failed: HTTP error'
ROBOTS_FETCH_FAILED = 'robots check failed: fetch failed'
ROBOTS_INVALID_RESPONSE = 'robots check failed: invalid response'
ROBOTS_UNEXPECTED_RESPONSE = 'robots check failed: unexpected response'
ROBOTS_INCOMPLETE_BODY = 'robots check failed: incomplete body'
ROBOTS_BODY_TOO_LARGE = 'robots check failed: body too large'


class _RequestRateLimiter:
    """HTTP要求の開始間隔と実行内のrobots解析結果を共有する内部制御"""

    def __init__(
        self,
        interval_seconds: float = REQUEST_INTERVAL_SECONDS,
        *,
        clock: Callable[[], float] = monotonic,
        sleeper: Callable[[float], None] = sleep,
        progress: Callable[[str], None] | None = None,
    ) -> None:
        """要求間隔と時刻・待機処理を保持

        Args:
            interval_seconds: 連続する要求開始の最小間隔
            clock: 経過時間の計測に使う単調増加時計
            sleeper: 不足時間の待機に使う関数
            progress: 待機と要求開始を通知する関数

        Raises:
            ValueError: 要求間隔が0秒以下の場合
        """

        if interval_seconds <= 0:
            raise ValueError(
                'interval_seconds must be greater than 0'
            )
        self._interval_seconds = interval_seconds
        self._clock = clock
        self._sleeper = sleeper
        self._progress = progress
        self._first_request_started_at: float | None = None
        self._last_request_started_at: float | None = None
        self._request_count = 0
        self._robots_cache: dict[
            tuple[tuple[str, str, int] | None, bool], RobotFileParser
        ] = {}

    def wait(self) -> None:
        """次のHTTP要求を開始できるまで待機"""

        request_number = self._request_count + 1
        while self._last_request_started_at is not None:
            elapsed_seconds = self._clock() - self._last_request_started_at
            remaining_seconds = self._interval_seconds - elapsed_seconds
            if remaining_seconds <= 0:
                break
            self._notify_progress(
                f'waiting {remaining_seconds:g}s before request '
                f'{request_number}'
            )
            self._sleeper(remaining_seconds)

        progress_time = self._clock()
        first_request_started_at = (
            self._first_request_started_at
            if self._first_request_started_at is not None
            else progress_time
        )
        elapsed_since_first = progress_time - first_request_started_at
        self._notify_progress(
            f'request {request_number} started at '
            f'+{elapsed_since_first:.3f}s'
        )
        request_started_at = self._clock()
        if self._first_request_started_at is None:
            self._first_request_started_at = request_started_at
        self._last_request_started_at = request_started_at
        self._request_count = request_number

    def _notify_progress(self, message: str) -> None:
        """設定されている場合だけ進捗を通知

        Args:
            message: 待機または要求開始の進捗メッセージ
        """

        if self._progress is not None:
            self._progress(message)


class _RateLimitedHTTPHandler(HTTPHandler):
    """HTTP要求を送る前に、他の要求と共通の最小間隔を確保するハンドラー"""

    def __init__(
        self,
        rate_limiter: _RequestRateLimiter,
        before_request: Callable[[Request], None] | None = None,
    ) -> None:
        """送信前の確認に使う関数と要求の間隔を管理するオブジェクトを保持

        Args:
            rate_limiter: 同じ実行内の要求間隔制御
            before_request: HTTP送信前の許可確認
        """
        super().__init__()
        self._rate_limiter = rate_limiter
        self._before_request = before_request

    def http_open(self, req: Request) -> Any:
        """HTTP要求を送信

        Args:
            req: 送信対象のHTTP Request

        Returns:
            HTTPレスポンス
        """

        if self._before_request is not None:
            self._before_request(req)
        self._rate_limiter.wait()
        return self.do_open(http.client.HTTPConnection, req)


class _RateLimitedHTTPSHandler(HTTPSHandler):
    """HTTPS要求を送る前に、他の要求と共通の最小間隔を確保するハンドラー"""

    def __init__(
        self,
        rate_limiter: _RequestRateLimiter,
        before_request: Callable[[Request], None] | None = None,
    ) -> None:
        """送信前の確認に使う関数と要求の間隔を管理するオブジェクトを保持

        Args:
            rate_limiter: 同じ実行内の要求間隔制御
            before_request: HTTP送信前の許可確認
        """
        super().__init__()
        self._rate_limiter = rate_limiter
        self._before_request = before_request

    def https_open(self, req: Request) -> Any:
        """HTTPS要求を送信

        Args:
            req: 送信対象のHTTPS Request

        Returns:
            HTTPSレスポンス
        """

        if self._before_request is not None:
            self._before_request(req)
        self._rate_limiter.wait()
        return self.do_open(
            http.client.HTTPSConnection,
            req,
            context=self._context,
        )


class InvalidFetchUrlError(ValueError):
    """HTTP取得対象URLが不正な場合の例外"""


class SnapshotRedirectError(InvalidFetchUrlError):
    """全月保存での転送拒否"""


class SnapshotPartialResponseError(ValueError):
    """全月保存で部分応答を検出した場合の例外"""


class SnapshotIncompleteBodyError(ValueError):
    """全月保存で本文の受信完了を確認できない場合の例外"""


class SnapshotResponseError(ValueError):
    """全月保存で応答のステータスや形式が不正な場合の例外"""


class _SameOriginRedirectHandler(HTTPRedirectHandler):
    """同一オリジンへのリダイレクトだけを許可するハンドラー"""

    def redirect_request(
        self,
        req: Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> Request | None:
        """リダイレクト先を検証して次のRequestを生成

        Args:
            req: リダイレクト元のRequest
            fp: リダイレクト元のレスポンス
            code: HTTPステータスコード
            msg: HTTPステータスメッセージ
            headers: リダイレクト元のレスポンスヘッダー
            newurl: Locationヘッダーから解決された遷移先URL

        Returns:
            同一オリジンへのリダイレクトRequest

        Raises:
            HTTPError: 遷移先URLが不正または異なるオリジンの場合
        """

        try:
            redirect_url = _resolve_http_url(req.full_url, newurl)
        except _InvalidUrlError as exc:
            self._raise_redirect_error(
                fp,
                code,
                headers,
                newurl,
                exc.reason,
            )
        if not _has_same_origin(
            req.full_url,
            redirect_url,
        ):
            self._raise_redirect_error(
                fp,
                code,
                headers,
                newurl,
                'cross_origin',
            )
        return super().redirect_request(
            req,
            fp,
            code,
            msg,
            headers,
            redirect_url,
        )

    @staticmethod
    def _raise_redirect_error(
        fp: Any,
        code: int,
        headers: Any,
        newurl: str,
        reason: UrlValidationReason,
    ) -> NoReturn:
        """拒否するリダイレクトのレスポンスを閉じて例外を送出

        Args:
            fp: リダイレクト元のレスポンス
            code: HTTPステータスコード
            headers: リダイレクト元のレスポンスヘッダー
            newurl: 拒否したリダイレクト先URL
            reason: リダイレクトを拒否した固定理由コード

        Raises:
            HTTPError: リダイレクトを拒否する場合
        """

        if fp is not None:
            fp.close()
        raise HTTPError(
            newurl,
            code,
            f'{UNSAFE_REDIRECT_REASON}: validation={reason}',
            headers,
            None,
        ) from _InvalidUrlError(reason)


def prepare_fetcher(
    *,
    interval_seconds: float = REQUEST_INTERVAL_SECONDS,
    clock: Callable[[], float] = monotonic,
    sleeper: Callable[[float], None] = sleep,
    progress: Callable[[str], None] | None = None,
    snapshot_urls: set[str] | None = None,
) -> Callable[[str], str]:
    """同じ巡回内で要求間隔とrobots確認結果を共有する取得関数を生成

    Args:
        interval_seconds: 要求開始の最小間隔
        clock: 経過時間を測る単調増加時計
        sleeper: 不足時間の待機処理
        progress: 待機と要求開始の通知先
        snapshot_urls: 巡回側が月別URLを追加する許可集合。通常取得ではNone

    Returns:
        URLを受け取り、応答を復号したHTMLを返す関数

    Raises:
        ValueError: 要求間隔が0秒以下の場合
    """
    limiter = _RequestRateLimiter(
        interval_seconds=interval_seconds, clock=clock, sleeper=sleeper, progress=progress,
    )
    if snapshot_urls is None:
        return partial(fetch_press_page_html, rate_limiter=limiter)
    return partial(fetch_press_page_html, rate_limiter=limiter, snapshot_urls=snapshot_urls)


def fetch_press_page_html(
    url: str = PRESS_INDEX_URL,
    timeout: float = 20.0,
    *,
    rate_limiter: _RequestRateLimiter | None = None,
    snapshot_urls: set[str] | None = None,
) -> str:
    """報道発表ページのHTMLを取得

    Args:
        url: 取得対象のURL
        timeout: HTTPリクエストのタイムアウト秒数
        rate_limiter: 同じ取得処理内で共有する要求間隔制御とrobots解析結果
        snapshot_urls: 公式一覧の全月保存で転送を拒否し送信を許可するURL集合

    Returns:
        レスポンスの文字コードに従ってデコードしたHTML

    Raises:
        InvalidFetchUrlError: 取得対象URLが取得条件を満たさない場合
        SnapshotRedirectError: 全月保存で転送を拒否した場合
        RobotsCheckError: robotsの禁止または確認不能の場合
        HTTPError: HTTPエラー。応答は解放済み
        UnicodeError: 全月保存で指定された文字コードを使って復号できない場合
        ValueError: 全月保存で応答形式が不正または制限案内を検出した場合
    """

    try:
        validated_url = _resolve_http_url(url, '')
    except _InvalidUrlError as exc:
        raise InvalidFetchUrlError(
            'invalid fetch URL: '
            f'validation={exc.reason}'
        ) from exc

    original_request = Request(
        validated_url,
        headers={USER_AGENT_HEADER: USER_AGENT},
    )
    rate_limiter = rate_limiter or _RequestRateLimiter()

    def check(request: Request) -> None:
        """最初の取得先とリダイレクト先のそれぞれに要求を送ってよいかを送信前に確認

        Args:
            request: 実際の送信対象
        """
        if snapshot_urls is not None and (
            request is not original_request
            or request.full_url not in snapshot_urls
            or request.host != 'www.env.go.jp'
        ):
            raise InvalidFetchUrlError('snapshot request rejected')
        _check_robots(request, timeout, rate_limiter, strict=snapshot_urls is not None)

    try:
        with _open_same_origin_url(
            original_request,
            timeout,
            rate_limiter=rate_limiter,
            before_request=check,
            redirect_handler=(
                _RejectSnapshotRedirectHandler() if snapshot_urls is not None else None
            ),
        ) as response:
            charset = response.headers.get_content_charset() or CHARSET
            if snapshot_urls is not None:
                return _snapshot_html(response, charset)
            return response.read().decode(charset, errors='replace')
    except HTTPError as exc:
        exc.close()
        raise


def _snapshot_content_length(headers: Message) -> str | None:
    """全月保存の応答で本文長と転送方式を確認

    Args:
        headers: robots.txt、公式一覧または月別ページの応答ヘッダー

    Returns:
        先頭の0を除いた10進表記の本文長。指定がなければNone

    Raises:
        SnapshotResponseError: ヘッダーの解析異常、未対応の転送方式、本文長の不正や矛盾がある場合
    """
    # ヘッダーだけの解析結果に本文が残る場合も、後続の指定を読み落とすおそれがある。
    if headers.defects or headers.get_payload() or any(
        '\n' in value or '\r' in value for _, value in headers.raw_items()
    ):
        raise SnapshotResponseError()
    # HTTPResponseが分割転送として処理する単一のchunkedだけを許可する。
    encodings = headers.get_all('Transfer-Encoding', [])
    if encodings and (
        len(encodings) != 1 or encodings[0].lower() != 'chunked' or 'Content-Length' in headers
    ):
        raise SnapshotResponseError()
    # HTTPResponseが最初の指定で読み取りを終える前に、全指定を桁数に依存せず照合する。
    expected = None
    for value in headers.get_all('Content-Length', []):
        digits = value.strip(' \t')
        if not re.fullmatch(r'[0-9]+', digits):
            raise SnapshotResponseError()
        length = digits.lstrip('0') or '0'
        if expected is not None and length != expected:
            raise SnapshotResponseError()
        expected = length
    return expected


def _snapshot_html(response: Any, charset: str) -> str:
    """全月保存で部分応答や制限画面を保存対象から除外

    Args:
        response: 公式一覧または月別ページへの応答
        charset: 本文の文字コード

    Returns:
        保存前の確認を通過したHTML

    Raises:
        SnapshotPartialResponseError: 部分応答を検出した場合
        SnapshotResponseError: ステータスや応答形式が不正な場合
        SnapshotIncompleteBodyError: 読み取り時の本文不足や宣言された長さとの不一致を検出した場合
        UnicodeError: 文字コードが未対応または本文を復号できない場合
        SnapshotAccessError: アクセス制限の案内を検出した場合
    """
    status = response.getcode()
    if status == 206 or 'Content-Range' in response.headers:
        raise SnapshotPartialResponseError()
    if status != 200 or response.headers.get_content_type() != 'text/html':
        raise SnapshotResponseError()
    length = _snapshot_content_length(response.headers)
    try:
        body = response.read()
    except http.client.IncompleteRead as exc:
        raise SnapshotIncompleteBodyError() from exc
    if length is not None and str(len(body)) != length:
        raise SnapshotIncompleteBodyError()
    try:
        html = body.decode(charset)
    except LookupError as exc:
        raise UnicodeError('unknown snapshot encoding') from exc
    check_access_notice(html)
    return html


class _RejectSnapshotRedirectHandler(HTTPRedirectHandler):
    """全月保存ではLocationの解析前に転送を拒否"""

    def http_error_302(
        self, req: Request, fp: Any, code: int, msg: str, headers: Any,
    ) -> NoReturn:
        """転送元応答を閉じて固定の診断に使う例外を送出

        Args:
            req: 転送元の要求
            fp: 転送元の応答
            code: HTTPステータス
            msg: HTTPメッセージ
            headers: 応答ヘッダー

        Raises:
            SnapshotRedirectError: 転送先の形式にかかわらず転送を拒否した場合
        """
        if fp is not None:
            fp.close()
        raise SnapshotRedirectError()

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


class _RejectRobotsRedirectHandler(HTTPRedirectHandler):
    """robots.txtの取得時に転送先へ要求を送る前にリダイレクトを拒否"""

    def redirect_request(
        self,
        req: Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> NoReturn:
        """転送元の応答を閉じ、例外で転送の拒否を通知

        Args:
            req: 転送元の要求
            fp: 転送元の応答
            code: HTTPステータス
            msg: HTTPメッセージ
            headers: 応答ヘッダー
            newurl: 転送先

        Raises:
            RobotsCheckError: robots.txtの転送を指示する応答を受け取った場合
        """
        if fp is not None:
            fp.close()
        raise RobotsCheckError(ROBOTS_REDIRECT_REJECTED)


def _check_robots(
    request: Request,
    timeout: float,
    rate_limiter: _RequestRateLimiter,
    *,
    strict: bool = False,
) -> None:
    """実行内のrobotsを再利用して送信対象の許可を確認

    Args:
        request: 許可確認する要求
        timeout: robots要求のタイムアウト秒数
        rate_limiter: robotsと対象ページで共有する間隔制御・キャッシュ
        strict: 全月保存用に応答形式と本文長を検査し、取得間隔の指定を拒否するか

    Raises:
        RobotsCheckError: 禁止またはrobots確認不能の場合
    """
    parts = urlsplit(request.full_url)
    if parts.path.startswith('//'):
        raise RobotsCheckError('robots check failed: unsupported target path')
    target_url = urlunsplit(
        (parts.scheme, parts.netloc, parts.path or '/', '', '')
    )
    # urlunsplitだけでは失われる末尾の空queryも、実際の送信先と同じ形で保持する。
    if '?' in request.full_url.partition('#')[0]:
        target_url += f'?{parts.query}'
    # 通常取得で受理した応答が全月保存の追加条件を満たすとは限らない。
    cache_key = (_url_origin(request.full_url), strict)
    if cache_key not in rate_limiter._robots_cache:
        robots_url = urlunsplit(
            (parts.scheme, parts.netloc, '/robots.txt', '', '')
        )
        robots_request = Request(
            robots_url, headers={USER_AGENT_HEADER: USER_AGENT},
        )
        try:
            with _open_same_origin_url(
                robots_request,
                timeout,
                rate_limiter=rate_limiter,
                redirect_handler=_RejectRobotsRedirectHandler(),
            ) as response:
                content_type = response.headers.get('Content-Type', '')
                media_type = content_type.partition(';')[0].strip().lower()
                if (
                    response.getcode() != 200
                    or media_type != 'text/plain'
                    or (strict and 'Content-Range' in response.headers)
                ):
                    raise RobotsCheckError(ROBOTS_UNEXPECTED_RESPONSE)
                content_length = (
                    _snapshot_content_length(response.headers) if strict
                    else response.headers.get('Content-Length')
                )
                try:
                    body = response.read(MAX_ROBOTS_BODY_BYTES + 1)
                except http.client.IncompleteRead as exc:
                    raise RobotsCheckError(ROBOTS_INCOMPLETE_BODY) from exc
                if len(body) > MAX_ROBOTS_BODY_BYTES:
                    raise RobotsCheckError(ROBOTS_BODY_TOO_LARGE)
                # 終端前の切断も空本文になり得るため、全月保存では明示された0バイトだけを許す。
                if strict and not body and content_length is None:
                    raise RobotsCheckError(ROBOTS_INCOMPLETE_BODY)
                if content_length is not None:
                    try:
                        expected_length = int(content_length)
                    except ValueError as exc:
                        raise RobotsCheckError(ROBOTS_INVALID_RESPONSE) from exc
                    if expected_length != len(body):
                        raise RobotsCheckError(ROBOTS_INCOMPLETE_BODY)
                try:
                    parser = parse_robots(body, reject_intervals=strict)
                except RobotsCheckError as exc:
                    raise RobotsCheckError(ROBOTS_INVALID_RESPONSE) from exc
        except RobotsCheckError:
            raise
        except SnapshotResponseError as exc:
            raise RobotsCheckError(ROBOTS_INVALID_RESPONSE) from exc
        except HTTPError as exc:
            exc.close()
            raise RobotsCheckError(ROBOTS_HTTP_ERROR) from exc
        except Exception as exc:
            raise RobotsCheckError(ROBOTS_FETCH_FAILED) from exc
        rate_limiter._robots_cache[cache_key] = parser
    if not rate_limiter._robots_cache[cache_key].can_fetch(
        USER_AGENT,
        target_url,
    ):
        raise RobotsCheckError(ROBOTS_DISALLOWED)


def _open_same_origin_url(
    request: Request,
    timeout: float,
    *,
    rate_limiter: _RequestRateLimiter,
    before_request: Callable[[Request], None] | None = None,
    redirect_handler: HTTPRedirectHandler | None = None,
) -> Any:
    """転送を拒否するか同一オリジンだけに制限してURLを開く

    Args:
        request: 取得対象のHTTP Request
        timeout: HTTPリクエストのタイムアウト秒数
        rate_limiter: 最初の要求と転送先への要求で共有する間隔の管理用オブジェクト
        before_request: 各HTTP送信前の許可確認
        redirect_handler: robots.txtの取得や全月保存で転送を拒否するハンドラー。
            Noneの場合は同一オリジンへの転送だけを許可

    Returns:
        コンテキストマネージャーとして使えるHTTPレスポンス
    """

    opener = build_opener(
        redirect_handler if redirect_handler is not None else _SameOriginRedirectHandler(),
        _RateLimitedHTTPHandler(rate_limiter, before_request),
        _RateLimitedHTTPSHandler(rate_limiter, before_request),
    )
    return opener.open(request, timeout=timeout)
