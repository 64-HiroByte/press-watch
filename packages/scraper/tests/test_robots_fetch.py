"""robots確認と対象ページ未送信を合成応答で検証"""

from email.message import Message
from functools import partial
from http.client import IncompleteRead
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request
from unittest.mock import Mock, patch

from press_watch_scraper import __main__ as cli, env_press as env
from cli_test_support import _FakeClock, _archive_html_by_url, _run_cli_raw


class Response(BytesIO):
    """合成HTTP応答"""

    def __init__(self, body: bytes, content_type: str = 'text/plain') -> None:
        """本文とメディア型を保持

        Args:
            body: 応答本文
            content_type: 応答のメディア型
        """
        super().__init__(body)
        self.headers = Message()
        self.headers['Content-Type'] = content_type
        self.code, self.msg = 200, 'OK'

    def getcode(self) -> int:
        """応答ステータスを返却

        Returns:
            この合成応答のHTTPステータス
        """
        return self.code

    def info(self) -> Message:
        """実openerが参照する応答ヘッダーを返却

        Returns:
            この合成応答のヘッダー
        """
        return self.headers


class RobotsFetchTest(unittest.TestCase):
    """robots失敗時の未送信と共有を確認"""

    def setUp(self) -> None:
        """既定のlimiterだけ仮想時計へ差し替え、実際の送信前制御を待機なしで確認"""
        clock = _FakeClock()
        self.enterContext(
            patch.object(
                env, '_RequestRateLimiter',
                partial(env._RequestRateLimiter, clock=clock, sleeper=clock.sleep),
            ),
        )

    def _assert_page_not_sent(
        self,
        response: Response | Exception,
        url: str = 'https://example.com/press/',
    ) -> None:
        """robotsの禁止・確認失敗時に対象ページがtransportへ届かないことを確認

        Args:
            response: robots取得に返す合成応答または送出する例外
            url: 取得を試みる対象URL
        """
        parts = urlsplit(url)
        robots_url = f'{parts.scheme}://{parts.netloc}/robots.txt'
        with patch.object(
            env._RateLimitedHTTPSHandler, 'do_open',
            side_effect=(response, Response(b'page')),
        ) as sent:
            with self.assertRaises(env.RobotsCheckError):
                env.fetch_press_page_html(url)
            self.assertLessEqual(sent.call_count, 1)
            for call in sent.call_args_list:
                self.assertEqual(call.args[1].full_url, robots_url)

    def test_request_target_variants_do_not_bypass_disallow(self) -> None:
        """空パス・fragment・空query・先頭二重slashでも禁止対象を送信しないこと"""
        for rule, url in (
            ('/', 'https://example.com?foo=1'),
            ('/', 'https://example.com#part'),
            ('/?', 'https://example.com?'),
            ('/?', 'https://example.com/?#part'),
            ('//blocked', 'https://example.com//blocked'),
        ):
            with self.subTest(url=url):
                self._assert_page_not_sent(
                    Response(f'User-agent: *\nDisallow: {rule}'.encode()), url,
                )

    def test_disallow_prevents_page_request(self) -> None:
        """空行や空Disallowがあっても禁止ページを送信しないこと"""
        for rules in (
            'User-agent: *\nDisallow: /press/',
            'User-agent: *\nDisallow:\nDisallow: /press/',
            'User-agent: *\n\nDisallow: /press/',
        ):
            with self.subTest(rules=rules):
                self._assert_page_not_sent(Response(rules.encode()))

    def test_failures_prevent_page_request(self) -> None:
        """不正・未対応・不正応答・通信失敗ではページを開かないこと"""
        bodies = (
            b'User-agent: *\nAllow: /',
            b'User-agent: *\nDisallow: /*',
            b'User-agent: *\nDisallow: /x$',
            b'User-agent: *\nDisallow: /x\nUser-agent: *',
            b'<html>error</html>', b'\xff',
        )
        responses = [Response(body) for body in bodies]
        responses.extend((
            Response(b'', 'text/html'),
            Response(b'x' * (512 * 1024 + 1)),
        ))
        for response in responses:
            with self.subTest(response=response):
                self._assert_page_not_sent(response)
        for error in (
            URLError('offline'),
            HTTPError('https://example.com/robots.txt', 404, 'missing', {}, None),
        ):
            with self.subTest(error=type(error)):
                self._assert_page_not_sent(error)

    def test_cache_is_per_execution_and_url_is_checked_each_time(self) -> None:
        """同じlimiterでrobotsを再利用しても別URLの禁止を確認すること"""
        limiter = env._RequestRateLimiter()
        with patch.object(
            env._RateLimitedHTTPSHandler, 'do_open',
            side_effect=(
                Response(b'User-agent: *\nDisallow: /private'),
                Response(b'page'),
            ),
        ) as opened:
            self.assertEqual(
                env.fetch_press_page_html(
                    'https://example.com/press/', rate_limiter=limiter,
                ),
                'page',
            )
            with self.assertRaises(RuntimeError):
                env.fetch_press_page_html(
                    'https://example.com/private', rate_limiter=limiter,
                )
            self.assertEqual(opened.call_count, 2)
        with patch.object(
            env._RateLimitedHTTPSHandler, 'do_open',
            side_effect=(Response(b''), Response(b'new')),
        ) as opened:
            self.assertEqual(
                env.fetch_press_page_html('https://example.com/private'), 'new',
            )
            self.assertEqual(opened.call_count, 2)

    def test_transport_checks_redirect_and_shares_request_interval(self) -> None:
        """実openerでrobots・ページ・redirectに同じ間隔を適用し禁止先を送信しないこと"""
        for target, allowed in (
            ('/press/next', True),
            ('/private', False),
            ('https://example.com?foo=1', False),
            ('https://example.com//blocked', False),
        ):
            with self.subTest(target=target):
                clock = _FakeClock()
                starts = []

                def respond(
                    _handler: object,
                    connection: object,
                    request: Request,
                    **kwargs: object,
                ) -> Response:
                    """送信要求を記録して合成HTTP応答を返却

                    Args:
                        _handler: transport handler
                        connection: 接続クラス
                        request: 実openerが送信する要求
                        kwargs: transportの追加引数

                    Returns:
                        robotsまたはページの合成応答
                    """
                    starts.append((
                        request.full_url, clock(), request.get_header('User-agent'),
                    ))
                    body = (
                        b'User-agent: *\nDisallow: /private\nDisallow: /?'
                        if request.full_url.endswith('/robots.txt')
                        else b'page'
                    )
                    response = Response(body)
                    if request.full_url.endswith('/press/'):
                        response.code, response.msg = 302, 'Found'
                        response.headers['Location'] = target
                    return response

                limiter = env._RequestRateLimiter(
                    clock=clock, sleeper=clock.sleep,
                )
                with patch.object(env._RateLimitedHTTPSHandler, 'do_open', respond):
                    if allowed:
                        self.assertEqual(
                            env.fetch_press_page_html(
                                'https://example.com/press/', rate_limiter=limiter,
                            ),
                            'page',
                        )
                    else:
                        with self.assertRaises(RuntimeError):
                            env.fetch_press_page_html(
                                'https://example.com/press/', rate_limiter=limiter,
                            )
                self.assertEqual(
                    [item[1] for item in starts],
                    [0, 3, 6] if allowed else [0, 3],
                )
                self.assertTrue(all(item[2] == env.USER_AGENT for item in starts))

    def test_robots_redirect_does_not_follow_location(self) -> None:
        """robotsの転送応答を閉じて転送先を送信しないこと"""
        response = Response(b'')
        response.code, response.msg = 302, 'Found'
        response.headers['Location'] = '/press/'
        with patch.object(
            env._RateLimitedHTTPSHandler, 'do_open', return_value=response,
        ) as opened:
            with self.assertRaises(RuntimeError):
                env.fetch_press_page_html('https://example.com/press/')
            self.assertEqual(opened.call_count, 1)
            self.assertTrue(response.closed)

    def test_incomplete_or_missing_content_type_is_rejected(self) -> None:
        """本文不足やメディア型不明を空の許可ルールとして扱わないこと"""
        short = Response(b'User-agent: *')
        short.headers['Content-Length'] = '100'
        missing_type = Response(b'')
        del missing_type.headers['Content-Type']
        for response in (short, missing_type):
            with self.subTest(response=response):
                self._assert_page_not_sent(response)

    def test_invalid_content_type_prevents_page_request(self) -> None:
        """不正なメディア型の既定値を許可として扱わずページを送信しないこと"""
        for content_type in ('garbage', 'text'):
            with self.subTest(content_type=content_type):
                self._assert_page_not_sent(Response(b'', content_type))

    def test_cli_crawl_resume_and_file_do_not_bypass_robots(self) -> None:
        """巡回でrobotsを共有し、保存済み再開・from-fileでは通信しないこと"""
        pages = _archive_html_by_url()
        index = next(iter(pages))
        requests = []

        def respond(
            connection: object,
            request: Request,
            **kwargs: object,
        ) -> Response:
            """取得URLを記録してrobotsまたは合成HTMLを返却

            Args:
                connection: 接続クラス
                request: 取得要求
                kwargs: 取得の追加設定

            Returns:
                合成のrobotsまたはページ応答
            """
            requests.append(request.full_url)
            body = (
                b'User-agent: *\nDisallow: /private'
                if request.full_url.endswith('/robots.txt')
                else pages[request.full_url].encode()
            )
            return Response(body)

        with tempfile.TemporaryDirectory(prefix='presswatch-robots.') as temp_dir:
            state = str(Path(temp_dir) / 'state')
            args = ('--url', index, '--all-archive-months', '--crawl-state-dir', state)
            with patch.object(
                env._RateLimitedHTTPSHandler, 'do_open', side_effect=respond,
            ):
                self.assertEqual(_run_cli_raw(*args)[0], 0)
            self.assertEqual(sum(url.endswith('/robots.txt') for url in requests), 1)
            self.assertEqual(set(requests[1:]), set(pages))
            with patch.object(
                env._RateLimitedHTTPSHandler, 'do_open',
                side_effect=AssertionError('unexpected network'),
            ) as opened:
                self.assertEqual(_run_cli_raw(*args, '--resume')[0], 0)
                self.assertEqual(
                    _run_cli_raw(
                        '--from-file', str(Path(state) / 'pages/index.html'),
                    )[0],
                    0,
                )
                opened.assert_not_called()

    def test_resume_refetch_checks_current_robots(self) -> None:
        """未取得ページの再開時は新しいrobotsの禁止で停止すること"""
        pages = _archive_html_by_url()
        index = next(iter(pages))
        with tempfile.TemporaryDirectory(prefix='presswatch-robots.') as temp_dir:
            args = (
                '--url', index, '--all-archive-months',
                '--crawl-state-dir', str(Path(temp_dir) / 'state'),
            )
            with patch.object(
                env._RateLimitedHTTPSHandler, 'do_open',
                side_effect=(
                    Response(b''), Response(pages[index].encode()),
                    URLError('offline'),
                ),
            ):
                self.assertEqual(_run_cli_raw(*args)[0], 1)
            with patch.object(
                env._RateLimitedHTTPSHandler, 'do_open',
                return_value=Response(b'User-agent: *\nDisallow: /'),
            ) as opened:
                code, stdout, stderr = _run_cli_raw(*args, '--resume')
                self.assertEqual(code, 1)
                self.assertEqual(stdout, '')
                self.assertIn('robots check failed', stderr)
                self.assertEqual(opened.call_count, 1)
                self.assertTrue(
                    opened.call_args.args[1].full_url.endswith('/robots.txt'),
                )

    def test_empty_and_comment_only_rules_allow_page(self) -> None:
        """空本文・コメント・空Disallowを制限なしとして取得すること"""
        for rules in (
            b'', b'# comment', b'User-agent: *\nDisallow:',
            b'\xef\xbb\xbfUser-agent: *\nDisallow: /private',
            b'#' + b'x' * (512 * 1024 - 1),
        ):
            with self.subTest(size=len(rules)), patch.object(
                env._RateLimitedHTTPSHandler, 'do_open',
                side_effect=(Response(rules), Response(b'page')),
            ) as opened:
                self.assertEqual(
                    env.fetch_press_page_html('https://example.com/press/'), 'page',
                )
                self.assertEqual(opened.call_count, 2)
                self.assertEqual(
                    opened.call_args_list[0].args[1].get_header('User-agent'),
                    env.USER_AGENT,
                )

    def test_allowed_root_and_plain_text_parameters_are_preserved(self) -> None:
        """query禁止だけならqueryなしのrootは取得でき、text/plainのパラメーターも受理すること"""
        with patch.object(
            env._RateLimitedHTTPSHandler, 'do_open',
            side_effect=(
                Response(b'User-agent: *\nDisallow: /?', 'Text/Plain; charset=UTF-8'),
                Response(b'page'),
            ),
        ) as opened:
            self.assertEqual(
                env.fetch_press_page_html('https://example.com#part'), 'page',
            )
            self.assertEqual(opened.call_count, 2)

    def test_normal_cli_failure_has_no_success_json(self) -> None:
        """robots.txtの確認に失敗した理由を区別し、対象ページ取得前に終了すること"""
        invalid_length = Response(b'')
        invalid_length.headers['Content-Length'] = 'dummy-private'
        short_body = Response(b'')
        short_body.headers['Content-Length'] = '10'
        interrupted_body = Response(b'')
        interrupted_body.read = Mock(side_effect=IncompleteRead(b'dummy-private', 10))
        redirect = Response(b'')
        redirect.code, redirect.msg = 302, 'dummy-private'
        redirect.headers['Location'] = '/dummy-private'
        for response, reason in (
            (Response(b'User-agent: *\nDisallow: /'), 'disallowed'),
            (URLError('dummy-private'), 'fetch failed'),
            (HTTPError('https://example.com/robots.txt', 503, 'dummy-private', {}, None),
             'HTTP error status=503'),
            (invalid_length, 'invalid response'),
            (short_body, 'invalid response'),
            (interrupted_body, 'invalid response'),
            (Response(b'dummy-private'), 'invalid response'),
            (redirect, 'redirect rejected'),
        ):
            with self.subTest(reason=reason), patch.object(
                env._RateLimitedHTTPSHandler, 'do_open', side_effect=(response,),
            ) as opened:
                code, stdout, stderr = _run_cli_raw('--url', 'https://example.com/press/')
                self.assertEqual((code, stdout), (1, ''))
                self.assertIn(f'RobotsCheckError reason=robots check failed: {reason}', stderr)
                self.assertNotIn('dummy-private', stderr)
                self.assertEqual(opened.call_count, 1)

    def test_robots_progress_output_failure_is_not_reported_as_fetch_failure(self) -> None:
        """robots.txtの取得要求を送る前に進捗を出力できなかった場合、元の例外の詳細を表示しないこと"""
        with (
            patch.object(cli, 'write_text', side_effect=BrokenPipeError('dummy-private')),
            patch.object(env._RateLimitedHTTPSHandler, 'do_open') as opened,
        ):
            code, stdout, stderr = _run_cli_raw('--url', 'https://example.com/press/', '--verbose')
        self.assertEqual((code, stdout), (1, ''))
        self.assertIn('progress output failed', stderr)
        self.assertNotIn('dummy-private', stderr)
        opened.assert_not_called()


class SnapshotTest(unittest.TestCase):
    """公式一覧のstate付き全月巡回を実openerと模擬送信で確認"""

    robots = f'{env.BASE_URL}/robots.txt'
    may = f'{env.BASE_URL}/press/202605.html'
    april = f'{env.BASE_URL}/press/202604.html'
    index = Path(__file__).parent / 'fixtures' / 'env_press_index_sample.html'

    def setUp(self) -> None:
        """ケースごとに未使用のstateパスを用意"""
        self.state = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'state'

    def _crawl(
        self, responses: list[Response], expected: list[str], *,
        success: bool = False, resume: bool = False, limited: bool = False,
    ) -> str:
        """CLIの終了・出力と全送信先を順に検証

        Args:
            responses: 送信順の合成応答
            expected: 許可する送信先の順序
            success: 正常終了を期待する場合はTrue
            resume: 直前のstateで再開するか
            limited: 件数指定巡回を使うか

        Returns:
            終了コードと送信先を確認したCLIの標準エラー出力
        """
        args = ['--archive-month-limit', '1'] if limited else ['--all-archive-months']
        if resume:
            args.append('--resume')
        with (
            patch.object(env._RateLimitedHTTPHandler, 'do_open') as http,
            patch.object(env._RateLimitedHTTPSHandler, 'do_open', side_effect=responses) as sent,
        ):
            code, stdout, stderr = _run_cli_raw(*args, '--crawl-state-dir', str(self.state))
        http.assert_not_called()
        requests = [call.args[1] for call in sent.call_args_list]
        self.assertEqual([req.full_url for req in requests], expected)
        self.assertTrue(all(req.host == 'www.env.go.jp' for req in requests))
        self.assertEqual(code, 0 if success else 1, stderr)
        self.assertEqual(bool(stdout), success)
        if success:
            self.assertEqual(json.loads(stdout)['fetched_page_urls'],
                             [self.may] if limited else [self.may, self.april])
        return stderr

    def test_reject_before_first_month(self) -> None:
        """後続月の誤リンクや重複URLの年月違いでも最初の月から送信しないこと"""
        for href in ('article.html', 'x.pdf', 'x.png', '202605.html',
                     '202604.html?q=1', '202604.html#part', 'https://example.org/'):
            with self.subTest(href=href), tempfile.TemporaryDirectory() as tmp:
                self.state = Path(tmp) / 'state'
                html = self.index.read_bytes().replace(b'/press/202604.html', href.encode())
                self._crawl([Response(b'User-agent: *'), Response(html, 'text/html')],
                            [self.robots, env.PRESS_INDEX_URL])
                self._crawl([], [], resume=True)

    def test_reject_page_redirect(self) -> None:
        """一覧から同一オリジンの個別記事にも転送しないこと"""
        redirect = Response(b'')
        redirect.code = 302
        redirect.headers['Location'] = '/press/article.html'
        self._crawl([Response(b'User-agent: *'), redirect], [self.robots, env.PRESS_INDEX_URL])

    def test_reject_redirect_to_another_planned_month(self) -> None:
        """巡回対象の別月への転送も新規取得・再開ともに送信前に拒否すること"""
        for resume in (False, True):
            responses = [Response(b'User-agent: *')]
            expected = [self.robots]
            if not resume:
                responses.append(Response(self.index.read_bytes(), 'text/html'))
                expected.append(env.PRESS_INDEX_URL)
            redirect = Response(b'')
            redirect.code = 302
            redirect.headers['Location'] = self.april
            self._crawl([*responses, redirect], [*expected, self.may], resume=resume)
            self.assertFalse((self.state / 'pages/archive-0001.html').exists())

    def test_valid_relative_and_duplicate(self) -> None:
        """同じ月の重複リンクを一度だけ取得し、完了後は通信なしで再生成できること"""
        page = self.index.read_bytes()
        relative = page.replace(b'/press/202605.html', b'202605.html')
        robots = Response(b'')
        robots.headers['Content-Length'] = '0'
        self._crawl([robots, Response(relative + page, 'text/html'),
                     Response(page, 'text/html'), Response(page, 'text/html')],
                    [self.robots, env.PRESS_INDEX_URL, self.may, self.april], success=True)
        self._crawl([], [], success=True, resume=True)

    def test_access_notice_in_listing(self) -> None:
        """月別表が残っても、タグや改行を含む制限案内で月別取得前に止まること"""
        page = self.index.read_text(encoding='utf-8')
        for notice in (
            '<a href="/notice">現在アクセスが集中しています</a>',
            '<p>現在アクセスが<strong>集中</strong>しています</p>',
            '<p>現在アクセスが\n    集中しています</p>',
        ):
            with self.subTest(notice=notice), tempfile.TemporaryDirectory() as tmp:
                self.state = Path(tmp) / 'state'
                html = page.replace('</section>', notice + '</section>')
                stderr = self._crawl([Response(b'User-agent: *'), Response(html.encode(), 'text/html')],
                                     [self.robots, env.PRESS_INDEX_URL])
                self.assertIn('reason=snapshot access restricted', stderr)
                self.assertFalse((self.state / 'pages/index.html').exists())

    def test_access_notice_in_article_title(self) -> None:
        """記事タイトルの「アクセス制限」を制限案内と誤認せず巡回できること"""
        page = self.index.read_text(encoding='utf-8').replace('テスト会議', 'アクセス制限').encode()
        self._crawl([Response(b'User-agent: *'), Response(page, 'text/html'),
                     Response(page, 'text/html'), Response(page, 'text/html')],
                    [self.robots, env.PRESS_INDEX_URL, self.may, self.april], success=True)

    def test_reject_response_before_save(self) -> None:
        """不正応答を保存せず、CLIとmanifestに外部入力を含まない固定理由を残すこと"""
        page = self.index.read_bytes()
        partial_page = Response(page, 'text/html')
        partial_page.code = 206
        ranged = Response(page, 'text/html')
        ranged.headers['Content-Range'] = 'bytes 0-12/31'
        short = Response(page, 'text/html')
        short.headers['Content-Length'] = str(len(page) + 5)
        interrupted = Response(b'', 'text/html')
        interrupted.read = Mock(side_effect=IncompleteRead(b'dummy-private', 5))
        conflicting = Response(page, 'text/html')
        conflicting.headers['Content-Length'] = str(len(page))
        conflicting.headers['Content-Length'] = str(len(page) + 5)
        redirect = Response(b'')
        redirect.code = 308
        redirect.headers['Location'] = 'https://[dummy-private'
        notice = '<main>現在アクセスが集中しています。dummy-private</main>'
        for response, reason in (
            (partial_page, 'partial snapshot response'),
            (ranged, 'partial snapshot response'),
            (short, 'incomplete snapshot body'),
            (interrupted, 'incomplete snapshot body'),
            (conflicting, 'unexpected snapshot response'),
            (Response(page, 'application/pdf'), 'unexpected snapshot response'),
            (Response(notice.encode(), 'text/html'), 'snapshot access restricted'),
            (redirect, 'snapshot redirect rejected'),
            (Response(page, 'text/html; charset=dummy-private'), 'text decoding or encoding failed'),
        ):
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as tmp:
                self.state = Path(tmp) / 'state'
                stderr = self._crawl(
                    [Response(b'User-agent: *'), Response(page, 'text/html'), response],
                    [self.robots, env.PRESS_INDEX_URL, self.may],
                )
                self.assertFalse((self.state / 'pages/archive-0001.html').exists())
                data = json.loads((self.state / 'manifest.json').read_bytes())
                self.assertEqual(data['pages'][1]['status'], 'fetch_failed')
                failure = data['pages'][1]['failure']
                self.assertEqual(failure['stage'], 'fetch')
                self.assertNotIn('dummy-private', stderr + str(data))
                self.assertEqual(failure['reason'], reason)
                self.assertIn(f'reason={reason}\n', stderr)

    def test_decoded_chunked_response(self) -> None:
        """分割転送を処理済みの応答と、本文長の各指定が一致する応答を受理すること"""
        page = self.index.read_bytes()
        robots = Response(b'User-agent: *')
        index = Response(page, 'text/html')
        for response in (robots, index):
            response.headers['Transfer-Encoding'] = 'chunked'
        month = Response(page, 'text/html')
        month.headers['Content-Length'] = f' {len(page)}\t'
        month.headers['Content-Length'] = f'0{len(page)}'
        self._crawl([robots, index, month, Response(page, 'text/html')],
                    [self.robots, env.PRESS_INDEX_URL, self.may, self.april], success=True)

    def test_unconfirmed_empty(self) -> None:
        """理由不明の0件は再解析用に保存し再開しても後続月を要求しないこと"""
        blank = b'<section class="p-press-release-list"></section>'
        self._crawl([Response(b'User-agent: *'), Response(self.index.read_bytes(), 'text/html'),
                     Response(blank, 'text/html')], [self.robots, env.PRESS_INDEX_URL, self.may])
        self.assertEqual((self.state / 'pages/archive-0001.html').read_bytes(), blank)
        data = json.loads((self.state / 'manifest.json').read_bytes())
        self.assertEqual(data['pages'][1]['status'], 'parse_failed')
        self._crawl([], [], resume=True)

    def test_empty_notice(self) -> None:
        """記事なしの明示と一覧構造を確認できれば翌要求へ進むこと"""
        empty = '<section class="p-press-release-list">報道発表はありません。</section>'
        page = self.index.read_bytes()
        self._crawl([Response(b'User-agent: *'), Response(page, 'text/html'),
                     Response(empty.encode(), 'text/html'), Response(page, 'text/html')],
                    [self.robots, env.PRESS_INDEX_URL, self.may, self.april], success=True)

    def test_empty_with_month_table(self) -> None:
        """対象年月の掲載なし表示と月別表が併存する場合に空月と判断すること"""
        empty = (
            '<h1>2026年5月</h1><div class="p-press-release-list">'
            '<div class="c-component__block"><div class="wysiwyg">'
            '現在、掲載情報はありません。</div></div>'
            '<h2>月別一覧</h2><div class="c-table-month">'
            '<a href="202604.html">4月</a></div></div>'
        )
        page = self.index.read_bytes()
        for invalid in (
            empty.replace('5月', '4月'),
            empty.replace('現在、', '<a href="article.html"></a>現在、'),
            empty.replace('<h2>', '<details>発表</details><h2>'),
        ):
            with self.subTest(html=invalid), self.assertRaises(ValueError):
                env.parse_press_releases(invalid, self.may, strict=True)
        self._crawl([Response(b'User-agent: *'), Response(page, 'text/html'),
                     Response(empty.encode(), 'text/html'), Response(page, 'text/html')],
                    [self.robots, env.PRESS_INDEX_URL, self.may, self.april], success=True)

    def test_interval_directives(self) -> None:
        """新規・再開の間隔指定と禁止はrobots取得後に停止すること"""
        for rule in ('Crawl-delay: 10', 'Request-rate: 1/10', 'Disallow: /press'):
            with self.subTest(rule=rule), tempfile.TemporaryDirectory() as tmp:
                self.state = Path(tmp) / 'state'
                for resume in (False, True):
                    self._crawl([Response(f'User-agent: *\n{rule}'.encode())],
                                [self.robots], resume=resume)

    def test_unconfirmed_empty_robots(self) -> None:
        """切断と区別できない空のrobotsでは一覧を要求しないこと"""
        self._crawl([Response(b'')], [self.robots])

    def test_invalid_robots_headers(self) -> None:
        """部分応答や曖昧なヘッダーがあれば新規・再開とも一覧へ送信しないこと"""
        for name, value in (
            ('Content-Range', 'bytes 0-12/31'),
            ('Content-Length', '31'),
            ('Content-Length', 'invalid'),
            ('X-Note', 'value\r\n Content-Length: 31'),
            ('Transfer-Encoding', 'chunked'),
        ):
            with self.subTest(header=(name, value)), tempfile.TemporaryDirectory() as tmp:
                self.state = Path(tmp) / 'state'
                for resume in (False, True):
                    response = Response(b'User-agent: *')
                    response.headers['Content-Length'] = '13'
                    response.headers[name] = value
                    self._crawl([response], [self.robots], resume=resume)

    def test_snapshot_rechecks_robots_after_regular_fetch(self) -> None:
        """同じ間隔制御でも通常取得時のrobots判定を全月保存には流用しないこと"""
        clock = _FakeClock()
        limiter = env._RequestRateLimiter(clock=clock, sleeper=clock.sleep)
        partial_robots = Response(b'User-agent: *')
        partial_robots.headers['Content-Range'] = 'bytes 0-12/31'
        with patch.object(
            env._RateLimitedHTTPSHandler, 'do_open',
            side_effect=[Response(b'User-agent: *'), Response(b'page'), partial_robots],
        ) as sent:
            env.fetch_press_page_html(rate_limiter=limiter)
            with self.assertRaises(env.RobotsCheckError):
                env.fetch_press_page_html(
                    rate_limiter=limiter, snapshot_urls={env.PRESS_INDEX_URL},
                )
        self.assertEqual(
            [call.args[1].full_url for call in sent.call_args_list],
            [self.robots, env.PRESS_INDEX_URL, self.robots],
        )
        self.assertEqual(clock(), 2 * env.REQUEST_INTERVAL_SECONDS)

    def test_invalid_encoding(self) -> None:
        """タイトル中の不正バイトを置換して保存せず、再開時は同じ月を取り直すこと"""
        page = self.index.read_bytes()
        damaged = page.replace('公募'.encode(), b'\xff')
        self._crawl([Response(b'User-agent: *'), Response(page, 'text/html'),
                     Response(damaged, 'text/html; charset=utf-8')],
                    [self.robots, env.PRESS_INDEX_URL, self.may])
        self.assertFalse((self.state / 'pages/archive-0001.html').exists())
        self._crawl([Response(b'User-agent: *'), Response(page, 'text/html'), Response(page, 'text/html')],
                    [self.robots, self.may, self.april], resume=True, success=True)

    def test_limited_crawl(self) -> None:
        """同じ公式一覧の件数指定では従来どおり同一オリジン転送を許可すること"""
        page = self.index.read_bytes()
        redirect = Response(b'')
        redirect.code = 302
        redirect.headers['Location'] = '/press/next'
        self._crawl([Response(b'User-agent: *\nCrawl-delay: 1'),
                     Response(page, 'text/html'), redirect, Response(page, 'text/html')],
                    [self.robots, env.PRESS_INDEX_URL, self.may, f'{env.BASE_URL}/press/next'],
                    success=True, limited=True)

    def test_visible_month_conflict(self) -> None:
        """URLとaria-labelが一致しても表示月が異なる場合は取得しないこと"""
        page = self.index.read_bytes().replace('5月\n'.encode(), '6月\n'.encode())
        self._crawl([Response(b'User-agent: *'), Response(page, 'text/html')],
                    [self.robots, env.PRESS_INDEX_URL])

    def test_visible_year_conflict(self) -> None:
        """月別表の行とリンクの年が異なる場合は月別ページを要求しないこと"""
        page = (
            '<table class="c-table-month__table"><tr><td>2025年</td><td>'
            '<a class="c-table-month__col__link" aria-label="2026年5月" '
            'href="/press/202605.html">5月</a></td></tr></table>'
        )
        self._crawl([Response(b'User-agent: *'), Response(page.encode(), 'text/html')],
                    [self.robots, env.PRESS_INDEX_URL])
        self._crawl([], [], resume=True)
