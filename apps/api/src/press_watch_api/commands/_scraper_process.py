"""scraperの子プロセスの起動と結果・診断の回収"""

from contextlib import ExitStack
import fcntl
import os
from pathlib import Path
import subprocess
import threading

from ._cli_diagnostics import FIRST_PRIVATE_FD, write_text


PROCESS_TERMINATE_TIMEOUT_SECONDS = 5.0
SCRAPER_PROGRESS_OUTPUT_FAILED = "scraper progress output failed"
SCRAPER_STDOUT_READ_FAILED = "scraper stdout read failed"
SCRAPER_DIAGNOSTIC_READ_FAILED = "scraper diagnostic read failed"


def run_scraper_process(
    command: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    progress_output: object,
    forward_progress: bool,
    public_arguments_start: int | None = None,
) -> subprocess.CompletedProcess[str]:
    """scraperを子プロセスとして起動し、標準出力と診断用パイプを同時に読み取る

    Args:
        command: scraper CLIを実行するコマンド引数列
        cwd: scraperの作業ディレクトリ
        env: scraperへ渡す環境変数
        progress_output: 詳細表示時の進捗の転送先
        forward_progress: 進捗を実行中に転送するかどうか
        public_arguments_start: CLI引数の開始位置。Noneは末尾に内部引数を渡す

    Returns:
        終了コード、stdoutの結果、専用パイプで受け取った最後のエラーメッセージ

    Raises:
        OSError: パイプの準備や子プロセスの起動に失敗した場合
        RuntimeError: 取得結果や診断の読み取り、または進捗の転送に失敗した場合
    """

    with ExitStack() as stack:
        read_fd, write_fd = os.pipe()
        diagnostics = stack.enter_context(os.fdopen(read_fd, 'r', encoding='utf-8'))
        writer = stack.enter_context(os.fdopen(write_fd, 'wb'))
        if write_fd < FIRST_PRIVATE_FD:
            write_fd = fcntl.fcntl(write_fd, fcntl.F_DUPFD_CLOEXEC, FIRST_PRIVATE_FD)
            writer.close()
            writer = stack.enter_context(os.fdopen(write_fd, 'wb'))
        child_command = list(command)
        index = len(command) if public_arguments_start is None else public_arguments_start
        child_command.insert(index, f'--diagnostic-fd={write_fd}')
        process = subprocess.Popen(
            child_command,
            cwd=cwd,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            pass_fds=(write_fd,),
            bufsize=1,
        )
        writer.close()
        return _read_process(process, diagnostics, progress_output, forward_progress)


def _read_process(process, diagnostics, progress_output, forward_progress):
    """並行読取りと、失敗時の子プロセス回収

    Args:
        process: 起動したscraper
        diagnostics: 診断メッセージを受け取る専用パイプ
        progress_output: 進捗の転送先
        forward_progress: 進捗を実行中に転送するか

    Returns:
        終了コード、結果JSON、最後のエラーメッセージ

    Raises:
        RuntimeError: 標準出力を利用できない場合や、読み取りまたは進捗の転送に失敗した場合
    """
    if process.stdout is None:
        _stop_process(process)
        raise RuntimeError("scraper process pipes could not be opened")
    captured_stdout: list[str] = []
    last_error = ""
    stdout_errors: list[Exception] = []
    diagnostic_errors: list[tuple[str, Exception]] = []

    def read_stdout() -> None:
        """結果JSONを回収し、読取り失敗を呼び出し元へ伝達"""
        try:
            captured_stdout.append(process.stdout.read())
        except Exception as exc:
            stdout_errors.append(exc)

    def read_diagnostics() -> None:
        """診断メッセージを読み取り、進捗を逐次転送"""
        nonlocal last_error
        try:
            for raw_line in diagnostics:
                line = raw_line.rstrip("\n")
                if line.startswith("error: "):
                    last_error = line
                elif forward_progress:
                    try:
                        write_text(progress_output, f"{line}\n")
                    except Exception as exc:
                        diagnostic_errors.append((SCRAPER_PROGRESS_OUTPUT_FAILED, exc))
                        return
        except Exception as exc:
            diagnostic_errors.append((SCRAPER_DIAGNOSTIC_READ_FAILED, exc))

    readers: list[threading.Thread] = []
    process_error: BaseException | None = None
    returncode = 1
    try:
        for target, name in (
            (read_stdout, "scraper-stdout-reader"),
            (read_diagnostics, "scraper-diagnostic-reader"),
        ):
            reader = threading.Thread(target=target, name=name)
            readers.append(reader)
            reader.start()
        while True:
            if stdout_errors or diagnostic_errors:
                _stop_process(process)
                break
            try:
                returncode = process.wait(timeout=0.1)
                break
            except subprocess.TimeoutExpired:
                continue
    except BaseException as exc:
        process_error = exc
        _stop_process(process)
    finally:
        for reader in readers:
            if reader.ident is not None:
                reader.join()
        process.stdout.close()

    if diagnostic_errors:
        reason, cause = diagnostic_errors[0]
        raise RuntimeError(reason) from cause
    if stdout_errors:
        raise RuntimeError(SCRAPER_STDOUT_READ_FAILED) from stdout_errors[0]
    if process_error is not None:
        raise process_error

    stdout_text = "".join(captured_stdout)
    return subprocess.CompletedProcess(process.args, returncode, stdout_text, last_error)


def _stop_process(process: subprocess.Popen[str]) -> None:
    """子プロセスをterminateし、必要ならkillして回収

    Args:
        process: 終了・回収する子プロセス
    """

    # terminateやkillの直前に子が終了していても、waitで回収する。
    try:
        process.terminate()
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=PROCESS_TERMINATE_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        try:
            process.kill()
        except ProcessLookupError:
            pass
        process.wait()
