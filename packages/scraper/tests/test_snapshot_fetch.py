"""公式一覧の全月保存に使う送信先と保存前の応答検査を確認"""

from http.client import IncompleteRead
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from press_watch_scraper import _env_press_http as env
from press_watch_scraper._env_press_html import parse_press_releases
from cli_test_support import _FakeClock, _run_cli_raw
from http_test_support import Response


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
        """全月の許可URL集合を共有し、重複月と再開時の再取得を避けること"""
        page = self.index.read_bytes()
        relative = page.replace(b'/press/202605.html', b'202605.html')
        robots = Response(b'')
        robots.headers['Content-Length'] = '0'
        with patch.object(env, 'fetch_press_page_html', wraps=env.fetch_press_page_html) as fetch:
            self._crawl([robots, Response(relative + page, 'text/html'),
                         Response(page, 'text/html'), Response(page, 'text/html')],
                        [self.robots, env.PRESS_INDEX_URL, self.may, self.april], success=True)
        self.assertEqual(fetch.call_count, 3)
        allowed = fetch.call_args_list[0].kwargs['snapshot_urls']
        self.assertEqual(allowed, {env.PRESS_INDEX_URL, self.may, self.april})
        for call in fetch.call_args_list:
            self.assertIs(call.kwargs['snapshot_urls'], allowed)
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
        rejected_responses = (
            (partial_page, 'partial snapshot response'),
            (ranged, 'partial snapshot response'),
            (short, 'incomplete snapshot body'),
            (interrupted, 'incomplete snapshot body'),
            (conflicting, 'unexpected snapshot response'),
            (Response(page, 'application/pdf'), 'unexpected snapshot response'),
            (Response(notice.encode(), 'text/html'), 'snapshot access restricted'),
            (redirect, 'snapshot redirect rejected'),
            (
                Response(page, 'text/html; charset=dummy-private'),
                'text decoding or encoding failed',
            ),
        )
        for response, reason in rejected_responses:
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
                parse_press_releases(invalid, self.may, strict=True)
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
