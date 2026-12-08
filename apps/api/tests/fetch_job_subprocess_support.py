"""監督CLIの入出力とプロセス終了順序を検証する子プロセス用コード"""

import os
from pathlib import Path
import signal
import socket
import sys


def hold_lock(record_directory: Path | None = None) -> int:
    """ロック取得を通知し、解放時点の取得プロセスの終了状態を記録

    Args:
        record_directory: 停止・解放順序の記録先。Noneの場合は順序を記録しない

    Returns:
        ロック解放を受け取った場合は0、その他は1
    """
    with socket.socket(fileno=int(os.environ['PRESSWATCH_LOCK_FD'])) as channel:
        channel.send(b'locked')
        if channel.recv(100) != b'stop':
            return 1
        if record_directory is not None:
            stopped = (record_directory / 'stopped').exists()
            (record_directory / 'released').write_text(str(stopped))
    return 0


def wait_for_stop(directory: Path) -> None:
    """取得プロセスの開始とSIGTERMによる終了をファイルへ記録

    Args:
        directory: 開始・終了状態の記録先
    """
    def stop(_number, _frame) -> None:
        """停止状態を記録して終了

        Args:
            _number: 受信したシグナル番号
            _frame: シグナル受信時のフレーム
        """
        (directory / 'stopped').touch()
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    (directory / 'started').touch()
    while True:
        signal.pause()


def fill_stderr() -> None:
    """読まれないパイプが満杯になるまで通常stderrへ書き込む"""
    while True:
        os.write(2, b'x' * 65536)


def run_supervisor(
    worker_command: list[str],
    *,
    timeout: float,
    grace: float,
    lock_arguments: tuple[str, ...] = (),
) -> int:
    """模擬ロックと取得プロセスを使い、監督の診断先を継承

    Args:
        worker_command: 取得プロセスのコマンド
        timeout: 監督の実行期限（秒）
        grace: 停止の猶予（秒）
        lock_arguments: 模擬ロックプロセスへ渡す追加引数

    Returns:
        監督処理の終了コード
    """
    from press_watch_api.commands import run_fetch_job as job
    from press_watch_api.commands._cli_diagnostics import process_diagnostics

    with process_diagnostics() as diagnostics:
        return job.supervise(
            worker_command, dict(os.environ),
            lock_command=[sys.executable, '-B', __file__, 'hold-lock', *lock_arguments],
            diagnostic_fd=diagnostics.fileno(), timeout=timeout, grace=grace,
        )


if __name__ == '__main__':
    scenario, *arguments = sys.argv[1:]
    command = [sys.executable, '-B', __file__]
    if scenario == 'hold-lock':
        raise SystemExit(hold_lock(Path(arguments[0]) if arguments else None))
    if scenario == 'wait-for-stop':
        wait_for_stop(Path(arguments[0]))
    elif scenario == 'fill-stderr':
        fill_stderr()
    elif scenario == 'report-timeout':
        from press_watch_api.commands.run_fetch_job import _report

        _report('timeout', 124)
    elif scenario == 'supervise-save':
        fetch_support = Path(__file__).with_name('fetch_cli_subprocess_support.py')
        raise SystemExit(run_supervisor(
            [sys.executable, '-B', str(fetch_support), 'save-result'], timeout=5, grace=1,
        ))
    elif scenario == 'supervise-full-pipe':
        raise SystemExit(run_supervisor([*command, 'fill-stderr'], timeout=2, grace=.2))
    elif scenario == 'supervise-stop-order':
        directory, = arguments
        raise SystemExit(run_supervisor(
            [*command, 'wait-for-stop', directory], timeout=10, grace=.5,
            lock_arguments=(directory,),
        ))
    else:
        raise ValueError(f'unknown test scenario: {scenario}')
