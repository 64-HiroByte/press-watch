"""記事取得・保存コマンドの引数検証、初期化、取得失敗の診断を検証"""

from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from press_watch_api.commands import fetch_and_save_env_press
from press_watch_api.services import (
    fixed_category_classification as classification,
)
from press_watch_api.commands.fetch_and_save_env_press import (
    CollectedPressReleases,
    main,
)

from api_test_constants import (
    ENV_PRESS_INDEX_URL as INDEX_URL,
)


class FetchAndSaveCommandTest(unittest.TestCase):
    """記事取得・保存コマンドの引数検証・初期化・エラー診断のテスト"""

    def setUp(self) -> None:
        """分類ルールを固定し、テスト終了時にpatchを自動復元"""

        self.rule_loader = self.enterContext(
            patch.object(
                classification,
                "load_fixed_category_rules",
                return_value=((51, "大気"),),
            ),
        )

    def test_archive_without_pages_is_rejected_before_save(self) -> None:
        """月別巡回でページを認識できない場合は保存Sessionを作らないこと"""
        factory = Mock()
        collected = CollectedPressReleases(INDEX_URL, (), (), None)
        with (
            patch.object(fetch_and_save_env_press, "save_press_releases") as save,
            patch.object(fetch_and_save_env_press, "_load_known_release_urls", return_value=()),
        ):
            code = main(
                ["--archive-month-limit", "6"],
                session_factory=factory,
                collect_releases=Mock(return_value=collected),
                stdout=io.StringIO(),
                stderr=io.StringIO(),
            )
        self.assertEqual(code, 1)
        save.assert_not_called()
        factory.assert_not_called()

    def test_robots_failure_from_scraper_prevents_save(self) -> None:
        """scraperのrobots失敗を伝達し保存Sessionを作成しないこと"""
        session_factory = Mock()
        stdout, stderr = io.StringIO(), io.StringIO()
        completed = Mock(
            returncode=1,
            stdout='',
            stderr=(
                'error: exception=RobotsCheckError '
                'reason=robots check failed: disallowed'
            ),
        )
        with (
            patch.object(
                fetch_and_save_env_press,
                '_run_scraper_process',
                return_value=completed,
            ),
            patch.object(fetch_and_save_env_press, 'save_press_releases') as save,
        ):
            code = main(
                ['--url', INDEX_URL],
                session_factory=session_factory,
                stdout=stdout,
                stderr=stderr,
            )
        self.assertEqual(code, 1)
        self.assertEqual(stdout.getvalue(), '')
        self.assertIn('RobotsCheckError', stderr.getvalue())
        session_factory.assert_not_called()
        save.assert_not_called()

    def test_zero_new_items_and_empty_file_input_remain_successful(self) -> None:
        """月別巡回済みの新着0件と既存の空ファイル入力を成功として扱うこと"""
        empty_result_cases = (
            (["--archive-month-limit", "6"], (INDEX_URL,)),
            (["--from-file", __file__], ()),
        )
        for arguments, pages in empty_result_cases:
            with self.subTest(arguments=arguments):
                session = Mock()
                output = io.StringIO()
                with (
                    patch.object(
                        fetch_and_save_env_press,
                        "_load_known_release_urls",
                        return_value=(),
                    ),
                    patch.object(
                        fetch_and_save_env_press,
                        "save_press_releases",
                        return_value=Mock(saved_count=0, skipped_count=0),
                    ),
                ):
                    code = main(
                        arguments,
                        session_factory=Mock(return_value=session),
                        collect_releases=Mock(
                            return_value=CollectedPressReleases(
                                INDEX_URL, (), pages, None,
                            ),
                        ),
                        stdout=output,
                        stderr=io.StringIO(),
                    )
                self.assertEqual(code, 0)
                self.assertEqual(json.loads(output.getvalue())["saved_count"], 0)
                session.commit.assert_called_once_with()

    def test_main_rejects_non_positive_known_release_months(self) -> None:
        """既知URLの取得月数に0以下を許可しないこと"""

        stderr = io.StringIO()
        session_factory = Mock()
        collect_releases = Mock()

        with redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as raised:
                main(
                    ["--known-release-months", "0"],
                    session_factory=session_factory,
                    collect_releases=collect_releases,
                )

        self.assertEqual(raised.exception.code, 2)
        self.assertIn(
            "--known-release-months must be greater than 0",
            stderr.getvalue(),
        )
        session_factory.assert_not_called()
        collect_releases.assert_not_called()

    def test_main_reports_database_configuration_error_before_scraping(
        self,
    ) -> None:
        """DB設定の読込失敗をstderrへ出して取得を始めないこと"""

        stdout = io.StringIO()
        stderr = io.StringIO()
        collect_releases = Mock()

        with patch.object(
            fetch_and_save_env_press,
            "_load_session_factory",
            side_effect=RuntimeError("unsafe configuration detail"),
        ):
            exit_code = main(
                [],
                collect_releases=collect_releases,
                stdout=stdout,
                stderr=stderr,
            )

        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(len(stderr.getvalue().splitlines()), 1)
        self.assertIn(
            f"target={fetch_and_save_env_press.DATABASE_URL_ENV}",
            stderr.getvalue(),
        )
        self.assertIn("exception=RuntimeError", stderr.getvalue())
        self.assertIn(
            "reason=database configuration could not be loaded",
            stderr.getvalue(),
        )
        self.assertNotIn("unsafe configuration detail", stderr.getvalue())
        collect_releases.assert_not_called()

    def test_load_session_factory_initializes_database_resources(self) -> None:
        """CLI用Sessionファクトリ取得時にDBリソースを初期化すること"""

        session_factory = Mock()

        with patch.object(
            fetch_and_save_env_press,
            "get_session_factory",
            return_value=session_factory,
        ) as get_session_factory_mock:
            loaded_factory = (
                fetch_and_save_env_press._load_session_factory()
            )

        get_session_factory_mock.assert_called_once_with()
        self.assertIs(loaded_factory, session_factory)

    def test_main_does_not_open_save_session_when_scraper_fails(self) -> None:
        """scraper失敗時は保存用Sessionを作らずエラーを返すこと"""

        session_factory = Mock()
        stdout = io.StringIO()
        stderr = io.StringIO()

        def collect_releases(
            _args: object,
            _stderr: object,
            _known_urls: object,
        ) -> CollectedPressReleases:
            """エラーメッセージを出して異常終了するscraperを再現

            Args:
                _args: 模擬取得では使わないCLI引数
                _stderr: 模擬取得では直接書き込まない診断先
                _known_urls: 模擬取得では使わない既知URL

            Raises:
                ScraperFailure: scraperの異常終了を通知
            """
            raise fetch_and_save_env_press.ScraperFailure(
                1, "error: exception=InvalidPressReleaseUrlError reason=invalid press release URL"
            )

        exit_code = main(
            ["--url", INDEX_URL],
            session_factory=session_factory,
            collect_releases=collect_releases,
            stdout=stdout,
            stderr=stderr,
        )

        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(len(stderr.getvalue().splitlines()), 1)
        self.assertIn("target=--url", stderr.getvalue())
        self.assertIn("exception=InvalidPressReleaseUrlError", stderr.getvalue())
        session_factory.assert_not_called()

    def test_runtime_diagnostic_omits_url_and_exception_message(self) -> None:
        """取得対象と元の例外のダミー値を診断へ転載しないこと"""
        stderr = io.StringIO()
        code = main(
            ["--url", "https://example.test/dummy-private-target"],
            session_factory=Mock(),
            collect_releases=Mock(side_effect=RuntimeError("dummy-private-error")),
            stdout=io.StringIO(),
            stderr=stderr,
        )
        self.assertEqual(code, 1)
        self.assertIn("target=--url", stderr.getvalue())
        self.assertIn("reason=unexpected failure", stderr.getvalue())
        self.assertNotIn("dummy-private", stderr.getvalue())

    def test_main_rejects_from_file_with_all_archive_months(self) -> None:
        """保存済みHTMLと全月別ページ巡回指定の併用を拒否すること"""

        stderr = io.StringIO()
        session_factory = Mock()
        collect_releases = Mock()

        with tempfile.TemporaryDirectory() as temp_dir:
            html_path = Path(temp_dir) / "index.html"
            html_path.write_text("", encoding="utf-8")

            with redirect_stderr(stderr):
                with self.assertRaises(SystemExit) as raised:
                    main(
                        [
                            "--from-file",
                            str(html_path),
                            "--all-archive-months",
                        ],
                        session_factory=session_factory,
                        collect_releases=collect_releases,
                    )

        self.assertEqual(raised.exception.code, 2)
        self.assertIn(
            "--from-file cannot be used with --all-archive-months",
            stderr.getvalue(),
        )
        session_factory.assert_not_called()
        collect_releases.assert_not_called()

    def test_main_rejects_archive_month_limit_with_all_archive_months(
        self,
    ) -> None:
        """月別ページ数指定と全月別ページ巡回指定の併用を拒否すること"""

        stderr = io.StringIO()
        session_factory = Mock()
        collect_releases = Mock()

        with redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as raised:
                main(
                    ["--archive-month-limit", "1", "--all-archive-months"],
                    session_factory=session_factory,
                    collect_releases=collect_releases,
                )

        self.assertEqual(raised.exception.code, 2)
        self.assertIn(
            "--archive-month-limit cannot be used with --all-archive-months",
            stderr.getvalue(),
        )
        session_factory.assert_not_called()
        collect_releases.assert_not_called()


if __name__ == "__main__":
    unittest.main()
