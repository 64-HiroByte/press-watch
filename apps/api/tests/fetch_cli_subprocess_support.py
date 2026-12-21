"""記事取得・保存コマンドの実際の入口を依存の差し替え付きで実行"""

from contextlib import ExitStack, contextmanager
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
from unittest.mock import Mock, patch
import warnings

from press_watch_api import db
from press_watch_api.commands import _scraper_process
from press_watch_api.services import press_release_save


CLI_MODULE = 'press_watch_api.commands.fetch_and_save_env_press'
CLI_ENV = {'PYTHONPATH': str(Path(db.__file__).resolve().parents[1])}
RESULT_MARKER = 'dummy-result-only'


@contextmanager
def full_pipe():
    """読取り端を開いたまま非ブロッキングパイプを満杯にする

    Yields:
        空き容量のないパイプの書き込み側のファイル記述子
    """
    reader, writer = os.pipe()
    try:
        os.set_blocking(writer, False)
        for chunk in (b'x' * 4096, b'x'):
            try:
                while True:
                    os.write(writer, chunk)
            except BlockingIOError:
                pass
        yield writer
    finally:
        os.close(writer)
        os.close(reader)


def fail_session_setup() -> None:
    """DB設定の読み込み中にPythonの警告を発生させ、標準エラー出力にも直接書き込む

    Raises:
        RuntimeError: DB設定の読み込み失敗を模擬
    """
    warnings.warn('dummy-private-warning', stacklevel=2)
    os.write(2, b'dummy-private-native\n')
    raise RuntimeError('dummy-private-configuration')


def run_with_failed_session_setup() -> None:
    """CLI入口を通し、DB設定の読み込み処理だけを失敗に差し替える"""
    warnings.simplefilter('always')
    with patch.object(db, 'get_session_factory', fail_session_setup):
        runpy.run_module(CLI_MODULE, run_name='__main__', alter_sys=True)


def run_with_mock_save(
    *, use_scraper_fixture: bool = False, commit_marker: Path | None = None,
) -> None:
    """DB保存を模擬してCLI入口から実際のストリームへ結果を出力

    Args:
        use_scraper_fixture: CLIに渡された `--from-file` の入力を実際のscraperで処理するか
        commit_marker: テストでコミットの実行を記録する場所。Noneの場合は記録しない
    """
    session = Mock()
    if commit_marker is not None:
        session.commit.side_effect = commit_marker.touch
    with ExitStack() as stack:
        stack.enter_context(patch.object(db, 'get_session_factory', return_value=lambda: session))
        stack.enter_context(patch.object(
            press_release_save, 'save_press_releases', return_value=Mock(saved_count=1, skipped_count=0),
        ))
        if not use_scraper_fixture:
            collected = subprocess.CompletedProcess(
                [], 0, json.dumps({'source_url': RESULT_MARKER, 'items': []}), '',
            )
            stack.enter_context(patch.object(
                _scraper_process, 'run_scraper_process', return_value=collected,
            ))
        runpy.run_module(CLI_MODULE, run_name='__main__', alter_sys=True)


if __name__ == '__main__':
    scenario = sys.argv.pop(1)
    if scenario == 'emit-diagnostics':
        run_with_failed_session_setup()
    elif scenario == 'save-result':
        marker = Path(sys.argv.pop(1)) if len(sys.argv) > 1 else None
        run_with_mock_save(commit_marker=marker)
    elif scenario == 'save-fixture':
        run_with_mock_save(use_scraper_fixture=True, commit_marker=Path(sys.argv.pop(1)))
    else:
        raise ValueError(f'unknown test scenario: {scenario}')
