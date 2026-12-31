"""scraper CLIの結果・進捗出力と、失敗時の出力ファイル保全を検証"""

from collections.abc import Callable
from contextlib import redirect_stderr
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError
from urllib.request import Request

from press_watch_scraper import __main__ as cli, _env_press_http
from press_watch_scraper import _cli_diagnostics as diagnostics
from press_watch_scraper._env_press_http import _SameOriginRedirectHandler

from cli_test_support import (
    EXAMPLE_INDEX_URL,
    EXISTING_OUTPUT_JSON,
    FETCH_ERROR_REASON,
    FETCH_PRESS_PAGE_HTML_ATTR,
    _archive_html_by_url,
    _archive_month_limit_args,
    _archive_page_html,
    _cli_argv,
    _from_file_args,
    _no_stdout_json_args,
    _output_args,
    _press_index_html,
    _run_cli_raw,
    _url_args,
    _verbose_args,
)


def _rate_limited_html_fetcher(
    html_by_url: dict[str, str],
) -> Callable[..., str]:
    """要求間隔の待機を再現し、用意したHTMLを返す取得関数を生成

    HTTP要求は行わず、CLIから渡されたrate limiterの待機だけを実行

    Args:
        html_by_url: 取得URLごとに返すHTMLの辞書

    Returns:
        URLとrate_limiterを受け取り、待機後に対応するHTMLを返す関数
    """

    def fetcher(url: str, *, rate_limiter: object) -> str:
        """共有の待機処理を通してfixtureのHTMLを返す

        Args:
            url: fixtureを選ぶページURL
            rate_limiter: 待機条件を再現するCLIの間隔制御

        Returns:
            指定ページのfixture HTML
        """
        rate_limiter.wait()
        return html_by_url[url]

    return fetcher


class ScraperOutputCliTest(unittest.TestCase):
    """スクレイパーCLIの出力とエラー処理のテスト"""

    def test_main_writes_same_json_to_output_file(self) -> None:
        """指定されたパスへstdoutと同じJSONを保存すること"""

        with tempfile.TemporaryDirectory() as temp_dir:
            html_path = Path(temp_dir) / 'index.html'
            output_path = Path(temp_dir) / 'snapshot.json'
            html_path.write_text(_press_index_html(), encoding='utf-8')

            exit_code, stdout, stderr = _run_cli_raw(
                *_from_file_args(html_path),
                *_output_args(output_path),
            )

            saved_json = output_path.read_text(
                encoding=cli.JSON_OUTPUT_ENCODING,
            )

        self.assertEqual(exit_code, 0)
        self.assertEqual(stderr, '')
        self.assertEqual(saved_json, stdout)
        self.assertEqual(json.loads(saved_json), json.loads(stdout))

    def test_main_outputs_progress_to_stderr_when_verbose(self) -> None:
        """verbose指定時に月別巡回の進捗をstderrへ出すこと"""

        html_by_url = _archive_html_by_url()

        with patch.object(
            _env_press_http,
            FETCH_PRESS_PAGE_HTML_ATTR,
            side_effect=_rate_limited_html_fetcher(html_by_url),
        ):
            exit_code, stdout, stderr = _run_cli_raw(
                *_url_args(),
                *_archive_month_limit_args(limit=2),
                *_verbose_args(),
            )

        self.assertEqual(exit_code, 0)
        self.assertEqual(json.loads(stdout)['count'], 2)
        self.assertIn(
            'request 1 started at +0.000s',
            stderr,
        )
        self.assertIn(
            f'waiting {cli.REQUEST_INTERVAL_SECONDS:g}s before request 2',
            stderr,
        )
        self.assertIn(
            'archive page 1/2: 2026-05',
            stderr,
        )
        self.assertIn(
            'archive page 2/2: 2026-04',
            stderr,
        )
        self.assertIn(
            f'request 3 started at '
            f'+{cli.REQUEST_INTERVAL_SECONDS * 2:.3f}s',
            stderr,
        )

    def test_main_can_show_progress_without_stdout_json(self) -> None:
        """stdout JSONを出さずにstderrの進捗だけ確認できること"""

        html_by_url = _archive_html_by_url(include_april=False)

        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / 'snapshot.json'

            with patch.object(
                _env_press_http,
                FETCH_PRESS_PAGE_HTML_ATTR,
                side_effect=_rate_limited_html_fetcher(html_by_url),
            ):
                exit_code, stdout, stderr = _run_cli_raw(
                    *_url_args(),
                    *_archive_month_limit_args(limit=1),
                    *_verbose_args(),
                    *_no_stdout_json_args(),
                    *_output_args(output_path),
                )

            saved_payload = json.loads(
                output_path.read_text(encoding=cli.JSON_OUTPUT_ENCODING)
            )

        self.assertEqual(exit_code, 0)
        self.assertEqual(stdout, '')
        self.assertEqual(saved_payload['count'], 1)
        self.assertIn(
            'request 1 started at +0.000s',
            stderr,
        )
        self.assertIn(
            f'waiting {cli.REQUEST_INTERVAL_SECONDS:g}s before request 2',
            stderr,
        )
        self.assertIn(
            'archive page 1/1: 2026-05',
            stderr,
        )

    # 実行時エラーでは、stderr、終了コード、途中JSONを出さないことを確認する。
    def test_main_outputs_runtime_error_to_stderr_on_fetch_error(
        self,
    ) -> None:
        """HTMLの取得に失敗した場合、例外本文を伏せて通信エラーを報告し、終了コード1を返すこと"""

        # URL取得だけを失敗させ、CLIの失敗時出力を確認する。
        with patch.object(_env_press_http, FETCH_PRESS_PAGE_HTML_ATTR) as mock_fetch:
            mock_fetch.side_effect = URLError(FETCH_ERROR_REASON)

            exit_code, stdout, stderr = _run_cli_raw(
                *_url_args()
            )

        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout, '')
        self.assertIn(
            'target=--url',
            stderr,
        )
        self.assertIn('exception=URLError', stderr)
        self.assertIn('reason=network request failed', stderr)
        self.assertNotIn(FETCH_ERROR_REASON, stderr)
        self.assertNotIn('Traceback', stderr)

    def test_http_failure_displays_only_valid_status_and_local_redirect_reason(self) -> None:
        """応答文を転載せず、PressWatchが拒否したリダイレクトを区別すること"""
        with self.assertRaises(HTTPError) as redirect:
            _SameOriginRedirectHandler().redirect_request(
                Request(EXAMPLE_INDEX_URL), None, 302, 'Redirect', {},
                'https://other.invalid/dummy-private',
            )
        for error, expected in (
            (HTTPError(EXAMPLE_INDEX_URL, 503, FETCH_ERROR_REASON, {}, None), 'status=503'),
            (
                HTTPError(EXAMPLE_INDEX_URL, 99, FETCH_ERROR_REASON, {}, None),
                'HTTP request failed',
            ),
            (HTTPError(EXAMPLE_INDEX_URL, 302, redirect.exception.msg, {}, None), 'status=302'),
            (redirect.exception, 'redirect target rejected validation=cross_origin'),
        ):
            with self.subTest(expected=expected), patch.object(
                _env_press_http, FETCH_PRESS_PAGE_HTML_ATTR, side_effect=error,
            ), error:
                code, stdout, stderr = _run_cli_raw(*_url_args())
                self.assertEqual((code, stdout), (1, ''))
                self.assertIn(expected, stderr)
                self.assertEqual('validation=' in stderr, error is redirect.exception)
                self.assertEqual('status=' in stderr, expected.startswith('status='))
                self.assertNotIn(FETCH_ERROR_REASON, stderr)
                self.assertNotIn('dummy-private', stderr)
                self.assertNotIn(EXAMPLE_INDEX_URL, stderr)

    def test_transport_os_errors_use_a_generic_io_reason(self) -> None:
        """通信中のOS例外を入出力失敗に分類し、元の例外詳細を表示しないこと"""
        for error in (TimeoutError, ConnectionResetError):
            with self.subTest(error=error), patch.object(
                _env_press_http, FETCH_PRESS_PAGE_HTML_ATTR, side_effect=error(FETCH_ERROR_REASON),
            ):
                code, stdout, stderr = _run_cli_raw(*_url_args())
            self.assertEqual((code, stdout), (1, ''))
            self.assertIn('exception=OSError reason=I/O operation failed', stderr)
            self.assertNotIn(FETCH_ERROR_REASON, stderr)

    def test_main_reports_invalid_release_url_without_partial_json(
        self,
    ) -> None:
        """発表URLを拒否した理由を報告し、タイトル、URL、途中までのJSONを出力しないこと"""

        invalid_title = 'URL形式が不正な発表'
        html = _archive_page_html(
            invalid_title,
            '/press/日本語.html',
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            html_path = Path(temp_dir) / 'index.html'
            html_path.write_text(html, encoding='utf-8')

            exit_code, stdout, stderr = _run_cli_raw(
                *_from_file_args(html_path)
            )

        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout, '')
        self.assertEqual(len(stderr.splitlines()), 1)
        self.assertIn(
            'exception=InvalidPressReleaseUrlError',
            stderr,
        )
        self.assertIn('reason=invalid press release URL validation=non_ascii_character', stderr)
        self.assertNotIn(str(html_path), stderr)
        self.assertNotIn(invalid_title, stderr)
        self.assertNotIn("/press/日本語.html", stderr)

    def test_main_reports_invalid_archive_url_without_private_input(self) -> None:
        """認証情報を含む月別リンクを取得せず、固定理由だけを診断に残すこと"""

        href = 'https://dummy-private@example.com/press/202605.html'
        html = _press_index_html().replace('/press/202605.html', href)
        with patch.object(_env_press_http, FETCH_PRESS_PAGE_HTML_ATTR, return_value=html) as fetch:
            code, stdout, stderr = _run_cli_raw(*_url_args(), *_archive_month_limit_args(1))

        fetch.assert_called_once()
        self.assertEqual((code, stdout), (1, ''))
        self.assertEqual(len(stderr.splitlines()), 1)
        self.assertIn('exception=InvalidArchiveMonthUrlError', stderr)
        self.assertIn(
            'reason=invalid archive month URL validation=credentials_not_allowed',
            stderr
        )
        for private in (EXAMPLE_INDEX_URL, href, 'dummy-private', '1件目の発表'):
            self.assertNotIn(private, stderr)

    def test_main_does_not_create_output_file_on_fetch_error(self) -> None:
        """HTML取得失敗時にJSONスナップショットを作成しないこと"""

        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / 'snapshot.json'

            with patch.object(_env_press_http, FETCH_PRESS_PAGE_HTML_ATTR) as mock_fetch:
                mock_fetch.side_effect = URLError(FETCH_ERROR_REASON)

                exit_code, stdout, stderr = _run_cli_raw(
                    *_url_args(),
                    *_output_args(output_path),
                )

            output_exists = output_path.exists()

        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout, '')
        self.assertIn('exception=URLError', stderr)
        self.assertFalse(output_exists)

    def test_main_keeps_existing_output_file_on_fetch_error(self) -> None:
        """HTML取得失敗時に既存スナップショットを変更しないこと"""

        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / 'snapshot.json'
            output_path.write_text(
                EXISTING_OUTPUT_JSON,
                encoding=cli.JSON_OUTPUT_ENCODING,
            )

            with patch.object(_env_press_http, FETCH_PRESS_PAGE_HTML_ATTR) as mock_fetch:
                mock_fetch.side_effect = URLError(FETCH_ERROR_REASON)

                exit_code, stdout, stderr = _run_cli_raw(
                    *_url_args(),
                    *_output_args(output_path),
                )

            saved_json = output_path.read_text(
                encoding=cli.JSON_OUTPUT_ENCODING,
            )

        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout, '')
        self.assertIn('exception=URLError', stderr)
        self.assertEqual(saved_json, EXISTING_OUTPUT_JSON)

    def test_main_rejects_output_path_with_missing_parent(self) -> None:
        """存在しない親ディレクトリの出力先を取得前に拒否すること"""

        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = (
                Path(temp_dir) / 'missing-parent' / 'snapshot.json'
            )

            with patch.object(_env_press_http, FETCH_PRESS_PAGE_HTML_ATTR) as mock_fetch:
                exit_code, stdout, stderr = _run_cli_raw(
                    *_url_args(),
                    *_output_args(output_path),
                )

            output_exists = output_path.exists()

        mock_fetch.assert_not_called()
        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout, '')
        self.assertFalse(output_exists)
        self.assertIn('target=--output', stderr)
        self.assertIn('exception=FileNotFoundError', stderr)
        self.assertIn('reason=file not found', stderr)
        self.assertNotIn(str(output_path), stderr)

    def test_main_outputs_from_file_error_to_stderr(self) -> None:
        """保存済みHTMLを開けない場合に固定の操作名を出力すること"""

        # 存在しないパスを安全に作るため、一時ディレクトリ内の名前を使う。
        with tempfile.TemporaryDirectory() as temp_dir:
            missing_path = Path(temp_dir) / 'missing-index.html'

            exit_code, stdout, stderr = _run_cli_raw(
                *_from_file_args(missing_path)
            )

        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout, '')
        self.assertIn('target=--from-file', stderr)
        self.assertIn('exception=FileNotFoundError', stderr)
        self.assertNotIn('Traceback', stderr)

    def test_main_uses_fixed_reason_for_empty_exception(self) -> None:
        """元の例外にメッセージがなくても、あらかじめ定めた理由を表示すること"""

        # 空メッセージの例外で、reasonの補完だけを確認する。
        with patch.object(_env_press_http, FETCH_PRESS_PAGE_HTML_ATTR) as mock_fetch:
            mock_fetch.side_effect = RuntimeError()

            exit_code, stdout, stderr = _run_cli_raw(
                *_url_args()
            )

        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout, '')
        self.assertIn('exception=RuntimeError', stderr)
        self.assertIn('reason=unexpected failure', stderr)

    def test_main_stops_when_archive_month_page_fetch_fails(self) -> None:
        """月別ページ取得時の例外で途中結果をJSON出力しないこと"""

        def fetcher(url: str, **_kwargs: object) -> str:
            # 最初のindex.html取得だけ成功させ、月別ページ取得で失敗させる。
            if url == EXAMPLE_INDEX_URL:
                return _press_index_html()
            raise URLError(FETCH_ERROR_REASON)

        with patch.object(
            _env_press_http,
            FETCH_PRESS_PAGE_HTML_ATTR,
            side_effect=fetcher,
        ):
            exit_code, stdout, stderr = _run_cli_raw(
                *_url_args(),
                *_archive_month_limit_args(limit=1),
            )

        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout, '')
        self.assertIn(
            'target=--url',
            stderr,
        )
        self.assertIn('exception=URLError', stderr)
        self.assertIn('reason=network request failed', stderr)
        self.assertNotIn(FETCH_ERROR_REASON, stderr)
        self.assertNotIn('stop_reason', stderr)

    def test_main_outputs_runtime_error_when_json_output_fails(self) -> None:
        """JSONの生成に失敗した場合、例外本文を含めずにエラーを報告し、終了コード1を返すこと"""

        with patch.object(_env_press_http, FETCH_PRESS_PAGE_HTML_ATTR) as mock_fetch:
            mock_fetch.return_value = _press_index_html()

            # 取得後のJSON出力で失敗しても、同じエラー形式に揃える。
            with patch.object(cli.json, 'dumps') as mock_json_dumps:
                mock_json_dumps.side_effect = RuntimeError(
                    'json output\nfailed'
                )

                exit_code, stdout, stderr = _run_cli_raw(
                    *_url_args()
                )

        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout, '')
        self.assertIn(
            'target=--url',
            stderr,
        )
        self.assertIn('exception=RuntimeError', stderr)
        self.assertNotIn('json output', stderr)
        self.assertEqual(stderr.count('\n'), 1)
        self.assertNotIn('Traceback', stderr)

    def test_partial_stdout_write_reports_failure(self) -> None:
        """結果JSONを一部しか書けない場合はstdoutの出力失敗を返すこと"""
        buffer = io.StringIO()
        stdout = Mock(wraps=buffer)
        stdout.write.side_effect = lambda message: buffer.write(message[:4])
        stderr = io.StringIO()
        with (
            patch.object(cli.sys, 'stdout', stdout),
            redirect_stderr(stderr),
            patch.object(
                _env_press_http,
                FETCH_PRESS_PAGE_HTML_ATTR,
                return_value=_press_index_html(),
            ),
            patch.object(cli.sys, 'argv', _cli_argv(*_url_args())),
        ):
            code = cli.main()
        self.assertEqual(code, 1)
        self.assertEqual(len(buffer.getvalue()), 4)
        self.assertIn('error: target=stdout ', stderr.getvalue())

    def test_main_keeps_output_file_when_stdout_flush_fails(self) -> None:
        """stdout flush失敗時も書き込み済みスナップショットを残すこと"""

        stdout = Mock()
        # argparseの色表示判定から実際のstdoutと同様に整数のfdを返す。
        stdout.fileno.return_value = 1
        stdout.write.side_effect = len
        stdout.flush.side_effect = BrokenPipeError('flush failed')
        stderr = io.StringIO()

        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / 'snapshot.json'

            with (
                patch.object(_env_press_http, FETCH_PRESS_PAGE_HTML_ATTR) as mock_fetch,
                patch(
                    'sys.argv',
                    _cli_argv(
                        *_url_args(),
                        *_output_args(output_path),
                    ),
                ),
                patch.object(cli.sys, 'stdout', stdout),
                patch.object(cli.sys, '__stdout__', stdout),
                patch.object(diagnostics, 'replace_with_devnull') as mock_redirect,
                redirect_stderr(stderr),
            ):
                mock_fetch.return_value = _press_index_html()
                exit_code = cli.main()

            saved_payload = json.loads(
                output_path.read_text(encoding=cli.JSON_OUTPUT_ENCODING)
            )

        self.assertEqual(exit_code, 1)
        self.assertEqual(saved_payload['count'], 2)
        self.assertIn('target=stdout', stderr.getvalue())
        self.assertIn('exception=BrokenPipeError', stderr.getvalue())
        self.assertIn('reason=output pipe closed', stderr.getvalue())
        self.assertEqual(stderr.getvalue().count('\n'), 1)
        self.assertNotIn('Traceback', stderr.getvalue())
        stdout.write.assert_called_once()
        stdout.flush.assert_called_once_with()
        mock_redirect.assert_called_once_with(1)

    def test_main_does_not_catch_keyboard_interrupt(self) -> None:
        """KeyboardInterruptは捕捉しないこと"""

        with patch.object(_env_press_http, FETCH_PRESS_PAGE_HTML_ATTR) as mock_fetch:
            mock_fetch.side_effect = KeyboardInterrupt()

            with self.assertRaises(KeyboardInterrupt):
                _run_cli_raw(*_url_args())

    def test_main_does_not_catch_system_exit(self) -> None:
        """SystemExitは捕捉しないこと"""

        with patch.object(_env_press_http, FETCH_PRESS_PAGE_HTML_ATTR) as mock_fetch:
            mock_fetch.side_effect = SystemExit(99)

            with self.assertRaises(SystemExit) as raised:
                _run_cli_raw(*_url_args())

        self.assertEqual(raised.exception.code, 99)


class CliProcessOutputTest(unittest.TestCase):
    """CLIの引数エラーと標準出力・標準エラー出力の検証"""

    def test_parser_does_not_repeat_invalid_argument(self) -> None:
        """不正な型の引数の値をstderrへ転載せず、終了コード2で拒否すること"""
        stderr = io.StringIO()
        with (
            patch.object(_env_press_http, FETCH_PRESS_PAGE_HTML_ATTR) as mock_fetch,
            redirect_stderr(stderr),
            patch('sys.argv', ['scraper', '--archive-month-limit', 'dummy-private-input']),
            self.assertRaises(SystemExit) as result,
        ):
            cli.main()
        mock_fetch.assert_not_called()
        self.assertEqual(result.exception.code, 2)
        self.assertIn('error: invalid arguments. See --help.', stderr.getvalue())
        self.assertNotIn('dummy-private-input', stderr.getvalue())

    @unittest.skipUnless(sys.platform == 'linux', '/dev/stderrへの出力はLinuxで検証')
    def test_stdout_suppressed_result_can_use_dev_stderr(self) -> None:
        """標準出力を無効にしても、--output /dev/stderrで結果のJSONを出力できること"""
        package = Path(cli.__file__).resolve().parents[2]
        fixture = package / 'tests/fixtures/env_press_index_sample.html'
        with tempfile.TemporaryFile() as stderr:
            result = subprocess.run(
                [sys.executable, '-B', '-m', 'press_watch_scraper', '--from-file', str(fixture),
                 '--output', '/dev/stderr', '--no-stdout-json'],
                env={'PYTHONPATH': str(package / 'src')}, stdout=subprocess.PIPE,
                stderr=stderr, timeout=10,
            )
            stderr.seek(0)
            output = stderr.read()
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b'')
        self.assertGreater(json.loads(output)['count'], 0)

    def test_python_warning_is_discarded_during_parse(self) -> None:
        """HTML解析中の警告をstderrに残さず、stdoutへ結果JSONを出すこと"""
        package = Path(cli.__file__).resolve().parents[2]
        fixtures = package / 'tests/fixtures'
        result = subprocess.run(
            [
                sys.executable, '-B',
                str(Path(__file__).with_name('scraper_cli_subprocess_support.py')),
                '--from-file', str(fixtures / 'env_press_index_sample.html'),
            ],
            env={'PYTHONPATH': str(package / 'src')},
            capture_output=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b'')
        self.assertGreater(json.loads(result.stdout)['count'], 0)

    def test_output_option_does_not_reveal_failed_input(self) -> None:
        """出力先指定後の失敗も、URLやパスを出さず操作名で診断すること"""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / 'snapshot.json'
            for option, value in (
                ('--url', 'https://dummy-user:dummy-private@example.invalid/press/'),
                ('--from-file', str(root / 'dummy-private.html')),
            ):
                with (
                    self.subTest(option=option),
                    patch('press_watch_scraper._env_press_http._open_same_origin_url') as open_url,
                ):
                    code, stdout, stderr = _run_cli_raw(option, value, '--output', str(output))
                    open_url.assert_not_called()
                    self.assertEqual((code, stdout), (1, ''))
                    self.assertNotIn('dummy-private', stderr)
                    self.assertIn(f'target={option} ', stderr)
                    if option == '--url':
                        self.assertIn('validation=credentials_not_allowed', stderr)
                    self.assertFalse(output.exists())

    def test_read_only_stdout_reports_result_output_failure(self) -> None:
        """書込み不能なstdoutを出力失敗として診断し、終了コード1を返すこと"""
        package = Path(cli.__file__).resolve().parents[2]
        fixture = package / 'tests/fixtures/env_press_index_sample.html'
        with open(os.devnull, 'rb') as stdout:
            result = subprocess.run(
                [sys.executable, '-B', '-m', 'press_watch_scraper', '--from-file', str(fixture)],
                env={'PYTHONPATH': str(package / 'src')},
                stdout=stdout, stderr=subprocess.PIPE, timeout=10,
            )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(b'error: target=stdout ', result.stderr)

    def test_full_unbuffered_stdout_rejects_help_and_result(self) -> None:
        """満杯の非ブロッキングstdoutへ書けない場合は終了コード1を返すこと"""
        package = Path(cli.__file__).resolve().parents[2]
        fixture = package / 'tests/fixtures/env_press_index_sample.html'
        for arguments in (['--help'], ['--from-file', str(fixture)]):
            with self.subTest(option=arguments[0]):
                reader, writer = os.pipe()
                try:
                    os.set_blocking(writer, False)
                    for chunk in (b'x' * 4096, b'x'):
                        with self.assertRaises(BlockingIOError):
                            while True:
                                os.write(writer, chunk)
                    result = subprocess.run(
                        [sys.executable, '-B', '-u', '-m', 'press_watch_scraper', *arguments],
                        env={'PYTHONPATH': str(package / 'src')},
                        stdout=writer, stderr=subprocess.PIPE, timeout=10,
                    )
                    self.assertEqual(result.returncode, 1, result.stderr)
                finally:
                    os.close(writer)
                    os.close(reader)


if __name__ == '__main__':
    unittest.main()
