"""APIのscraper起動処理を、決められた出力を返す子プロセスで検証"""

import os
from pathlib import Path
import sys


OUTPUT_SIZE = 200_000
FINAL_ERROR = 'error: final error'
NATIVE_STDERR_MARKER = 'dummy-private-native'


def spawn_fake_process(process, diagnostics: bytes = b""):
    """子プロセスの診断出力を模擬し、実際のパイプで親プロセスに渡す

    Args:
        process: Popenの戻り値として使う、子プロセスを模擬したオブジェクト
        diagnostics: 診断用パイプに書き込むデータ

    Returns:
        Popenの差し替え用関数
    """
    def spawn(_command, *, pass_fds, **_options):
        """テスト用の診断メッセージを書き込み、子プロセスを表すオブジェクトを返す

        Args:
            _command: 子プロセスの実行引数
            pass_fds: 渡された診断用FD
            **_options: この模擬では使わない起動設定

        Returns:
            起動したものとして扱う模擬プロセス
        """
        process.args = _command
        os.write(pass_fds[0], diagnostics)
        return process

    return spawn


def emit_scraper_output(scenario: str, diagnostic_fd: int) -> int:
    """scraperの出力を模擬し、標準エラー出力と診断用パイプを使い分ける

    Args:
        scenario: 大量出力または診断出力の条件
        diagnostic_fd: 親プロセスから渡された診断用パイプの書き込み側のファイル記述子

    Returns:
        大量出力時は0、固定エラー出力時は1
    """
    if scenario == 'large-output':
        os.write(diagnostic_fd, b'p' * OUTPUT_SIZE + b'\n')
        sys.stdout.write('o' * OUTPUT_SIZE)
        return 0
    os.write(2, f'{NATIVE_STDERR_MARKER}\n'.encode())
    os.write(diagnostic_fd, f'progress\n{FINAL_ERROR}\n'.encode())
    return 1


def check_native_stderr() -> None:
    """実際の起動処理を使い、専用パイプから受け取った進捗とエラーを検査"""
    from press_watch_api.commands._scraper_process import run_scraper_process

    completed = run_scraper_process(
        [sys.executable, '-B', __file__, 'diagnostic-output'],
        cwd=Path.cwd(), env={}, progress_output=sys.stderr, forward_progress=True,
    )
    if (completed.returncode, completed.stdout, completed.stderr) != (1, '', FINAL_ERROR):
        raise AssertionError('unexpected scraper result')


if __name__ == '__main__':
    scenario = sys.argv[1]
    if scenario == 'check-native-stderr':
        check_native_stderr()
    else:
        raise SystemExit(emit_scraper_output(scenario, int(sys.argv[2].split('=', 1)[1])))
