"""scraper子プロセスの出力回収と停止処理の検証"""

import io
from pathlib import Path
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch

from press_watch_api.commands import _scraper_process

from scraper_subprocess_support import FINAL_ERROR, OUTPUT_SIZE, spawn_fake_process


SCRAPER_SUPPORT = Path(__file__).with_name('scraper_subprocess_support.py')


class ScraperProcessTest(unittest.TestCase):
    """出力の詰まりや中断が起きたときの子プロセスと読取りスレッドの回収を検証"""

    def test_progress_failure_does_not_wait_for_stdout_eof(self) -> None:
        """進捗を転送できない場合、標準出力が閉じるのを待たずに子プロセスを停止すること"""

        progress_failed = threading.Event()
        release_stdout = threading.Event()
        child_killed = threading.Event()
        deadline = time.monotonic() + 3

        class FailingOutput:
            """進捗の書き込み失敗をイベントで通知する出力先"""

            def write(self, _value: str) -> int:
                """進捗の書き込みを失敗させ、待機中の模擬プロセスに通知

                Args:
                    _value: 書き込みを拒否する進捗文字列

                Raises:
                    OSError: 出力先の障害を模擬
                """
                progress_failed.set()
                raise OSError("output unavailable")

        class BlockingStdout(io.StringIO):
            """イベントが通知されるまで読み取りを待たせる標準出力を模擬"""

            def read(self, *args: object, **kwargs: object) -> str:
                """強制停止またはテスト終了時の解放まで読取りを保留

                Args:
                    *args: 読取りサイズなどの位置引数
                    **kwargs: 読取りに渡すキーワード引数

                Returns:
                    模擬した標準出力の内容
                """
                release_stdout.wait()
                return super().read(*args, **kwargs)

        class FakeProcess:
            """terminateでは終了せず、killで終了して標準出力の読み取りも完了する子プロセスを模擬"""

            def __init__(self) -> None:
                """読取りを保留する標準出力と未終了の状態を用意"""
                self.stdout = BlockingStdout("{}")
                self.returncode: int | None = None

            def wait(self, timeout: float | None = None) -> int:
                """stdoutの解放とは独立に模擬した子プロセスの終了を待つ

                Args:
                    timeout: 1回の待機に使う秒数

                Returns:
                    強制停止かテスト全体の待機期限に達した場合の終了コード

                Raises:
                    subprocess.TimeoutExpired: 模擬した子プロセスがまだ終了していない場合
                """
                if not child_killed.is_set():
                    progress_failed.wait(timeout)
                    if time.monotonic() < deadline:
                        raise subprocess.TimeoutExpired("scraper", timeout)
                self.returncode = 1
                return 1

            def terminate(self) -> None:
                """通常の停止要求を無視"""
                return None

            def kill(self) -> None:
                """強制停止を通知し、標準出力の読取りを解放"""
                child_killed.set()
                release_stdout.set()

        process = FakeProcess()
        raised_errors: list[BaseException] = []

        def run_process() -> None:
            """ワーカースレッドの例外を呼び出し元の検証用リストへ収集"""

            try:
                _scraper_process.run_scraper_process(
                    ["scraper"],
                    cwd=Path("."),
                    env={},
                    progress_output=FailingOutput(),
                    forward_progress=True,
                )
            except BaseException as exc:
                raised_errors.append(exc)

        with patch.object(
            subprocess,
            "Popen",
            side_effect=spawn_fake_process(process, b"progress\n"),
        ):
            worker = threading.Thread(target=run_process)
            worker.start()
            try:
                killed_before_stdout_eof = child_killed.wait(timeout=2)
            finally:
                release_stdout.set()
                worker.join(timeout=4)

        self.assertTrue(killed_before_stdout_eof)
        self.assertFalse(worker.is_alive())
        self.assertIsInstance(raised_errors[0], RuntimeError)

    def test_run_scraper_process_drains_large_stdout_and_diagnostics(self) -> None:
        """標準出力と診断用パイプに書き込まれた大量のデータを同時に読み取りデッドロックしないこと"""

        completed = _scraper_process.run_scraper_process(
            [sys.executable, '-B', str(SCRAPER_SUPPORT), 'large-output'],
            cwd=Path('.'), env={}, progress_output=io.StringIO(), forward_progress=False,
        )

        self.assertEqual(completed.returncode, 0)
        self.assertEqual(len(completed.stdout), OUTPUT_SIZE)
        self.assertEqual(completed.stderr, "")

    def test_run_scraper_process_keeps_only_fixed_error(self) -> None:
        """進捗を失敗理由へ付加せず、専用パイプで受け取ったエラーメッセージを保持すること"""

        completed = _scraper_process.run_scraper_process(
            [sys.executable, '-B', str(SCRAPER_SUPPORT), 'diagnostic-output'],
            cwd=Path('.'), env={}, progress_output=io.StringIO(), forward_progress=False,
        )

        self.assertEqual(completed.returncode, 1)
        self.assertEqual(completed.stderr, FINAL_ERROR)

    def test_reader_start_failure_reaps_child_and_closes_stdout(self) -> None:
        """1本目・2本目の読取り開始に失敗しても子プロセスと起動済みスレッドを回収すること"""
        for failing_reader in (1, 2):
            with self.subTest(failing_reader=failing_reader):
                process = subprocess.Popen(
                    [sys.executable, '-B', '-c', 'import time; time.sleep(10)'],
                    stdout=subprocess.PIPE,
                )
                original_start = threading.Thread.start
                started = []

                def start_reader(thread: threading.Thread) -> None:
                    """指定した順番の読み取りスレッドの起動を失敗させる

                    Args:
                        thread: 起動対象の読取りスレッド
                    """
                    if len(started) + 1 == failing_reader:
                        raise RuntimeError('simulated reader start failure')
                    original_start(thread)
                    started.append(thread)

                try:
                    with (
                        patch.object(threading.Thread, 'start', start_reader),
                        self.assertRaisesRegex(RuntimeError, 'simulated reader start failure'),
                    ):
                        _scraper_process._read_process(process, io.StringIO(), io.StringIO(), False)
                    self.assertIsNotNone(process.poll())
                    self.assertTrue(process.stdout.closed)
                    self.assertTrue(all(not thread.is_alive() for thread in started))
                finally:
                    if process.poll() is None:
                        process.kill()
                    process.wait(timeout=3)
                    for thread in started:
                        thread.join(timeout=3)
                    process.stdout.close()

    def test_run_scraper_process_stops_child_when_interrupted(self) -> None:
        """親プロセス中断時は子プロセスを停止して再送出すること"""

        class FakeProcess:
            """子プロセスの終了を初めて待つときにCtrl+Cによる中断を再現"""

            def __init__(self) -> None:
                """未終了の状態と停止要求のカウンタを初期化"""
                self.stdout = io.StringIO("{}")
                self.returncode: int | None = None
                self.terminate_calls = 0

            def wait(self, timeout: float | None = None) -> int:
                """停止要求前の待機で中断を再現

                Args:
                    timeout: 模擬では使わない待機上限

                Returns:
                    停止要求後の異常終了コード

                Raises:
                    KeyboardInterrupt: 停止要求前の待機が中断された場合
                """
                if self.terminate_calls == 0:
                    raise KeyboardInterrupt
                self.returncode = 1
                return 1

            def terminate(self) -> None:
                """通常の停止要求を記録"""
                self.terminate_calls += 1

            def kill(self) -> None:
                """強制終了時の終了コードを設定"""
                self.returncode = 1

        process = FakeProcess()
        with patch.object(
            subprocess,
            "Popen",
            side_effect=spawn_fake_process(process),
        ):
            with self.assertRaises(KeyboardInterrupt):
                _scraper_process.run_scraper_process(
                    ["scraper"],
                    cwd=Path("."),
                    env={},
                    progress_output=io.StringIO(),
                    forward_progress=False,
                )

        self.assertEqual(process.terminate_calls, 1)


if __name__ == "__main__":
    unittest.main()
