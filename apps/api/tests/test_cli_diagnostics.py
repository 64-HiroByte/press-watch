"""記事取得・保存コマンドと定期取得管理コマンドの診断出力の回帰テスト"""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from press_watch_api.commands import _cli_diagnostics, _scraper_cli, fetch_and_save_env_press as fetch

from fetch_cli_subprocess_support import CLI_ENV, full_pipe
from scraper_subprocess_support import NATIVE_STDERR_MARKER


FETCH_CLI_SUPPORT = Path(__file__).with_name('fetch_cli_subprocess_support.py')
SCRAPER_SUPPORT = Path(__file__).with_name('scraper_subprocess_support.py')


class CliDiagnosticBoundaryTest(unittest.TestCase):
    """標準出力と標準エラー出力の切り替えと診断を検証"""

    def test_replace_with_devnull_closes_fd_when_dup2_fails(self) -> None:
        """標準出力などの切り替えに失敗しても、出力を破棄するために開いたファイル記述子を閉じること"""
        with (
            patch.object(_cli_diagnostics.os, "open", return_value=99),
            patch.object(_cli_diagnostics.os, "dup2", side_effect=OSError) as duplicate,
            patch.object(_cli_diagnostics.os, "close") as close,
        ):
            with self.assertRaises(OSError):
                _cli_diagnostics.replace_with_devnull(42)

        duplicate.assert_called_once_with(99, 42)
        close.assert_called_once_with(99)

    def test_argument_diagnostics_do_not_repeat_input(self) -> None:
        """両CLIの未認識引数を安全な診断と終了コード2で拒否すること"""
        for command in ('fetch_and_save_env_press', 'run_fetch_job'):
            with self.subTest(command=command):
                result = subprocess.run(
                    [sys.executable, '-B', '-m',
                     f'press_watch_api.commands.{command}', '--dummy-private-input'],
                    env=CLI_ENV,
                    text=True, capture_output=True, timeout=10,
                )
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertIn('error:', result.stderr)
                self.assertNotIn('dummy-private-input', result.stderr)

    def test_scraper_native_stderr_is_never_forwarded(self) -> None:
        """scraperが標準エラー出力に直接書いた内容を親プロセスが転送しないこと"""
        result = subprocess.run(
            [sys.executable, '-B', str(SCRAPER_SUPPORT), 'check-native-stderr'],
            env=CLI_ENV, text=True, capture_output=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertNotIn(NATIVE_STDERR_MARKER, result.stderr)
        self.assertEqual(result.stderr, 'progress\n')

    def test_python_and_os_stderr_are_discarded_during_entry(self) -> None:
        """警告・OSの出力を遮断し、CLIが生成したエラーメッセージだけを残すこと"""
        result = subprocess.run(
            [sys.executable, '-B', str(FETCH_CLI_SUPPORT), 'emit-diagnostics'],
            env=CLI_ENV,
            text=True, capture_output=True, timeout=10,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertEqual(
            result.stderr,
            'error: target=DATABASE_URL exception=RuntimeError '
            'reason=database configuration could not be loaded\n',
        )

    def test_missing_stderr_does_not_redirect_parser_diagnostics_to_stdout(self) -> None:
        """stderrを閉じた記事取得・保存コマンドと定期取得管理コマンドは引数エラーをstdoutへ書かないこと"""
        for module in (fetch.__name__, 'press_watch_api.commands.run_fetch_job'):
            with self.subTest(module=module):
                result = subprocess.run(
                    [sys.executable, '-B', '-m', module, '--dummy-private-input'],
                    env=CLI_ENV, preexec_fn=lambda: os.close(2),
                    text=True, stdout=subprocess.PIPE, timeout=10,
                )
                self.assertEqual((result.returncode, result.stdout), (1, ''))

    def test_help_write_failure_uses_exit_code_one(self) -> None:
        """ヘルプ出力の切断を終了コード1で返し、終了時に再出力しないこと"""
        for command in ('fetch_and_save_env_press', 'run_fetch_job'):
            with self.subTest(command=command):
                reader, writer = os.pipe()
                os.close(reader)
                with os.fdopen(writer, 'wb') as stdout:
                    result = subprocess.run(
                        [sys.executable, '-B', '-m',
                         f'press_watch_api.commands.{command}', '--help'],
                        env=CLI_ENV,
                        stdout=stdout, stderr=subprocess.PIPE, timeout=10,
                    )
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stderr, b'')

    def test_full_nonblocking_pipe_rejects_argument_diagnostic_and_help(self) -> None:
        """満杯の出力先への引数診断とヘルプは終了コード1を返すこと"""
        for command in ('fetch_and_save_env_press', 'run_fetch_job'):
            entry = [sys.executable, '-B', '-u', '-m', f'press_watch_api.commands.{command}']
            with self.subTest(command=command, output='stderr'), full_pipe() as stderr:
                result = subprocess.run(
                    [*entry, '--dummy-private-input'], env=CLI_ENV,
                    stdout=subprocess.PIPE, stderr=stderr, timeout=10,
                )
                self.assertEqual((result.returncode, result.stdout), (1, b''))
            with self.subTest(command=command, output='stdout'), full_pipe() as stdout:
                result = subprocess.run(
                    [*entry, '--help'], env=CLI_ENV,
                    stdout=stdout, stderr=subprocess.PIPE, timeout=10,
                )
                self.assertEqual((result.returncode, result.stderr), (1, b''))

    def test_supervisor_argument_diagnostic_does_not_wait_for_full_blocking_stderr(self) -> None:
        """定期取得管理コマンドは自身の引数と記事取得・保存コマンドに渡す引数のどちらに誤りがあっても、stderrの空きを待たず終了すること"""
        command = [sys.executable, '-B', '-m', 'press_watch_api.commands.run_fetch_job']
        for option in ('--expected-db-name', '--dummy-private-input'):
            with self.subTest(option=option), full_pipe() as stderr:
                os.set_blocking(stderr, True)
                result = subprocess.run(
                    [*command, option], env=CLI_ENV,
                    stdout=subprocess.PIPE, stderr=stderr, timeout=5,
                )
                self.assertEqual((result.returncode, result.stdout), (1, b''))
                self.assertTrue(os.get_blocking(stderr))

    def test_verbose_fetch_exits_when_blocking_stderr_is_full(self) -> None:
        """実際のscraperの進捗を転送できない場合はcommitや結果出力の前に終了すること"""
        fixture = _scraper_cli._scraper_package_dir() / 'tests/fixtures/env_press_index_sample.html'
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory) / 'uv-cache'
            committed = Path(directory) / 'committed'
            command = [
                sys.executable, '-B', str(FETCH_CLI_SUPPORT), 'save-fixture', str(committed),
                '--from-file', str(fixture), '--verbose',
            ]
            environment = {**CLI_ENV, 'PATH': os.environ['PATH'], 'UV_CACHE_DIR': str(cache)}
            control = subprocess.run(command, env=environment, capture_output=True, timeout=10)
            self.assertEqual(control.returncode, 0, control.stderr)
            self.assertGreater(json.loads(control.stdout)['fetched_count'], 0)
            self.assertIn(b'reading file: --from-file', control.stderr)
            self.assertTrue(committed.exists())
            committed.unlink()

            with full_pipe() as stderr:
                os.set_blocking(stderr, True)
                result = subprocess.run(
                    command, env=environment, stdout=subprocess.PIPE, stderr=stderr, timeout=5,
                )
                self.assertEqual((result.returncode, result.stdout), (1, b''))
                self.assertFalse(committed.exists())
                self.assertTrue(os.get_blocking(stderr))

    def test_unwritable_stdout_reports_committed_result_failure(self) -> None:
        """commit後に結果を書けない場合は保存が完了したことを示すメッセージと終了コード1を返すこと"""
        command = [sys.executable, '-B', str(FETCH_CLI_SUPPORT), 'save-result']
        with open(os.devnull, 'rb') as stdout:
            with self.subTest(output='read-only'):
                result = subprocess.run(
                    command, env=CLI_ENV, stdout=stdout, stderr=subprocess.PIPE, timeout=10,
                )
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(b'database commit succeeded but result output failed', result.stderr)
        with self.subTest(output='full nonblocking pipe'), full_pipe() as stdout:
            result = subprocess.run(
                [sys.executable, '-u', *command[1:]], env=CLI_ENV,
                stdout=stdout, stderr=subprocess.PIPE, timeout=10,
            )
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn(b'database commit succeeded but result output failed', result.stderr)

    def test_unwritable_stdout_does_not_prevent_commit_when_stderr_is_full(self) -> None:
        """結果を書けず保存完了のメッセージも届かない場合に、commit後に終了コード1を返すこと"""
        with (
            tempfile.TemporaryDirectory() as directory,
            open(os.devnull, 'rb') as stdout,
            full_pipe() as stderr,
        ):
            committed = Path(directory) / 'committed'
            command = [sys.executable, '-B', str(FETCH_CLI_SUPPORT), 'save-result', str(committed)]
            os.set_blocking(stderr, True)
            result = subprocess.run(
                command, env=CLI_ENV, stdout=stdout, stderr=stderr, timeout=5,
            )
            self.assertEqual(result.returncode, 1)
            self.assertTrue(committed.exists())
            self.assertTrue(os.get_blocking(stderr))
