"""定期取得管理コマンドの停止・回収テストでロック保持と記事取得を模擬する子プロセス"""

import os
from pathlib import Path
import signal
import socket
import sys
import time


def hold_lock(scenario: str, record_directory: Path | None = None) -> int:
    """ソケットで定期取得管理コマンドと通信し、ロック保持プロセスの動作を模擬

    Args:
        scenario: 取得成功・競合・応答遅延・解放時の障害を選ぶ子プロセスの実行条件
        record_directory: 停止・解放順序の記録先。Noneの場合は順序を記録しない

    Returns:
        競合を通知した場合またはロック解放を受け取った場合は0、その他は1
    """
    descriptor = int(os.environ['PRESSWATCH_LOCK_FD'])
    if descriptor < 3:
        return 1
    with socket.socket(fileno=descriptor) as channel:
        if scenario == 'lock-conflict':
            channel.send(b'conflict')
            return 0
        channel.send(b'locked')
        if scenario == 'lock-with-heartbeat':
            interval = .6
            time.sleep(interval)
            channel.settimeout(interval)
            while True:
                channel.send(b'alive')
                try:
                    message = channel.recv(100)
                    break
                except TimeoutError:
                    continue
        else:
            message = channel.recv(100)
        if message != b'stop':
            return 1
        if scenario == 'stall-lock-release':
            signal.pause()
        elif scenario == 'interrupt-lock-release':
            os.kill(os.getppid(), signal.SIGTERM)
            time.sleep(.05)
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
    """標準エラー出力に書き続け、読み出されないパイプを満杯にする"""
    while True:
        os.write(2, b'x' * 65536)


def ignore_sigterm_with_child(marker: Path) -> None:
    """取得プロセスとその子プロセスでSIGTERMを無視し、両方のPIDを記録

    Args:
        marker: ロック解放時に回収を確認するPIDの記録先
    """
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    pid = os.fork()
    if pid:
        marker.write_text(f'{os.getpid()} {pid}')
    while True:
        signal.pause()


if __name__ == '__main__':
    scenario, *arguments = sys.argv[1:]
    if scenario in {
        'hold-lock', 'lock-conflict', 'lock-with-heartbeat',
        'stall-lock-release', 'interrupt-lock-release',
    }:
        raise SystemExit(hold_lock(scenario, Path(arguments[0]) if arguments else None))
    elif scenario == 'wait-for-stop':
        wait_for_stop(Path(arguments[0]))
    elif scenario == 'fill-stderr':
        fill_stderr()
    elif scenario == 'mark-started':
        Path(arguments[0]).touch()
    elif scenario == 'ignore-sigterm-with-child':
        ignore_sigterm_with_child(Path(arguments[0]))
    else:
        raise ValueError(f'unknown worker scenario: {scenario}')
