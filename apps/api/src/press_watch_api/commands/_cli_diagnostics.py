"""取得・保存CLIと監督CLIで共有する診断先と引数エラー出力"""

import argparse
from contextlib import contextmanager
import fcntl
import io
import os
import sys
from typing import TextIO


FIRST_PRIVATE_FD = 3
STDERR_FD = 2
INVALID_ARGUMENTS = "invalid arguments. See --help."


class _DiagnosticStream:
    """確保済みのFDに、パイプの空きを待機せず診断を書き込むストリーム"""

    def __init__(self, fd: int) -> None:
        """呼び出し元が確保・解放する診断用FDを保持

        Args:
            fd: 診断の書込み先
        """
        self._fd = fd

    def fileno(self) -> int:
        """監督が子へ引き渡す診断先のFDを返す

        Returns:
            診断の書込み先のFD
        """
        return self._fd

    def write(self, message: str) -> int:
        """診断をバッファにためずに書き込む

        Args:
            message: CLIが組み立てた診断

        Returns:
            書き込んだ文字数

        Raises:
            OSError: 書込みやFD操作が失敗、または一部しか書けなかった場合
        """
        write_nonblocking(self._fd, message)
        return len(message)

    def flush(self) -> None:
        """書込みごとに出力するためflushは不要"""


def replace_with_devnull(fd: int) -> None:
    """指定したFDを破棄先へ切り替え

    Args:
        fd: 差し替える標準ストリームのFD
    """
    sink = os.open(os.devnull, os.O_WRONLY)
    if sink != fd:
        try:
            os.dup2(sink, fd)
        finally:
            os.close(sink)


@contextmanager
def process_diagnostics():
    """プロセス入口で既存stderrを確保し、通常stderrを終了まで遮断

    Yields:
        空きを待たずに書き込むアプリの診断先。元のstderrが欠落している場合はNone
    """
    try:
        fd = fcntl.fcntl(STDERR_FD, fcntl.F_DUPFD_CLOEXEC, FIRST_PRIVATE_FD)
    except OSError:
        fd = None
    try:
        replace_with_devnull(STDERR_FD)
        yield None if fd is None else _DiagnosticStream(fd)
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass


def write_text(output, message: str) -> None:
    """全文を書いてflushし、標準stdoutの失敗時は終了時の再flushを破棄

    Args:
        output: 結果、ヘルプ、または診断を書き込むストリーム
        message: 出力する全文

    Raises:
        OSError: 書込み・flushが失敗、または一部しか書けなかった場合
        AttributeError: 出力ストリームが欠落している場合
        ValueError: ストリームがすでに閉じている場合
    """
    try:
        if isinstance(output, io.TextIOWrapper) and isinstance(output.buffer, io.RawIOBase):
            # バッファなしのTextIOWrapper.writeは下層の部分書込みを通知しない。
            data = message.encode(output.encoding, output.errors)
            if output.buffer.write(data) != len(data):
                raise BlockingIOError('incomplete CLI output')
        elif output.write(message) != len(message):
            raise BlockingIOError('incomplete CLI output')
        output.flush()
    except (OSError, ValueError, AttributeError):
        if output is not None and output is sys.__stdout__:
            try:
                replace_with_devnull(output.fileno())
            except (OSError, ValueError):
                pass
        raise


def write_error_line(output: TextIO | _DiagnosticStream | None, message: str) -> None:
    """固定診断の出力を試みる

    Args:
        output: 診断先。Noneの場合は診断を破棄
        message: 出力用に組み立てた安全な診断
    """
    try:
        if output is not None:
            write_text(output, f'{message}\n')
    except (OSError, ValueError, AttributeError):
        pass


def write_nonblocking(fd: int, message: str) -> None:
    """診断の書込み時にパイプの空きを待たず、元のFDフラグを復元

    Args:
        fd: 診断先のFD
        message: 出力する固定診断

    Raises:
        OSError: FD操作や書込みに失敗、または一部しか書けなかった場合
    """
    data = message.encode('utf-8')
    flags = fcntl.fcntl(fd, fcntl.F_GETFL)
    try:
        fcntl.fcntl(fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
        if os.write(fd, data) != len(data):
            raise BlockingIOError('incomplete CLI output')
    finally:
        fcntl.fcntl(fd, fcntl.F_SETFL, flags)


class DiagnosticParser(argparse.ArgumentParser):
    """入力を転載しない引数解析と、明示した診断先への出力"""

    def __init__(self, diagnostics: TextIO | _DiagnosticStream | None, **kwargs):
        """CLIで使用する診断先とargparseの構築条件を設定

        Args:
            diagnostics: 引数診断先。Noneの場合は出力失敗として扱う
            **kwargs: ArgumentParserの構築オプション
        """
        super().__init__(**kwargs)
        self.diagnostics = diagnostics

    def _print_message(self, message, file=None):
        """ヘルプを出力し、書込み失敗を終了コード1で通知

        Args:
            message: argparseが生成したヘルプ
            file: 指定がない場合はstdout
        """
        self._write(message, sys.stdout if file is None else file)

    def _write(self, message, output):
        """指定先へ書いてflushし、失敗時は終了コード1を通知

        Args:
            message: 公開ヘルプまたは固定診断
            output: 書込み先
        """
        try:
            write_text(output, message)
        except (OSError, ValueError, AttributeError):
            raise SystemExit(1) from None

    def error(self, message):
        """argparseの自由文を固定の引数エラーへ置き換え

        Args:
            message: 入力値を含みうるargparse内部の理由
        """
        self.reject(INVALID_ARGUMENTS)

    def reject(self, reason: str):
        """コードが指定した固定理由を出力して引数を拒否

        Args:
            reason: CLIが定義する固定理由
        """
        self._write(f'{self.format_usage()}error: {reason}\n', self.diagnostics)
        raise SystemExit(2)
