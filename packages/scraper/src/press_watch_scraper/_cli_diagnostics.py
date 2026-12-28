"""scraper CLIの引数診断と専用の診断ストリーム"""

import argparse
from contextlib import contextmanager
import io
import os
import sys
from typing import get_args
from urllib.error import HTTPError, URLError

from ._crawl_state_manifest import CrawlStateError
from ._failure_diagnostics import classify_failure
from ._url_validation import UrlValidationReason, _InvalidUrlError
from .env_press import (
    UNSAFE_REDIRECT_REASON,
    InvalidArchiveMonthUrlError,
    InvalidFetchUrlError,
    InvalidPressReleaseUrlError,
    RobotsCheckError,
)


_URL_REASONS = get_args(UrlValidationReason)
_CRAWL_REASONS = (
    'crawl state manifest version is unsupported',
    'crawl start URL does not match manifest',
    'crawl mode does not match manifest',
    'crawl month limit does not match manifest',
    'archive page plan does not match crawl state manifest',
    'crawl page cannot be reused. Use --refetch-invalid-pages',
    'crawl page requires --refetch-invalid-pages',
    'saved crawl page must not be a symlink',
    'crawl state directory must not be a symlink',
    'crawl state pages directory is invalid',
)


def describe_failure(exc: Exception) -> tuple[str, str]:
    """例外を分類し、表示を許可した情報だけで失敗理由を組み立てる

    Args:
        exc: 実行時の失敗

    Returns:
        例外の分類名と失敗理由
    """
    label, reason = classify_failure(exc)
    cause = exc.__cause__
    if getattr(exc, '_presswatch_progress_output_failed', False) is True:
        return label, 'progress output failed'
    if isinstance(exc, RobotsCheckError):
        for fixed_reason in ('robots check failed: disallowed', 'robots check failed: redirect rejected'):
            if exc.args == (fixed_reason,):
                return label, fixed_reason
        if exc.args == ('robots check failed: HTTP error',) and isinstance(cause, HTTPError):
            return label, _with_http_status('robots check failed: HTTP error', cause)
        if exc.args == ('robots check failed: fetch failed',):
            if getattr(cause, '_presswatch_progress_output_failed', False) is True:
                return label, 'progress output failed'
            if isinstance(cause, (URLError, OSError)):
                return label, 'robots check failed: fetch failed'
        if exc.args in (
            ('robots check failed: invalid response',),
            ('robots check failed: unexpected response',),
            ('robots check failed: incomplete body',),
            ('robots check failed: body too large',),
        ):
            return label, 'robots check failed: invalid response'
    if isinstance(exc, HTTPError):
        if isinstance(cause, _InvalidUrlError) and cause.reason in _URL_REASONS:
            return label, f'{UNSAFE_REDIRECT_REASON} validation={cause.reason}'
        return label, _with_http_status(reason, exc)
    if isinstance(exc, CrawlStateError):
        for fixed_reason in _CRAWL_REASONS:
            if exc.args == (fixed_reason,):
                return label, fixed_reason
    if (
        isinstance(exc, (
            CrawlStateError, InvalidFetchUrlError,
            InvalidArchiveMonthUrlError, InvalidPressReleaseUrlError,
        ))
        and isinstance(cause, _InvalidUrlError)
        and cause.reason in _URL_REASONS
    ):
        return label, f'{reason} validation={cause.reason}'
    return label, reason


def _with_http_status(reason: str, exc: HTTPError) -> str:
    """HTTPの数値ステータスだけを診断へ追加

    Args:
        reason: CLIが選んだエラーの理由
        exc: ステータスを持つHTTP例外

    Returns:
        HTTPステータスが有効ならその値を添えた理由、範囲外なら理由のみ
    """
    code = exc.code
    if type(code) is int and 100 <= code <= 599:
        return f'{reason} status={code}'
    return reason


class DiscardStream:
    """OSのstderrを占有せず、Pythonの警告・例外出力を破棄"""

    def write(self, message: str) -> int:
        """書込みを破棄

        Args:
            message: Pythonが出力しようとした文字列

        Returns:
            消費した文字数
        """
        return len(message)

    def flush(self) -> None:
        """保持データのないストリームのflush"""


@contextmanager
def diagnostic_stream(arguments, standard_error):
    """内部引数を外し、公開引数の解析前に診断先を確保

    Args:
        arguments: CLI引数の一覧
        standard_error: 直接実行時の元のstderr

    Yields:
        公開引数と、診断メッセージの出力先
    """
    if not arguments or not arguments[0].startswith('--diagnostic-fd='):
        yield arguments, standard_error
        return
    try:
        fd = int(arguments[0].partition('=')[2])
        if fd < 3:
            raise ValueError
        os.set_inheritable(fd, False)
        raw = os.fdopen(fd, 'wb', buffering=0)
    except (ValueError, OSError, OverflowError):
        raise SystemExit(1) from None
    with io.TextIOWrapper(raw, encoding='utf-8', write_through=True) as output:
        yield arguments[1:], output


def replace_with_devnull(fd: int) -> None:
    """指定したファイル記述子の出力を破棄するように切り替え

    Args:
        fd: 差し替える標準ストリームのファイル記述子
    """
    sink = os.open(os.devnull, os.O_WRONLY)
    if sink != fd:
        try:
            os.dup2(sink, fd)
        finally:
            os.close(sink)


def write_text(output, message: str) -> None:
    """全文を書き込んでバッファをフラッシュし、標準出力への書き込みに失敗した場合は終了時の再出力を防ぐ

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


def write_diagnostic(output, message: str) -> None:
    """明示した診断先へ書き込み、出力失敗を終了コード1に変換

    Args:
        output: 診断の出力先
        message: CLIが組み立てた診断メッセージまたはヘルプ
    """
    try:
        write_text(output, message)
    except (AttributeError, OSError, ValueError):
        raise SystemExit(1) from None


class DiagnosticParser(argparse.ArgumentParser):
    """入力を転載せず、明示した診断先へ引数エラーを出力"""

    def __init__(self, diagnostics, **kwargs):
        """引数診断の出力先とパーサーの構築条件を設定

        Args:
            diagnostics: 引数診断の出力先
            **kwargs: ArgumentParserの構築オプション
        """
        super().__init__(**kwargs)
        self.diagnostics = diagnostics

    def _print_message(self, message, file=None):
        """公開ヘルプを出力

        Args:
            message: argparseが生成したヘルプ
            file: 指定がない場合はstdout
        """
        write_diagnostic(sys.stdout if file is None else file, message)

    def error(self, message):
        """argparseの自由文を固定の拒否理由へ置き換え

        Args:
            message: 入力値を含みうるargparse内部の理由
        """
        self.reject('invalid arguments. See --help.')

    def reject(self, reason: str):
        """あらかじめ定めた理由を表示して引数を拒否

        Args:
            reason: CLIが定義する固定の拒否理由
        """
        write_diagnostic(self.diagnostics, f'{self.format_usage()}error: {reason}\n')
        raise SystemExit(2)
