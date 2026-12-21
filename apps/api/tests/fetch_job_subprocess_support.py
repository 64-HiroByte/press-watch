"""子プロセスの動作を模擬して定期取得管理コマンドを実行"""

from contextlib import contextmanager
import os
from pathlib import Path
import runpy
import subprocess
import sys
from unittest.mock import patch
import warnings

from press_watch_api import db_tls


WORKER_SUPPORT = Path(__file__).with_name('fetch_job_worker_subprocess_support.py')
WORKER_COMMAND = [sys.executable, '-B', str(WORKER_SUPPORT)]


def run_job_with_mock_workers(*, check_only: bool) -> None:
    """ロック保持と記事取得・保存コマンドの設定エラーを模擬して定期取得管理コマンドを実行

    Args:
        check_only: ロック確認だけを行う場合はTrue

    Raises:
        SystemExit: 定期取得管理コマンドの終了コード
    """
    certificate_environment = db_tls.certificate_environment
    popen = subprocess.Popen

    @contextmanager
    def certificate_with_warning():
        """記事取得時だけ定期取得管理コマンドで警告を出してからCA証明書を準備

        Yields:
            テスト用のCA証明書を利用できる期間
        """
        if not check_only:
            warnings.warn('synthetic supervisor warning')
        with certificate_environment():
            yield

    def start_mock_worker(command, **kwargs):
        """実際の継承設定でDBを使わない子プロセスを起動

        Args:
            command: 定期取得管理コマンドが指定したロック保持プロセスまたは取得プロセスの起動コマンド
            **kwargs: 入出力や環境の継承設定

        Returns:
            起動した子プロセス
        """
        if '--lock-worker' in command:
            script, scenario = WORKER_SUPPORT, 'hold-lock'
        else:
            script = Path(__file__).with_name('fetch_cli_subprocess_support.py')
            scenario = 'emit-diagnostics'
        return popen([sys.executable, '-B', script, scenario], **kwargs)

    sys.argv[1:] = (
        ['--check-db-only', '--expected-db-user', 'writer', '--expected-db-name', 'example']
        if check_only else []
    )
    with (
        patch.object(db_tls, 'certificate_environment', certificate_with_warning),
        patch.object(subprocess, 'Popen', start_mock_worker),
    ):
        runpy.run_module('press_watch_api.commands.run_fetch_job', run_name='__main__', alter_sys=True)


def run_supervisor(
    worker_command: list[str],
    *,
    timeout: float,
    grace: float,
    lock_arguments: tuple[str, ...] = (),
) -> int:
    """ロック保持を模擬し、定期取得管理コマンドからstdoutとstderrを継承する取得プロセスを起動

    Args:
        worker_command: 取得プロセスのコマンド
        timeout: 定期取得管理コマンドの実行期限（秒）
        grace: 停止の猶予（秒）
        lock_arguments: ロック保持を模擬する子プロセスに渡す追加引数

    Returns:
        実行管理処理の終了コード
    """
    from press_watch_api.commands import run_fetch_job as job
    return job.supervise(
        worker_command, dict(os.environ),
        lock_command=[*WORKER_COMMAND, 'hold-lock', *lock_arguments],
        timeout=timeout, grace=grace,
    )


if __name__ == '__main__':
    scenario, *arguments = sys.argv[1:]
    if scenario in {'job-with-warning', 'check-with-mock-lock'}:
        run_job_with_mock_workers(check_only=scenario == 'check-with-mock-lock')
    elif scenario == 'report-timeout':
        from press_watch_api.commands.run_fetch_job import _report

        _report('timeout', 124)
    elif scenario == 'supervise-save':
        fetch_support = Path(__file__).with_name('fetch_cli_subprocess_support.py')
        raise SystemExit(run_supervisor(
            [sys.executable, '-B', str(fetch_support), 'save-result'], timeout=5, grace=1,
        ))
    elif scenario == 'supervise-full-pipe':
        raise SystemExit(run_supervisor([*WORKER_COMMAND, 'fill-stderr'], timeout=2, grace=.2))
    elif scenario == 'supervise-stop-order':
        directory, = arguments
        raise SystemExit(run_supervisor(
            [*WORKER_COMMAND, 'wait-for-stop', directory], timeout=10, grace=.5,
            lock_arguments=(directory,),
        ))
    else:
        raise ValueError(f'unknown test scenario: {scenario}')
