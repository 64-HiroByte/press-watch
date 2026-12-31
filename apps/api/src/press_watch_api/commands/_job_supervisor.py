"""定期取得のロック通知、取得プロセスの監視と回収、ロック解放後の結果判定"""

from collections.abc import Mapping, Sequence
import ctypes
import os
import signal
import socket
import subprocess
import sys
import time

from ._job_lock import HEARTBEAT_SECONDS


PR_SET_CHILD_SUBREAPER = 36
RESPONSE_SECONDS = 5
RUN_SECONDS = 1800
GRACE_SECONDS = 15
HEARTBEAT_TIMEOUT = HEARTBEAT_SECONDS + RESPONSE_SECONDS
SUPERVISOR_FAILURE_REASON = 'supervisor_failed_save_state_unknown'


def _signal_group(process: subprocess.Popen, number: int) -> None:
    """取得プロセスと同じセッションのuv・scraperへシグナルを送信

    Args:
        process: 新規セッションで起動した取得プロセス
        number: 送るシグナル
    """
    try:
        os.killpg(process.pid, number)
    except ProcessLookupError:
        pass


def _group_alive(process: subprocess.Popen) -> bool:
    """終了した子プロセスを回収し、同じプロセスグループに残っているプロセスがあるか確認

    Args:
        process: 取得処理のプロセスグループのリーダー

    Returns:
        グループ内にプロセスが残っていればTrue
    """
    process.poll()
    if process.returncode is not None:
        # 親プロセスが引き取った子孫のうち、終了したものを1件ずつ回収する。
        while True:
            try:
                pid, _ = os.waitpid(-process.pid, os.WNOHANG)
            except ChildProcessError:
                # このグループには、親プロセスが終了を待つ子がもういない。
                break
            if pid == 0:
                # 子プロセスは残っているが、今すぐ回収できるものはない。
                break
    try:
        os.killpg(process.pid, 0)
        return True
    except ProcessLookupError:
        return False


def supervise_processes(
    command: Sequence[str],
    environment: Mapping[str, str],
    *,
    lock_command: Sequence[str],
    timeout: float = RUN_SECONDS,
    grace: float = GRACE_SECONDS,
    heartbeat_timeout: float = HEARTBEAT_TIMEOUT,
    check_only: bool = False,
) -> tuple[str, int]:
    """DBへの問い合わせやログ出力を待たずに、取得の期限とロックの保持状況を監視

    Args:
        command: 新しいセッションで実行する記事取得・保存コマンドとその引数
        environment: CAファイル指定を含む検証済み接続環境
        lock_command: 診断時の照合条件を含めたロック保持プロセスの起動コマンド
        timeout: 実行管理の開始からの実行時間上限
        grace: 取得処理のプロセスグループへの停止通知から強制終了までの猶予
        heartbeat_timeout: ロック保持プロセスからの最大無応答時間
        check_only: ロック取得・解放の確認だけを行うか

    Returns:
        後始末の成否を反映した終了理由と終了コードの組。結果の報告は呼び出し元が行う
    """
    started = time.monotonic()
    received_signal = 0

    def on_signal(number, _frame) -> None:
        """停止要求が重なっても後始末の順序を保つため、最初のシグナルだけを記録

        Args:
            number: OSから受けたシグナル
            _frame: Pythonのシグナル実行フレーム
        """
        nonlocal received_signal
        if not received_signal:
            received_signal = number

    shutdown_signals = (signal.SIGTERM, signal.SIGINT)
    previous = {
        number: signal.signal(number, on_signal)
        for number in shutdown_signals
    }
    if sys.platform == 'linux':
        # PID 1以外の起動でも、uvが先に終了した場合の子孫を回収する。
        if ctypes.CDLL(None, use_errno=True).prctl(
            PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0,
        ) != 0:
            for number, handler in previous.items():
                signal.signal(number, handler)
            return 'subreaper_failed', 1
    parent, child = socket.socketpair(type=socket.SOCK_DGRAM)
    parent.setblocking(False)
    worker = None
    lock_process = None
    code, reason = 1, 'failed'
    env = dict(environment)
    env['PRESSWATCH_LOCK_FD'] = str(child.fileno())
    try:
        lock_process = subprocess.Popen(
            lock_command,
            env=env,
            pass_fds=(child.fileno(),),
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        child.close()
        last_response = started
        while True:
            now = time.monotonic()
            if received_signal:
                code, reason = 128 + received_signal, 'interrupted'
                break
            if now - started >= timeout:
                code, reason = 124, 'timeout'
                break
            if now - last_response >= heartbeat_timeout:
                reason = 'lock_unresponsive'
                break
            try:
                message = parent.recv(100)
            except BlockingIOError:
                message = None
            except ConnectionResetError:
                reason = 'lock_lost'
                break
            lock_exited = lock_process.poll() is not None
            if lock_exited:
                # 終了直前の競合や失敗の通知を確認する。ロックを保持していないため取得は開始しない。
                try:
                    while message in (None, b'locked', b'alive'):
                        message = parent.recv(100)
                except (BlockingIOError, ConnectionResetError):
                    message = None
            if message == b'conflict':
                code, reason = 3, 'lock_conflict'
                break
            if message == b'failed':
                reason = 'lock_failed'
                break
            if lock_exited:
                reason = 'lock_lost'
                break
            if message in (b'locked', b'alive'):
                last_response = now
            if message == b'locked':
                if check_only:
                    code, reason = 0, 'database_checked'
                    break
                worker_env = dict(environment)
                worker_env.pop('PRESSWATCH_LOCK_FD', None)
                worker = subprocess.Popen(
                    command,
                    env=worker_env,
                    start_new_session=True,
                    stdin=subprocess.DEVNULL,
                )
            if worker is not None and worker.poll() is not None:
                code = 0 if worker.returncode == 0 else 1
                reason = (
                    'completed'
                    if code == 0
                    else 'acquisition_failed_save_state_unknown'
                )
                break
            time.sleep(.02)
    except Exception:
        code, reason = 1, SUPERVISOR_FAILURE_REASON
    finally:
        child.close()
        cleanup_deadline = time.monotonic() + grace
        if worker is not None:
            _signal_group(worker, signal.SIGTERM)
            until = cleanup_deadline
            while _group_alive(worker) and time.monotonic() < until:
                time.sleep(.02)
            _signal_group(worker, signal.SIGKILL)
            # 次のジョブと取得処理が重ならないよう、回収を終えるまで解放を要求しない。
            while _group_alive(worker):
                time.sleep(.02)
        if lock_process is not None:
            try:
                parent.send(b'stop')
            except OSError:
                # 送信の失敗だけではロック保持プロセスが終了したか分からない。
                pass
            # 後始末の失敗で、既に確定した取得失敗や中断の理由を上書きしない。
            try:
                remaining = cleanup_deadline - time.monotonic()
                release_timeout = max(0, min(RESPONSE_SECONDS + .2, remaining))
                lock_process.wait(timeout=release_timeout)
            except subprocess.TimeoutExpired:
                lock_process.kill()
                lock_process.wait()
                if code == 0:
                    code, reason = 1, 'lock_cleanup_forced_save_state_unknown'
            if lock_process.returncode != 0 and code == 0:
                code, reason = 1, 'lock_cleanup_failed_save_state_unknown'
        parent.close()
        for number, handler in previous.items():
            signal.signal(number, handler)
    if received_signal and code == 0:
        code, reason = 128 + received_signal, 'interrupted'
    return reason, code
