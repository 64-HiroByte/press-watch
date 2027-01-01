"""定期取得の準備、TLS接続、子プロセスの停止処理の検証"""

import fcntl
import io
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from collections.abc import Iterator
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from unittest.mock import ANY, MagicMock, call, patch

from press_watch_api.commands import _job_lock, _job_supervisor, run_fetch_job as job

from fetch_cli_subprocess_support import CLI_ENV, RESULT_MARKER, full_pipe


JOB_COMMAND = [sys.executable, '-B', str(Path(__file__).with_name('fetch_job_subprocess_support.py'))]
WORKER_SUPPORT = Path(__file__).with_name('fetch_job_worker_subprocess_support.py')
WORKER_COMMAND = [sys.executable, '-B', str(WORKER_SUPPORT)]
LOCK_COMMAND = [*WORKER_COMMAND, 'hold-lock']
JOB_ENV = {
    **CLI_ENV,
    'DATABASE_URL': 'postgresql://writer:synthetic@db.invalid/example?sslmode=verify-full',
    'PRESSWATCH_DB_CA_CERT': 'synthetic-ca',
}


def close_standard_streams() -> None:
    """子プロセス起動前に標準入出力をすべて閉じる"""
    for fd in (0, 1, 2):
        os.close(fd)


class JobPreparationTest(unittest.TestCase):
    """実接続しない準備起動の契約"""

    def test_prepare_without_credentials_does_not_start_processes(self) -> None:
        """資格情報なしの準備が成功し、子プロセスを起動しないこと"""
        with (
            patch.dict(
                os.environ,
                {'PATH': os.environ.get('PATH', '')},
                clear=True,
            ),
            patch('subprocess.Popen') as spawn,
        ):
            with redirect_stderr(io.StringIO()) as output:
                code = job.main(['--prepare-only', '--archive-month-limit', '6'])
        self.assertEqual(code, 0)
        spawn.assert_not_called()
        self.assertIn('prepared', output.getvalue())

    def test_prepare_without_pydantic_reports_missing_dependency(self) -> None:
        """取得本体がPydanticを読み込めない場合は準備を失敗させ、固定の診断だけを出すこと"""
        result = subprocess.run(
            [
                sys.executable, '-B', '-c',
                'import sys\n'
                'sys.modules["pydantic"] = None\n'
                'from press_watch_api.commands.run_fetch_job import main\n'
                'raise SystemExit(main())',
                '--prepare-only', '--archive-month-limit', '6',
            ],
            env={**CLI_ENV, 'PATH': os.environ['PATH']},
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, '')
        self.assertEqual(result.stderr, 'job reason=dependencies_missing exit_code=1\n')

    def test_prepare_without_uv_stops_before_connection_setup(self) -> None:
        """uvだけが見つからなければ依存不足を報告し、接続準備や子の起動をしないこと"""
        self._assert_missing_dependency(uv=None, python_exists=True)

    def test_prepare_without_scraper_python_stops_before_connection_setup(self) -> None:
        """scraper用Pythonだけがなければ依存不足を報告し、接続準備や子の起動をしないこと"""
        self._assert_missing_dependency(uv='/unused/uv', python_exists=False)

    def _assert_missing_dependency(self, *, uv: str | None, python_exists: bool) -> None:
        """探索結果を個別に差し替え、準備失敗の診断と後続処理の未実行を確認

        Args:
            uv: uvの探索結果。見つからない場合はNone
            python_exists: scraper用Pythonの配置確認結果
        """
        with (
            patch('shutil.which', return_value=uv) as which,
            patch.object(Path, 'is_file', autospec=True, return_value=python_exists) as is_file,
            patch.object(job, 'connection_environment') as configure,
            patch.object(job, 'certificate_environment') as certificate,
            patch.object(job, 'supervise_processes') as supervise,
            patch('subprocess.Popen') as spawn,
            redirect_stderr(io.StringIO()) as output,
        ):
            code = job.main(['--prepare-only'])

        self.assertEqual(code, 1)
        self.assertEqual(output.getvalue(), 'job reason=dependencies_missing exit_code=1\n')
        which.assert_called_once_with('uv')
        if uv is not None:
            root = Path(__file__).resolve().parents[3]
            is_file.assert_called_once_with(root / 'packages/scraper/.venv/bin/python')
        configure.assert_not_called()
        certificate.assert_not_called()
        supervise.assert_not_called()
        spawn.assert_not_called()


class JobFetchArgumentsTest(unittest.TestCase):
    """定期取得から記事取得・保存コマンドへ渡す引数を検証"""

    def test_normal_job_forwards_fetch_arguments_in_order(self) -> None:
        """引数の順序を保ち、取得モードでsupervise_processesを一度だけ呼ぶこと"""
        arguments = [
            '--url', 'https://www.env.go.jp/press/index.html',
            '--archive-month-limit', '6', '--known-release-months', '3', '--verbose',
        ]
        expected = [
            sys.executable, '-m', 'press_watch_api.commands.fetch_and_save_env_press',
            *arguments,
        ]
        with (
            patch.object(job, 'connection_environment', return_value={}),
            patch.object(job, 'certificate_environment'),
            patch.dict(os.environ, {'PGSSLROOTCERT': '/unused/ca.crt'}),
            patch.object(job, 'supervise_processes', return_value=('completed', 0)) as supervise,
            patch('subprocess.Popen') as spawn,
            redirect_stderr(io.StringIO()),
        ):
            code = job.main(arguments)

        self.assertEqual(code, 0)
        supervise.assert_called_once()
        self.assertIs(supervise.call_args.kwargs['check_only'], False)
        self.assertEqual(supervise.call_args.args[0], expected)
        self.assertEqual(supervise.call_args.kwargs['lock_command'], [
            sys.executable, '-m', 'press_watch_api.commands.run_fetch_job', '--lock-worker',
        ])
        spawn.assert_not_called()

    def test_common_argument_errors_precede_connection_setup(self) -> None:
        """取得条件の矛盾や既知URLの対象月数の誤りを接続準備前に拒否すること"""
        for arguments, reason in (
            (['--from-file', 'unused', '--all-archive-months'],
             '--from-file cannot be used with --all-archive-months.'),
            (['--archive-month-limit', '0', '--all-archive-months'],
             '--archive-month-limit cannot be used with --all-archive-months.'),
            (['--known-release-months', '0'], '--known-release-months must be greater than 0.'),
        ):
            with (
                self.subTest(arguments=arguments),
                patch.object(job, 'connection_environment') as configure,
                patch.object(job, 'supervise_processes') as supervise,
                redirect_stderr(io.StringIO()) as output,
                self.assertRaises(SystemExit) as error,
            ):
                job.main(arguments)
            self.assertEqual(error.exception.code, 2)
            self.assertIn(f'error: {reason}', output.getvalue())
            configure.assert_not_called()
            supervise.assert_not_called()


class InvalidPreparationTest(unittest.TestCase):
    """scraperが拒否する引数を準備段階で検出"""

    def test_invalid_crawl_arguments_fail_before_starting(self) -> None:
        """負の巡回上限とファイル入力との併用を子起動前に拒否すること"""
        invalid_arguments = (
            ['--archive-month-limit', '-1'],
            ['--from-file', '/tmp/unused.html', '--archive-month-limit', '6'],
        )
        for arguments in invalid_arguments:
            with (
                self.subTest(arguments=arguments),
                patch('subprocess.Popen') as spawn,
            ):
                with (
                    redirect_stderr(io.StringIO()),
                    self.assertRaises(SystemExit) as error,
                ):
                    job.main(['--prepare-only', *arguments])
                self.assertEqual(error.exception.code, 2)
                spawn.assert_not_called()


class JobFailureReportingTest(unittest.TestCase):
    """接続準備と取得の監視で異なる失敗理由を返すこと"""

    def test_invalid_configuration_stops_before_supervisor(self) -> None:
        """設定不足やTLS指定の不備があれば、CA証明書の配置やプロセス管理に進まず固定の診断だけを出すこと"""
        for settings in ({}, {
            'DATABASE_URL': 'postgresql://writer:example@db.invalid/postgres?sslmode=require',
            'PRESSWATCH_DB_CA_CERT': 'synthetic-ca',
        }):
            with (
                self.subTest(configured=bool(settings)),
                patch.dict(os.environ, settings, clear=True),
                patch.object(job, 'certificate_environment') as certificate,
                patch.object(job, 'supervise_processes') as supervise,
                redirect_stdout(io.StringIO()) as stdout,
                redirect_stderr(io.StringIO()) as output,
            ):
                code = job.main([])

            self.assertEqual(code, 1)
            certificate.assert_not_called()
            supervise.assert_not_called()
            self.assertEqual(stdout.getvalue(), '')
            self.assertEqual(output.getvalue(), 'job reason=configuration_failed exit_code=1\n')

    def test_supervisor_failure_reports_runtime_error_and_removes_ca(self) -> None:
        """監視中に発生した例外の詳細を出さず、一時的なCA証明書を削除して設定を復元すること"""
        with (
            patch.dict(
                os.environ,
                {
                    'DATABASE_URL': 'postgresql://writer:example@db.invalid/postgres?sslmode=verify-full',
                    'PRESSWATCH_DB_CA_CERT': 'synthetic-ca',
                    'PGSSLROOTCERT': '/previous/ca.crt',
                },
                clear=True,
            ),
            patch.object(
                job, 'supervise_processes', side_effect=OSError('synthetic detail'),
            ) as supervise,
            redirect_stderr(io.StringIO()) as output,
        ):
            code = job.main([])
            self.assertEqual(os.environ['PGSSLROOTCERT'], '/previous/ca.crt')

        self.assertEqual(code, 1)
        self.assertEqual(
            output.getvalue().strip(),
            'job reason=supervisor_failed_save_state_unknown exit_code=1',
        )
        self.assertFalse(Path(supervise.call_args.args[1]['PGSSLROOTCERT']).exists())

    def test_final_report_follows_certificate_cleanup(self) -> None:
        """一時CA証明書を片付けてから、実行結果または後始末の失敗を一度だけ報告すること"""
        certificate_environment = job.certificate_environment
        supervisor_results = (
            ('completed', 0),
            ('lock_conflict', 3),
            ('timeout', 124),
            ('interrupted', 130),
            ('interrupted', 143),
        )
        cases = [(result, False, result) for result in supervisor_results]
        cases.append((('completed', 0), True, ('configuration_failed', 1)))
        for supervisor_result, cleanup_fails, (reason, expected_code) in cases:
            reports_during_cleanup = []

            @contextmanager
            def observe_certificate_cleanup() -> Iterator[None]:
                """実際の一時CAを片付けてから出力を観察し、後始末の失敗を模擬

                Yields:
                    一時CAが設定されている定期取得の実行区間

                Raises:
                    OSError: 後始末が失敗するケースの模擬例外
                """
                with certificate_environment():
                    yield
                reports_during_cleanup.append(os.pread(output.fileno(), 4096, 0))
                if cleanup_fails:
                    raise OSError('synthetic cleanup failure')

            with (
                self.subTest(supervisor_result=supervisor_result, cleanup_fails=cleanup_fails),
                tempfile.TemporaryFile() as output,
                patch.dict(os.environ, JOB_ENV, clear=True),
                patch.object(job, 'certificate_environment', observe_certificate_cleanup),
                patch.object(job, 'supervise_processes', return_value=supervisor_result) as supervise,
                redirect_stderr(output),
            ):
                code = job.main([])
                supervise.assert_called_once()
                self.assertEqual(code, expected_code)
                reports = os.pread(output.fileno(), 4096, 0).splitlines()
                self.assertEqual(len(reports), 1)
                self.assertEqual(
                    reports[0], f'job reason={reason} exit_code={expected_code}'.encode(),
                )
                self.assertEqual(reports_during_cleanup, [b''])

    def test_monitor_shows_its_warning_and_only_fixed_child_diagnostics(self) -> None:
        """親の警告と取得コマンドの診断が届き、子が標準エラー出力に直接書いた内容は混ざらないこと"""
        result = subprocess.run(
            [*JOB_COMMAND, 'job-with-warning'],
            env=JOB_ENV, text=True, capture_output=True, timeout=10,
        )
        self.assertEqual((result.returncode, result.stdout), (1, ''))
        self.assertIn('reason=database configuration could not be loaded', result.stderr)
        self.assertIn('job reason=acquisition_failed_save_state_unknown', result.stderr)
        self.assertIn('synthetic supervisor warning', result.stderr)
        self.assertNotIn('dummy-private', result.stderr)

    def test_missing_standard_streams_do_not_collide_with_lock_socket(self) -> None:
        """標準入出力が欠落してもロック確認と解放が成功すること"""
        result = subprocess.run(
            [*JOB_COMMAND, 'check-with-mock-lock'],
            env=JOB_ENV, stdin=subprocess.DEVNULL, capture_output=True,
            preexec_fn=close_standard_streams, timeout=10,
        )
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'', b''))

    def test_lock_exit_preserves_pending_result(self) -> None:
        """ロック保持プロセスの終了時は、最後の通知や切断に応じた理由を報告し、取得を開始しないこと"""
        cases = (
            (0, [BlockingIOError, b'conflict'], 3, 'lock_conflict'),
            (1, [BlockingIOError, b'failed'], 1, 'lock_failed'),
            (1, [BlockingIOError, b'locked', b'alive', b'failed'], 1, 'lock_failed'),
            (1, [BlockingIOError, b'locked', BlockingIOError], 1, 'lock_lost'),
            (1, [BlockingIOError, BlockingIOError], 1, 'lock_lost'),
            (1, [ConnectionResetError], 1, 'lock_lost'),
            (1, [BlockingIOError, ConnectionResetError], 1, 'lock_lost'),
        )
        for status, receives, expected, reason in cases:
            parent, child = MagicMock(), MagicMock()
            child.fileno.return_value = 10
            parent.recv.side_effect = receives
            lock = MagicMock(returncode=status)
            lock.poll.return_value = status
            with (
                self.subTest(receives=receives),
                patch.object(_job_supervisor.socket, 'socketpair', return_value=(parent, child)),
                patch.object(subprocess, 'Popen', return_value=lock) as spawn,
                redirect_stderr(io.StringIO()) as stderr,
            ):
                code = job.supervise(['unused-fetch-command'], {})
                self.assertEqual(code, expected)
                self.assertIn(f'job reason={reason} exit_code={expected}', stderr.getvalue())
                spawn.assert_called_once()


class DiagnosticIdentityTest(unittest.TestCase):
    """接続診断で承認したDB・ロールとの一致を確認"""

    def test_worker_rejects_wrong_identity_before_lock(self) -> None:
        """管理ロール・APIロール・別DBではロックを取らず診断に失敗すること"""
        mismatched_identities = (
            ('postgres', 'postgres'),
            ('presswatch_api_readonly', 'postgres'),
            ('presswatch_fetch_writer', 'other'),
        )
        for actual in mismatched_identities:
            with self.subTest(actual=actual):
                code, connection, channel = self.run_worker(actual)
                self.assertEqual(code, 1)
                connection.execute.assert_called_once_with('SELECT current_user, current_database()')
                channel.send.assert_called_once_with(b'failed')
                channel.close.assert_called_once()

    def test_matching_identity_checks_and_releases_lock(self) -> None:
        """主体の照合後に旧版と同じキーでロックし、停止要求で終了すること"""
        code, connection, channel = self.run_worker(
            ('presswatch_fetch_writer', 'postgres'),
        )
        self.assertEqual(code, 0)
        self.assertEqual(connection.execute.call_args_list, [
            call('SELECT current_user, current_database()'),
            call('SELECT pg_try_advisory_lock(%s)', (0x5052455353574154,)),
        ])
        channel.send.assert_called_once_with(b'locked')
        channel.recv.assert_called_once_with(100)

    def test_conflict_exits_without_waiting_for_stop(self) -> None:
        """通常取得でロックが競合した場合は競合だけを通知し、停止要求を待たずに終了すること"""
        code, connection, channel = self.run_worker(locked=False)
        self.assertEqual(code, 0)
        connection.execute.assert_called_once_with(
            'SELECT pg_try_advisory_lock(%s)', (0x5052455353574154,),
        )
        channel.send.assert_called_once_with(b'conflict')
        channel.recv.assert_not_called()

    def test_heartbeat_uses_locked_session(self) -> None:
        """同じ接続で死活を確認し、応答を通知した後も停止要求までロックを保持すること"""
        code, _, channel = self.run_worker(messages=(TimeoutError, b'stop'))
        self.assertEqual(code, 0)
        self.assertEqual(channel.method_calls, [
            call.settimeout(5),
            call.execute('SELECT pg_try_advisory_lock(%s)', (0x5052455353574154,)),
            call.send(b'locked'),
            call.recv(100),
            call.execute('SELECT 1'),
            call.send(b'alive'),
            call.recv(100),
            call.release(None, None, None),
            call.close(),
        ])

    def test_heartbeat_failure_reports_only_failure_after_lock(self) -> None:
        """死活確認に失敗したら接続を閉じ、例外の内容を含めず失敗を通知すること"""
        code, connection, channel = self.run_worker(
            messages=(TimeoutError,), heartbeat=OSError('synthetic detail'),
        )
        self.assertEqual(code, 1)
        connection.execute.assert_called_with('SELECT 1')
        self.assertEqual(channel.send.call_args_list, [call(b'locked'), call(b'failed')])

    def test_broken_channel_during_notification(self) -> None:
        """ロック取得も失敗も通知できない場合に例外を漏らさず異常終了すること"""
        code, _, channel = self.run_worker(send_error=BrokenPipeError('synthetic detail'))
        self.assertEqual(code, 1)
        self.assertEqual(channel.send.call_args_list, [call(b'locked'), call(b'failed')])
        channel.recv.assert_not_called()

    def run_worker(
        self,
        actual: tuple[str, str] | None = None,
        *,
        locked: bool = True,
        messages: tuple = (b'stop',),
        heartbeat: tuple[int] | Exception = (1,),
        send_error: OSError | None = None,
    ) -> tuple[int, MagicMock, MagicMock]:
        """DBと通信路を模擬し、接続条件と終了時の後始末を確認

        Args:
            actual: 診断で返すロール名とDB名、通常取得ではNone
            locked: ロック取得SQLの結果
            messages: 親プロセスから受け取るデータや受信時の例外を発生順に指定
            heartbeat: 死活確認の取得行または例外
            send_error: 指定時はすべての通知で発生させる例外

        Returns:
            終了コード、接続Mock、SQL実行と接続終了も記録する通信路Mock
        """
        connection = MagicMock()
        connection.__enter__.return_value = connection
        rows = [] if actual is None else [actual]
        connection.execute.return_value.fetchone.side_effect = [*rows, (locked,), heartbeat]
        channel = MagicMock()
        # 停止要求より前にセッションロックを解放していないか、通信と同じ履歴で確認する。
        channel.attach_mock(connection.execute, 'execute')
        channel.attach_mock(connection.__exit__, 'release')
        channel.recv.side_effect = messages
        channel.send.side_effect = send_error
        expected = None if actual is None else ('presswatch_fetch_writer', 'postgres')
        with (
            patch.dict(os.environ, {
                'DATABASE_URL': 'postgresql://writer:example@db.invalid/postgres',
                'PGSSLROOTCERT': '/unused/ca.crt',
                'PRESSWATCH_LOCK_FD': '10',
            }, clear=True),
            patch('psycopg.connect', return_value=connection) as connect,
            patch.object(_job_lock.socket, 'socket', return_value=channel) as open_channel,
            redirect_stdout(io.StringIO()) as stdout,
            redirect_stderr(io.StringIO()) as stderr,
        ):
            code = _job_lock.lock_worker(expected)
        self.assertEqual((stdout.getvalue(), stderr.getvalue()), ('', ''))
        open_channel.assert_called_once_with(fileno=10)
        channel.settimeout.assert_called_once_with(5)
        connect.assert_called_once_with(
            host='db.invalid', port=5432, dbname='postgres', user='writer', password='example',
            sslmode='verify-full', sslrootcert='/unused/ca.crt', connect_timeout=5,
            options='-c statement_timeout=5000 -c lock_timeout=5000', autocommit=True,
        )
        connection.__exit__.assert_called_once()
        channel.close.assert_called_once()
        return code, connection, channel

    def test_diagnostic_requires_both_expectations_before_starting(self) -> None:
        """診断の期待値不足や診断以外への指定を子起動前に拒否すること"""
        invalid_arguments = (
            ['--check-db-only'],
            ['--check-db-only', '--expected-db-user', 'writer'],
            [
                '--prepare-only', '--expected-db-user', 'writer',
                '--expected-db-name', 'postgres',
            ],
            ['--expected-db-user', 'writer', '--expected-db-name', 'postgres'],
        )
        for arguments in invalid_arguments:
            with self.subTest(arguments=arguments), patch('subprocess.Popen') as spawn:
                with (
                    redirect_stderr(io.StringIO()),
                    self.assertRaises(SystemExit) as error,
                ):
                    job.main(arguments)
                self.assertEqual(error.exception.code, 2)
                spawn.assert_not_called()

    def test_explicit_identity_reaches_supervisor_and_internal_worker(self) -> None:
        """引数で指定したロール名とDB名を実行管理処理とロック保持処理に渡すこと"""
        expected = ('presswatch_fetch_writer', 'postgres')
        with (
            patch.object(job, 'connection_environment', return_value={}),
            patch.object(job, 'certificate_environment'),
            patch.dict(os.environ, {'PGSSLROOTCERT': '/unused/ca.crt'}),
            patch.object(
                job, 'supervise_processes', return_value=('database_checked', 0),
            ) as supervise,
            redirect_stderr(io.StringIO()) as output,
        ):
            code = job.main([
                '--check-db-only',
                '--expected-db-user', expected[0],
                '--expected-db-name', expected[1],
            ])
        self.assertEqual(code, 0)
        supervise.assert_called_once()
        self.assertEqual(supervise.call_args.kwargs['lock_command'], [
            sys.executable, '-m', 'press_watch_api.commands.run_fetch_job', '--lock-worker', *expected,
        ])
        self.assertTrue(supervise.call_args.kwargs['check_only'])
        self.assertEqual(output.getvalue(), 'job reason=database_checked exit_code=0\n')
        with patch.object(job, 'lock_worker', return_value=1) as worker:
            self.assertEqual(job.main(['--lock-worker', *expected]), 1)
        worker.assert_called_once_with(expected)


class SupervisorContractTest(unittest.TestCase):
    """模擬プロセスでOS共通の起動条件と終了報告を検証"""

    def test_default_lock_command_for_fetch_and_database_check(self) -> None:
        """通常取得とDB診断の起動引数を照合し、ロック保持プロセスの起動失敗時は取得しないこと"""
        prefix = [sys.executable, '-m', 'press_watch_api.commands.run_fetch_job', '--lock-worker']
        for identity, expected in (
            (None, prefix),
            (('writer', 'example'), [*prefix, 'writer', 'example']),
        ):
            with (
                self.subTest(identity=identity),
                patch('subprocess.Popen', side_effect=OSError) as spawn,
                redirect_stderr(io.StringIO()) as stderr,
            ):
                code = job.supervise(
                    ['unused-fetch-command'], {},
                    check_only=identity is not None, expected_identity=identity,
                )
                spawn.assert_called_once()
                self.assertEqual(spawn.call_args.args[0], expected)
                self.assertEqual(code, 1)
                self.assertEqual(
                    stderr.getvalue(), 'job reason=supervisor_failed_save_state_unknown exit_code=1\n',
                )

    def test_group_check_after_reaping(self) -> None:
        """回収できる子を順に回収し、PIDが0でも子がいなくてもグループの存続を確認すること"""
        worker = MagicMock(pid=123, returncode=0)
        for stop in ((0, 0), ChildProcessError):
            results = [(124, 0), (125, 0), stop]
            with (
                self.subTest(stop=stop),
                patch.object(os, 'waitpid', side_effect=results) as waitpid,
                patch.object(os, 'killpg') as killpg,
            ):
                events = MagicMock()
                events.attach_mock(waitpid, 'waitpid')
                events.attach_mock(killpg, 'killpg')
                self.assertTrue(_job_supervisor._group_alive(worker))
                self.assertEqual(
                    events.mock_calls,
                    [call.waitpid(-123, os.WNOHANG)] * 3
                    + [call.killpg(123, 0)],
                )

    def test_report_follows_lock_cleanup(self) -> None:
        """解放要求の送信失敗時も終了を待ち、取得失敗を優先して結果を一度だけ報告すること"""
        exit_cases = (
            (0, 0, None, 0, 'completed'),
            (1, 0, None, 1, 'acquisition_failed_save_state_unknown'),
            (0, 1, None, 1, 'lock_cleanup_failed_save_state_unknown'),
            (0, 0, OSError, 0, 'completed'),
            (1, 1, None, 1, 'acquisition_failed_save_state_unknown'),
        )
        for status, release, send_error, expected, reason in exit_cases:
            parent, child = MagicMock(), MagicMock()
            parent.recv.return_value = b'locked'
            parent.send.side_effect = send_error
            child.fileno.return_value = 10
            lock = MagicMock(returncode=None)
            lock.poll.return_value = None

            def wait_for_release(*, timeout: float) -> int:
                """終了を待った時点でロック保持プロセスの終了コードを確定

                Args:
                    timeout: 解放を待てる秒数

                Returns:
                    模擬した解放処理の終了コード
                """
                lock.returncode = release
                return release

            lock.wait.side_effect = wait_for_release
            worker = MagicMock(returncode=status)
            worker.poll.return_value = status
            events = MagicMock()
            events.attach_mock(parent.send, 'send')
            events.attach_mock(lock.wait, 'wait')
            with (
                self.subTest(
                    status=status, release=release, send_error=send_error,
                ),
                patch.object(_job_supervisor.socket, 'socketpair', return_value=(parent, child)),
                patch('subprocess.Popen', side_effect=[lock, worker]) as spawn,
                patch.object(_job_supervisor, '_signal_group'),
                # 猶予を0秒にし、強制終了後の再確認で最後の子孫が消える状況を作る。
                patch.object(_job_supervisor, '_group_alive', side_effect=[True, True, False]) as alive,
                redirect_stderr(io.StringIO()) as stderr,
                patch.object(job, '_report', wraps=job._report) as report,
            ):
                events.attach_mock(alive, 'alive')
                events.attach_mock(report, 'report')
                code = job.supervise(['fetch'], {'PRESSWATCH_LOCK_FD': 'stale'}, grace=0)
                self.assertEqual(spawn.call_count, 2)
                lock_options = spawn.call_args_list[0].kwargs
                self.assertEqual(lock_options['pass_fds'], (10,))
                self.assertEqual(lock_options['env']['PRESSWATCH_LOCK_FD'], '10')
                self.assertNotIn('PRESSWATCH_LOCK_FD', spawn.call_args.kwargs['env'])
                self.assertEqual(
                    events.mock_calls,
                    [
                        call.alive(worker), call.alive(worker), call.alive(worker),
                        call.send(b'stop'), call.wait(timeout=ANY), call.report(reason, expected),
                    ],
                )
                self.assertEqual(code, expected)
                self.assertEqual(stderr.getvalue(), f'job reason={reason} exit_code={expected}\n')


@unittest.skipUnless(sys.platform == 'linux', 'プロセス群とsubreaperは本番と同じLinuxで検証')
class SupervisorTest(unittest.TestCase):
    """DBロックの動作を模擬して、定期取得管理コマンドによる取得プロセスの起動と停止を検証"""

    def test_normal_completion_and_lock_conflict(self) -> None:
        """取得成功を返し、競合時は取得プロセスを起動しないこと"""
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / 'started'
            command = [*WORKER_COMMAND, 'mark-started', str(marker)]
            with redirect_stderr(io.StringIO()):
                code = job.supervise(
                    command,
                    CLI_ENV,
                    lock_command=LOCK_COMMAND,
                    grace=.1,
                )
            self.assertEqual(code, 0)
            self.assertTrue(marker.exists())
            marker.unlink()
            with redirect_stderr(io.StringIO()):
                code = job.supervise(
                    command,
                    CLI_ENV,
                    lock_command=[*WORKER_COMMAND, 'lock-conflict'],
                    grace=.1,
                )
            self.assertEqual(code, 3)
            self.assertFalse(marker.exists())

    def test_timeout_and_unresponsive_lock_are_bounded(self) -> None:
        """取得開始後の時間切れとロック保持プロセスから応答がない場合を区別し、取得を停止すること"""
        timeout_cases = ((.4, 10, 124, 'timeout'), (10, .4, 1, 'lock_unresponsive'))
        for timeout, heartbeat, expected, reason in timeout_cases:
            with (
                self.subTest(reason=reason),
                tempfile.TemporaryDirectory() as directory,
                redirect_stderr(io.StringIO()) as stderr,
            ):
                started = time.monotonic()
                code = job.supervise(
                    [*WORKER_COMMAND, 'wait-for-stop', directory],
                    CLI_ENV,
                    lock_command=LOCK_COMMAND,
                    timeout=timeout,
                    heartbeat_timeout=heartbeat,
                    grace=.1,
                )
                self.assertEqual(code, expected)
                self.assertIn(f'job reason={reason} exit_code={expected}\n', stderr.getvalue())
                self.assertTrue((Path(directory) / 'started').exists(), '取得プロセスが起動していません')
                self.assertLess(time.monotonic() - started, 3)

    def test_sigterm_stops_the_worker_before_releasing_lock(self) -> None:
        """SIGTERMによる停止時に、ロック保持プロセスが解放要求を受け取った時点で取得処理の停止が記録されていること"""
        with tempfile.TemporaryDirectory() as directory:
            started = Path(directory) / 'started'
            released = Path(directory) / 'released'
            process = subprocess.Popen(
                [*JOB_COMMAND, 'supervise-stop-order', directory],
                env=CLI_ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            try:
                deadline = time.monotonic() + 5
                while not started.exists() and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertTrue(started.exists())
                process.send_signal(signal.SIGTERM)
                self.assertEqual(process.wait(timeout=5), 143)
                self.assertEqual(released.read_text(), 'True')
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()

    def test_closed_supervisor_stdout_keeps_commit_diagnostic_separate(self) -> None:
        """stdoutがなくても保存済みであることをstderrに報告し、結果JSONは混入しないこと"""
        result = subprocess.run(
            [*JOB_COMMAND, 'supervise-save'],
            env=CLI_ENV,
            preexec_fn=lambda: os.close(1),
            stderr=subprocess.PIPE, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('database commit succeeded but result output failed', result.stderr)
        self.assertNotIn(RESULT_MARKER, result.stderr)

    def test_inherited_diagnostic_pipe_does_not_block_timeout(self) -> None:
        """取得プロセスが継承したパイプを満杯にしても、期限になると定期取得管理コマンドが取得プロセスを回収すること"""
        with subprocess.Popen(
            [*JOB_COMMAND, 'supervise-full-pipe'],
            env=CLI_ENV,
            stderr=subprocess.PIPE,
        ) as process:
            try:
                self.assertEqual(process.wait(timeout=8), 124)
                fd = process.stderr.fileno()
                capacity = fcntl.fcntl(fd, fcntl.F_GETPIPE_SZ)
                os.set_blocking(fd, False)
                output = process.stderr.read(capacity)
                self.assertEqual(output.count(b'x'), capacity)
                self.assertEqual(os.read(fd, 1), b'')
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()

    def test_supervisor_diagnostic_with_full_stderr_does_not_block_exit(self) -> None:
        """定期取得管理コマンドのstderrが満杯でも終了時のフラッシュ待ちを起こさないこと"""
        with full_pipe() as stderr:
            os.set_blocking(stderr, True)
            result = subprocess.run(
                [*JOB_COMMAND, 'report-timeout'],
                env=CLI_ENV, stderr=stderr, timeout=5,
            )
        self.assertEqual(result.returncode, 0)

    def test_forced_lock_cleanup_is_not_reported_as_success(self) -> None:
        """ロック保持プロセスが終了しない場合は強制終了し、ジョブの失敗を報告すること"""
        with redirect_stderr(io.StringIO()) as stderr:
            code = job.supervise(
                [sys.executable, '-c', 'pass'],
                CLI_ENV,
                lock_command=[*WORKER_COMMAND, 'stall-lock-release'],
                grace=.1,
            )
        self.assertEqual(code, 1)
        self.assertIn(
            'job reason=lock_cleanup_forced_save_state_unknown exit_code=1',
            stderr.getvalue(),
        )

    def test_timeout_reaps_child_and_grandchild_ignoring_sigterm(self) -> None:
        """SIGTERMを無視する取得プロセスとその子プロセスを、ロックの解放要求前に回収すること"""
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / 'worker-pids'
            parent, child = socket.socketpair(type=socket.SOCK_DGRAM)
            channel = MagicMock(wraps=parent)
            reaped_at_release: set[int] = set()

            def send(message: bytes) -> int:
                """解放要求を送る時点で、回収済みと確認できたPIDを記録

                Args:
                    message: ロック保持プロセスへの通知

                Returns:
                    送信したバイト数
                """
                if message == b'stop' and marker.exists():
                    for pid in map(int, marker.read_text().split()):
                        try:
                            os.kill(pid, 0)
                        except ProcessLookupError:
                            reaped_at_release.add(pid)
                return parent.send(message)

            channel.send.side_effect = send
            with (
                patch.object(_job_supervisor.socket, 'socketpair', return_value=(channel, child)),
                redirect_stderr(io.StringIO()),
            ):
                code = job.supervise(
                    [*WORKER_COMMAND, 'ignore-sigterm-with-child', str(marker)],
                    CLI_ENV,
                    lock_command=LOCK_COMMAND,
                    timeout=.5,
                    grace=.1,
                )
            self.assertEqual(code, 124)
            channel.send.assert_called_once_with(b'stop')
            self.assertEqual(
                len(reaped_at_release), 2,
                'ロックの解放を要求する前に両プロセスの回収を確認できませんでした',
            )

    def test_signal_during_lock_cleanup_is_not_reported_as_success(self) -> None:
        """取得完了後のロック解放中に受けたSIGTERMも中断として返すこと"""
        with redirect_stderr(io.StringIO()):
            code = job.supervise(
                [sys.executable, '-c', 'pass'],
                CLI_ENV,
                lock_command=[*WORKER_COMMAND, 'interrupt-lock-release'],
            )
        self.assertEqual(code, 143)

    def test_normal_heartbeat_finishes_before_lock_release(self) -> None:
        """ロック保持プロセスの次の応答を待つ間に取得が完了しても正常終了すること"""
        with redirect_stderr(io.StringIO()):
            code = job.supervise(
                [sys.executable, '-c', 'import time\ntime.sleep(0.25)'],
                CLI_ENV,
                lock_command=[*WORKER_COMMAND, 'lock-with-heartbeat'],
                grace=1.5,
            )
        self.assertEqual(code, 0)

    def test_heartbeat_extends_response_deadline(self) -> None:
        """ロック保持プロセスからの応答で期限が延び、取得を継続できること"""
        with redirect_stderr(io.StringIO()) as stderr:
            code = job.supervise(
                [sys.executable, '-c', 'import time\ntime.sleep(1.6)'],
                CLI_ENV,
                lock_command=[*WORKER_COMMAND, 'lock-with-heartbeat'],
                heartbeat_timeout=1.2,
                timeout=4,
            )
        self.assertEqual(code, 0, stderr.getvalue())
        self.assertIn('job reason=completed exit_code=0', stderr.getvalue())
