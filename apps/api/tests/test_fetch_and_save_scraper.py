"""scraperを起動する条件、JSONの復元、入出力、一時ファイルを検証"""

from datetime import date
import io
import json
import subprocess
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, Mock, patch

from press_watch_api.commands import (
    _scraper_cli,
    _scraper_process,
    fetch_and_save_env_press,
)
from press_watch_api.commands._scraper_cli import (
    _parse_scraper_snapshot,
    _scraper_command,
    _scraper_env,
    collect_releases_from_scraper_cli,
)
from press_watch_api.commands.fetch_and_save_env_press import main

from api_test_constants import (
    ENV_PRESS_INDEX_URL as INDEX_URL,
    ENV_PRESS_RELEASE_URL_1 as SOURCE_URL_1,
    ENV_PRESS_RELEASE_URL_2 as SOURCE_URL_2,
)
from scraper_subprocess_support import spawn_fake_process


class FetchAndSaveScraperTest(unittest.TestCase):
    """記事取得・保存コマンドと子プロセスで動くscraperの連携を検証"""

    def test_main_reports_url_rejected_by_actual_scraper_cli(self) -> None:
        """scraperがURLを拒否した理由を報告し、保存用のSessionを作らないこと"""

        html = """
        <details class="p-press-release-list__block">
          <span class="p-press-release-list__heading">
            2026年05月01日発表
          </span>
          <a href="/press/日本語.html" class="c-news-link__link">
            URL形式が不正な発表
          </a>
        </details>
        """
        session_factory = Mock()
        stdout = io.StringIO()
        stderr = io.StringIO()

        with tempfile.TemporaryDirectory() as temp_dir:
            html_path = Path(temp_dir) / "invalid-release-url.html"
            html_path.write_text(html, encoding="utf-8")

            exit_code = main(
                ["--from-file", str(html_path)],
                session_factory=session_factory,
                stdout=stdout,
                stderr=stderr,
            )

        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn(
            "exception=InvalidPressReleaseUrlError",
            stderr.getvalue(),
        )
        self.assertIn(
            "reason=invalid press release URL validation=non_ascii_character",
            stderr.getvalue(),
        )
        self.assertNotIn("URL形式が不正な発表", stderr.getvalue())
        self.assertNotIn("/press/日本語.html", stderr.getvalue())
        session_factory.assert_not_called()

    def test_actual_scraper_argument_errors_reach_parent_without_verbose(self) -> None:
        """scraperが引数の解析中または解析後に引数を拒否した場合、理由を受け取り保存しないこと"""
        fixture = (
            _scraper_cli._scraper_package_dir()
            / "tests/fixtures/env_press_index_sample.html"
        )
        for args, reason in (
            (["--archive-month-limit", "-1"], "must be greater than or equal to 0"),
            (["--from-file", str(fixture), "--archive-month-limit", "1"],
             "--from-file cannot be used with --archive-month-limit"),
            (["--url=--DUMMY_ARG", "--from-file", str(fixture)], "invalid arguments"),
        ):
            with self.subTest(reason=reason):
                stdout, stderr = io.StringIO(), io.StringIO()
                with (
                    patch.object(
                        fetch_and_save_env_press,
                        "_load_known_release_urls",
                        return_value=(),
                    ),
                    patch.object(fetch_and_save_env_press, "save_press_releases") as save,
                ):
                    code = main(args, session_factory=Mock(), stdout=stdout, stderr=stderr)
                self.assertEqual(code, 1)
                self.assertEqual(stdout.getvalue(), "")
                self.assertIn(
                    "scraper command failed: exit_code=2 stderr=error: ",
                    stderr.getvalue(),
                )
                self.assertIn(reason, stderr.getvalue())
                self.assertNotIn("DUMMY_ARG", stderr.getvalue())
                save.assert_not_called()

    def test_parse_scraper_snapshot_restores_releases(self) -> None:
        """scraperのJSONから日付・カテゴリを含む取得結果を復元すること"""

        snapshot_json = json.dumps(
            {
                "source_url": INDEX_URL,
                "items": [
                    {
                        "title": "報道発表1",
                        "published_at": "2026-05-01",
                        "url": SOURCE_URL_1,
                        "source_categories": ["総合政策"],
                    },
                    {
                        "title": "報道発表2",
                        "published_at": "2026-05-02",
                        "url": SOURCE_URL_2,
                        "source_categories": [],
                    },
                ],
                "fetched_page_urls": [INDEX_URL],
                "stop_reason": None,
            },
            ensure_ascii=False,
        )

        collected = _parse_scraper_snapshot(snapshot_json)

        self.assertEqual(collected.source_url, INDEX_URL)
        self.assertEqual(collected.fetched_count, 2)
        self.assertEqual(collected.fetched_page_urls, (INDEX_URL,))
        self.assertIsNone(collected.stop_reason)
        self.assertEqual(collected.releases[0].published_at, date(2026, 5, 1))
        self.assertEqual(collected.releases[0].source_categories, ("総合政策",))
        self.assertEqual(collected.releases[1].source_categories, ())

    def test_scraper_command_uses_locked_scraper_cli(self) -> None:
        """scraperの起動コマンドにuv run --lockedとCLI引数を含めること"""

        args = Mock(
            url=INDEX_URL,
            from_file=None,
            archive_month_limit=2,
            all_archive_months=False,
            verbose=True,
        )

        command = _scraper_command(args)

        self.assertEqual(
            command,
            [
                "uv",
                "run",
                "--locked",
                "python",
                "-m",
                "press_watch_scraper",
                "--url",
                INDEX_URL,
                "--archive-month-limit",
                "2",
                "--verbose",
            ],
        )

    def test_scraper_command_forwards_all_archive_months(self) -> None:
        """scraperの起動コマンドに全月別ページ巡回の指定を含めること"""

        args = Mock(
            url=INDEX_URL,
            from_file=None,
            archive_month_limit=None,
            all_archive_months=True,
            verbose=False,
        )

        command = _scraper_command(args)

        self.assertEqual(
            command,
            [
                "uv",
                "run",
                "--locked",
                "python",
                "-m",
                "press_watch_scraper",
                "--url",
                INDEX_URL,
                "--all-archive-months",
            ],
        )

    def test_scraper_env_does_not_forward_database_credentials(self) -> None:
        """生成する子プロセス用の環境変数からDB認証情報とトークンを除くこと"""

        with patch.dict(
            "os.environ",
            {
                "PATH": "/usr/bin",
                "HOME": "/tmp/test-home",
                "DATABASE_URL": "postgresql://user:password@example/db",
                "API_TOKEN": "secret-token",
                "PYTHONPATH": "/untrusted/pythonpath",
            },
            clear=True,
        ):
            env = _scraper_env(Path("/repo/packages/scraper"))

        self.assertEqual(env["PATH"], "/usr/bin")
        self.assertEqual(env["HOME"], "/tmp/test-home")
        self.assertEqual(
            env["PYTHONPATH"],
            "/repo/packages/scraper/src",
        )
        self.assertEqual(env["PYTHONUTF8"], "1")
        self.assertNotIn("DATABASE_URL", env)
        self.assertNotIn("API_TOKEN", env)

    def test_collect_releases_forwards_verbose_progress_on_success(self) -> None:
        """verbose時は子プロセス終了前にscraper進捗を転送すること"""

        completed = Mock(
            returncode=0,
            stdout=json.dumps(
                {
                    "source_url": INDEX_URL,
                    "items": [],
                    "fetched_page_urls": [],
                    "stop_reason": None,
                }
            ),
            stderr="fetching page: index\n",
        )
        args = Mock(
            url=INDEX_URL,
            from_file=None,
            archive_month_limit=None,
            all_archive_months=False,
            verbose=True,
        )
        progress_forwarded = threading.Event()
        deadline = time.monotonic() + 3

        class ProgressOutput(io.StringIO):
            """進捗が書き込まれたことをイベントで通知する出力先"""

            def write(self, value: str) -> int:
                written = super().write(value)
                progress_forwarded.set()
                return written

        class FakeProcess:
            """進捗が転送されるまで終了しない子プロセスを模擬"""

            def __init__(self) -> None:
                self.stdout = io.StringIO(completed.stdout)
                self.returncode: int | None = None
                self.waited_after_forward = False

            def poll(self) -> int | None:
                if progress_forwarded.is_set():
                    self.returncode = 0
                return self.returncode

            def wait(self, timeout: float | None = None) -> int:
                """進捗が転送された時点で子プロセスの正常終了を模擬

                Args:
                    timeout: 1回の待機に使う秒数

                Returns:
                    模擬した子プロセスの終了コード

                Raises:
                    subprocess.TimeoutExpired: 今回の待機で進捗が転送されなかった場合
                    AssertionError: 全体の待機期限までに転送されなかった場合
                """
                if self.returncode is not None:
                    return self.returncode
                if not progress_forwarded.wait(timeout):
                    if time.monotonic() >= deadline:
                        raise AssertionError('progress was not forwarded before the child exited')
                    raise subprocess.TimeoutExpired(
                        "scraper",
                        timeout,
                    )
                self.waited_after_forward = True
                self.returncode = 0
                return 0

            def terminate(self) -> None:
                self.returncode = 1

            def kill(self) -> None:
                self.returncode = 1

        stderr = ProgressOutput()
        process = FakeProcess()

        with (
            patch.object(
                subprocess,
                "Popen",
                side_effect=spawn_fake_process(process, completed.stderr.encode()),
            ) as mock_popen,
            patch.object(
                subprocess,
                "run",
                return_value=completed,
            ) as mock_run,
        ):

            collect_releases_from_scraper_cli(
                args,
                stderr,
                (),
            )

        mock_popen.assert_called_once()
        mock_run.assert_not_called()
        self.assertTrue(process.waited_after_forward)
        self.assertEqual(stderr.getvalue(), completed.stderr)

    def test_main_stops_scraper_and_reports_progress_output_failure(self) -> None:
        """進捗を転送できなければ子プロセスを回収し、保存せずに原因を報告すること"""

        progress_failed = threading.Event()
        deadline = time.monotonic() + 3

        class FailingOutput(io.StringIO):
            """最初の進捗の書き込みだけ失敗し、その後のエラー報告を記録する出力先"""

            def write(self, value: str) -> int:
                if not progress_failed.is_set():
                    progress_failed.set()
                    raise BlockingIOError("dummy-private-output")
                return super().write(value)

        class WaitingStdout(io.StringIO):
            """進捗の転送が失敗するまで読み取りを待たせる標準出力を模擬"""

            def read(self, *args: object, **kwargs: object) -> str:
                progress_failed.wait(timeout=1.0)
                return super().read(*args, **kwargs)

        class FakeProcess:
            """停止を受けるか、テストの待機期限に達すると終了する模擬プロセス"""

            def __init__(self) -> None:
                self.stdout = WaitingStdout("{}")
                self.returncode: int | None = None
                self.terminate_calls = 0
                self.kill_calls = 0

            def wait(self, timeout: float | None = None) -> int:
                """強制停止かテスト全体の待機期限まで模擬した子プロセスの終了を待つ

                Args:
                    timeout: 1回の待機に使う秒数

                Returns:
                    模擬した子プロセスの異常終了コード

                Raises:
                    subprocess.TimeoutExpired: 模擬した子プロセスがまだ終了していない場合
                """
                if not self.kill_calls:
                    progress_failed.wait(timeout)
                    if time.monotonic() < deadline:
                        raise subprocess.TimeoutExpired("scraper", timeout)
                self.returncode = 1
                return 1

            def terminate(self) -> None:
                self.terminate_calls += 1

            def kill(self) -> None:
                self.kill_calls += 1

        process = FakeProcess()
        session_factory = Mock()
        stdout, stderr = io.StringIO(), FailingOutput()
        spawn = spawn_fake_process(process, b"progress\n")
        with patch.object(subprocess, "Popen", side_effect=spawn):
            code = main(
                ["--verbose"],
                session_factory=session_factory,
                stdout=stdout,
                stderr=stderr,
            )

        self.assertGreaterEqual(process.terminate_calls, 1)
        self.assertEqual(process.kill_calls, 1)
        self.assertEqual((code, stdout.getvalue()), (1, ""))
        self.assertEqual(
            stderr.getvalue(),
            "error: target=--url exception=RuntimeError reason=scraper progress output failed\n",
        )
        session_factory.assert_not_called()

    def test_main_reports_scraper_stdout_read_failure(self) -> None:
        """取得結果を読み取れない場合は保存せず、元の例外を含めずに原因を報告すること"""
        process = Mock()
        process.stdout.read.side_effect = OSError("dummy-private-read")
        process.wait.return_value = 0
        session_factory = Mock()
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(subprocess, "Popen", side_effect=spawn_fake_process(process)):
            code = main([], session_factory=session_factory, stdout=stdout, stderr=stderr)

        self.assertEqual((code, stdout.getvalue()), (1, ""))
        self.assertEqual(
            stderr.getvalue(),
            "error: target=--url exception=RuntimeError reason=scraper stdout read failed\n",
        )
        session_factory.assert_not_called()

    def test_main_reports_scraper_diagnostic_read_failure(self) -> None:
        """診断用パイプを読み取れない場合は進捗の転送失敗と区別し、保存しないこと"""
        process = Mock(stdout=io.StringIO("{}"))
        process.wait.return_value = 0
        session_factory = Mock()
        stdout, stderr = io.StringIO(), io.StringIO()
        spawn = spawn_fake_process(process, b"dummy-private-\xff")
        with patch.object(subprocess, "Popen", side_effect=spawn):
            code = main([], session_factory=session_factory, stdout=stdout, stderr=stderr)

        self.assertEqual((code, stdout.getvalue()), (1, ""))
        self.assertEqual(
            stderr.getvalue(),
            "error: target=--url exception=RuntimeError reason=scraper diagnostic read failed\n",
        )
        session_factory.assert_not_called()

    def test_collect_releases_forwards_known_release_urls_file(self) -> None:
        """既知URLを改行区切りファイルとしてscraper CLIへ渡すこと"""

        completed = Mock(
            returncode=0,
            stdout=json.dumps(
                {
                    "source_url": INDEX_URL,
                    "items": [],
                    "fetched_page_urls": [INDEX_URL],
                    "stop_reason": "duplicate_release_detected",
                }
            ),
            stderr="",
        )
        args = Mock(
            url=INDEX_URL,
            from_file=None,
            archive_month_limit=1,
            all_archive_months=False,
            verbose=False,
        )
        captured_file_contents: list[str] = []
        captured_file_paths: list[Path] = []

        def run_subprocess(command: list[str], **_kwargs: object) -> object:
            """子の起動時に既知URLファイルを読み取って記録

            Args:
                command: scraper用の引数列
                **_kwargs: 模擬では使用しない起動設定

            Returns:
                用意した正常終了の取得結果
            """
            option_index = command.index("--known-release-urls-file")
            file_path = Path(command[option_index + 1])
            captured_file_paths.append(file_path)
            captured_file_contents.append(
                file_path.read_text(encoding="utf-8")
            )
            return completed

        with patch.object(
            _scraper_process,
            "run_scraper_process",
            side_effect=run_subprocess,
        ):

            collected = (
                collect_releases_from_scraper_cli(
                    args,
                    io.StringIO(),
                    (SOURCE_URL_2, SOURCE_URL_1, SOURCE_URL_1),
                )
            )

        self.assertEqual(collected.stop_reason, "duplicate_release_detected")
        self.assertEqual(
            captured_file_contents,
            [f"{SOURCE_URL_1}\n{SOURCE_URL_2}\n"],
        )
        self.assertFalse(captured_file_paths[0].exists())

    def test_failed_scraper_removes_known_urls_and_reports_only_exit_code(self) -> None:
        """診断のない異常終了でも既知URLファイルを削除し、子の標準出力を転載しないこと"""
        stdout, stderr = io.StringIO(), io.StringIO()
        factory = Mock()
        with (
            patch.object(
                fetch_and_save_env_press, "_load_known_release_urls", return_value=(SOURCE_URL_1,),
            ),
            patch.object(
                _scraper_process, "run_scraper_process",
                return_value=subprocess.CompletedProcess([], 7, "private output", ""),
            ) as run,
        ):
            code = main(
                ["--archive-month-limit", "1"],
                session_factory=factory, stdout=stdout, stderr=stderr,
            )
        self.assertEqual(code, 1)
        self.assertEqual(stdout.getvalue(), "")
        run.assert_called_once()
        command = run.call_args.args[0]
        self.assertFalse(Path(command[command.index("--known-release-urls-file") + 1]).exists())
        self.assertEqual(
            stderr.getvalue(),
            "error: target=--url exception=RuntimeError "
            "reason=scraper command failed: exit_code=7\n",
        )
        factory.assert_not_called()

    def test_write_known_release_urls_file_removes_partial_file_on_error(
        self,
    ) -> None:
        """既知URLファイルの書き込み失敗時に途中ファイルを削除すること"""

        with tempfile.TemporaryDirectory() as temp_dir:
            partial_path = Path(temp_dir) / "known-release-urls.txt"
            partial_path.touch()
            temporary_file = MagicMock()
            temporary_file.name = str(partial_path)
            temporary_file.write.side_effect = OSError("disk unavailable")
            manager = MagicMock()
            manager.__enter__.return_value = temporary_file

            with patch.object(
                _scraper_cli.tempfile,
                "NamedTemporaryFile",
                return_value=manager,
            ):
                with self.assertRaisesRegex(OSError, "disk unavailable"):
                    _scraper_cli._write_known_release_urls_file(
                        (SOURCE_URL_1,),
                    )

            self.assertFalse(partial_path.exists())


if __name__ == "__main__":
    unittest.main()
