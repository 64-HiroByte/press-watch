import hashlib
import importlib
import io
import os
from pathlib import Path
import unittest
from unittest.mock import call, patch

from integration_tests.database import (
    TEST_DATABASE_PASSWORD_ENV,
    TEST_DATABASE_URL_ENV,
    validate_test_database_url,
)
from press_watch_api.config import DATABASE_URL_ENV


_FIXTURE_PATH = Path(__file__).parent / "fixtures" / "real_snapshot_valid.json"


class RealSnapshotRunnerTest(unittest.TestCase):
    """実データ検証runnerのDB起動前境界のテスト"""

    def test_validation_failure_does_not_start_postgresql(self) -> None:
        """入力検証失敗時はCompose経路へ進まず終了コード1にすること"""

        runner = _import_runner()
        error_output = io.StringIO()
        validation_error = runner.SnapshotValidationError(
            "スナップショットの件数が期待値と一致しません。"
        )
        with (
            patch.object(
                runner,
                "load_validated_snapshot",
                side_effect=validation_error,
            ),
            patch.object(
                runner.integration_runner,
                "_run_with_local_postgresql",
            ) as run_with_local_postgresql,
        ):
            exit_code = runner.main(
                [str(_FIXTURE_PATH)],
                stderr=error_output,
            )

        self.assertEqual(exit_code, 1)
        run_with_local_postgresql.assert_not_called()
        self.assertEqual(
            error_output.getvalue(),
            "入力検証に失敗しました: "
            "スナップショットの件数が期待値と一致しません。\n",
        )

    def test_actual_sha256_failure_does_not_start_postgresql(self) -> None:
        """実loaderのSHA-256不一致でもCompose経路へ進まないこと"""

        runner = _import_runner()
        error_output = io.StringIO()
        with patch.object(
            runner.integration_runner,
            "_run_with_local_postgresql",
        ) as run_with_local_postgresql:
            exit_code = runner.main(
                [str(_FIXTURE_PATH)],
                stderr=error_output,
            )

        self.assertEqual(exit_code, 1)
        run_with_local_postgresql.assert_not_called()
        self.assertEqual(
            error_output.getvalue(),
            "入力検証に失敗しました: "
            "スナップショットのSHA-256が期待値と一致しません。\n",
        )

    def test_rejects_missing_hash_and_incorrect_snapshot(self) -> None:
        """SHA-256の未指定・不一致や件数不一致でDBを起動せず、パスや照合値を表示しないこと"""

        runner = _import_runner()
        fixture_hash = hashlib.sha256(_FIXTURE_PATH.read_bytes()).hexdigest()
        for digest, reason in (
            (None, "SHA-256が未指定"),
            ("0" * 64, "SHA-256が期待値と一致しません"),
            (fixture_hash, "件数が期待値と一致しません"),
        ):
            environment = (
                {} if digest is None else {runner.SNAPSHOT_20261222_SHA256_ENV: digest}
            )
            error_output = io.StringIO()
            with (
                self.subTest(reason=reason, missing=digest is None),
                patch.dict(os.environ, environment, clear=True),
                patch.object(runner.integration_runner, "_run_with_local_postgresql") as run,
            ):
                self.assertEqual(
                    runner.main(
                        ["--snapshot-2026-12-22", str(_FIXTURE_PATH)],
                        stderr=error_output,
                    ),
                    1,
                )
                run.assert_not_called()
                self.assertIn(reason, error_output.getvalue())
                self.assertNotIn(str(_FIXTURE_PATH), error_output.getvalue())
                if digest:
                    self.assertNotIn(digest, error_output.getvalue())

    def test_valid_snapshot_uses_sanitized_local_postgresql_runner(self) -> None:
        """オプション省略時は別の原本のSHA-256を引き継がず、初回取得の検証条件と接続先を維持すること"""

        runner = _import_runner()
        environment = {
            DATABASE_URL_ENV: "product-database-value",
            "PGHOST": "external-host",
            TEST_DATABASE_PASSWORD_ENV: "inherited-password",
            TEST_DATABASE_URL_ENV: "inherited-database-url",
            runner.SNAPSHOT_20261222_SHA256_ENV: "0" * 64,
            "TEST_VALUE": "preserved-value",
        }
        with patch.dict(os.environ, environment, clear=True):
            test_environment = self._check_snapshot_selection(
                [],
                expected_count=34_421,
                expected_sha256="742ec50a03c4b69e8fc88fccd8a95856a94a18d895717c9a6834bcae144d3939",
                fetched_at_text="2026-08-29T13:45:27.408274Z",
            )

        self.assertNotIn(DATABASE_URL_ENV, test_environment)
        self.assertNotIn("PGHOST", test_environment)
        self.assertNotIn(runner.SNAPSHOT_20261222_SHA256_ENV, test_environment)
        self.assertEqual(test_environment["TEST_VALUE"], "preserved-value")
        self.assertNotEqual(
            test_environment[TEST_DATABASE_PASSWORD_ENV],
            "inherited-password",
        )
        validate_test_database_url(test_environment[TEST_DATABASE_URL_ENV])
        self.assertEqual(
            test_environment[runner.REAL_SNAPSHOT_PATH_ENV],
            str(_FIXTURE_PATH.resolve()),
        )

    def test_runner_and_integration_test_use_same_snapshot_conditions(self) -> None:
        """2026年12月22日取得分の件数・取得完了日時・SHA-256が起動前と再検証時で一致すること"""

        runner = _import_runner()
        digest = "a" * 64
        environment = {runner.SNAPSHOT_20261222_SHA256_ENV: digest}
        with patch.dict(os.environ, environment, clear=True):
            self._check_snapshot_selection(
                ["--snapshot-2026-12-22"],
                expected_count=34_797,
                expected_sha256=digest,
                fetched_at_text="2026-12-22T02:57:21.955441Z",
            )

    def _check_snapshot_selection(self, options: list[str], **expected) -> dict[str, str]:
        """DB起動を模擬し、runnerと子の入力検証に同じ期待値が渡ることを確認

        Args:
            options: 原本を選択するCLIオプション
            **expected: runnerの定数から独立した入力検証の期待値

        Returns:
            runnerが統合テスト用に準備した環境変数
        """

        from integration_tests import test_real_snapshot

        class SnapshotCase(test_real_snapshot.RealSnapshotPostgreSQLIntegrationTest):
            """模擬した原本とEngineをこのテスト内だけに保持"""

        runner = _import_runner()
        path = _FIXTURE_PATH.resolve()
        with (
            patch.object(runner, "load_validated_snapshot") as load,
            patch.object(
                runner.integration_runner, "_run_with_local_postgresql", return_value=0
            ) as run,
            patch.object(test_real_snapshot, "prepare_test_database"),
        ):
            self.assertEqual(runner.main([*options, str(path)]), 0)
            load.assert_called_once_with(path, **expected)
            environment = run.call_args.args[0]
            with patch.dict(os.environ, environment, clear=True):
                SnapshotCase.setUpClass()
                SnapshotCase.tearDownClass()

        self.assertEqual(load.call_args_list, [call(path, **expected)] * 2)
        return environment


def _import_runner():
    try:
        return importlib.import_module("integration_tests.run_real_snapshot")
    except ModuleNotFoundError as exc:
        if exc.name != "integration_tests.run_real_snapshot":
            raise
        raise AssertionError(
            "実データスナップショット検証runnerが未実装です"
        ) from None


if __name__ == "__main__":
    unittest.main()
