from datetime import UTC, date, datetime
import unittest
from unittest.mock import Mock, call, patch

from sqlalchemy.exc import StatementError
from sqlalchemy.orm import Session

from integration_tests import real_snapshot_execution_support as support
from press_watch_api.commands._scraper_cli import ScraperCliRelease
from press_watch_api.services.press_release_save import PressReleaseSaveResult


class RealSnapshotExecutionSafetyTest(unittest.TestCase):
    """実データ検証の保存・取得と失敗時の情報保護"""

    def test_timed_get_forwards_params_and_returns_response_and_elapsed_seconds(self) -> None:
        """ページ指定と検索条件をそれぞれ渡し、取得した応答と取得前後の秒差を返すこと"""

        path = "/test-releases"
        for params in ({"page": 3}, {"q": "合成検索語"}):
            with self.subTest(params=params):
                calls = Mock()
                calls.clock.side_effect = [12.5, 12.75]
                response = object()
                calls.client.get.return_value = response

                with patch.object(support, "perf_counter", calls.clock):
                    actual, elapsed = support._timed_get(
                        calls.client,
                        path,
                        params=params.copy(),
                        context="一覧取得",
                    )

                self.assertEqual(
                    calls.mock_calls,
                    [call.clock(), call.client.get(path, params=params), call.clock()],
                )
                self.assertIs(actual, response)
                self.assertEqual(elapsed, 0.25)

    def test_api_request_failure_does_not_expose_response_values(self) -> None:
        """取得失敗時に応答の値や元の例外を診断に表示しないこと"""

        response_value = "snapshot-secret-response-value"
        client = Mock()
        client.get.side_effect = RuntimeError(
            f"response validation failed: {response_value}"
        )

        with self.assertRaises(AssertionError) as raised:
            support._timed_get(
                client,
                "/press-releases",
                context="先頭ページ取得",
            )

        message = str(raised.exception)
        self.assertEqual(
            message,
            "先頭ページ取得に失敗しました: RuntimeError",
        )
        self.assertNotIn(response_value, message)
        self.assertTrue(raised.exception.__suppress_context__)
        self.assertIsNone(raised.exception.__cause__)

    def test_item_count_failure_does_not_expose_items(self) -> None:
        """件数が異なる場合に記事の内容を診断に表示しないこと"""

        item_value = "snapshot-secret-item-value"

        with self.assertRaises(AssertionError) as raised:
            support._assert_item_count(
                [{"title": item_value}],
                0,
                context="最終ページ超過",
            )

        message = str(raised.exception)
        self.assertEqual(
            message,
            "最終ページ超過のitems件数が一致しません。",
        )
        self.assertNotIn(item_value, message)

    def test_save_failure_does_not_expose_snapshot_values(self) -> None:
        """保存失敗時に記事名・URLや元の例外を診断に表示しないこと"""

        title = "snapshot-secret-title"
        source_url = "https://example.test/snapshot-secret-url"
        releases = (
            ScraperCliRelease(
                title=title,
                published_at=date(2026, 8, 29),
                url=source_url,
                source_categories=("環境",),
            ),
        )
        session = Mock(spec=Session)
        error = StatementError(
            "insert failed",
            "insert into press_releases (title, source_url) values (:title, :source_url)",
            {"title": title, "source_url": source_url},
            RuntimeError("database rejected snapshot row"),
        )

        with patch.object(
            support,
            "save_press_releases",
            side_effect=error,
        ) as save:
            with self.assertRaises(AssertionError) as raised:
                support._save_without_exposing_snapshot(
                    session,
                    releases,
                    fetched_at=datetime(2026, 8, 29, tzinfo=UTC),
                    phase="初回投入",
                )

        save.assert_called_once()
        session.commit.assert_not_called()
        message = str(raised.exception)
        self.assertEqual(message, "初回投入に失敗しました: StatementError")
        self.assertNotIn(title, message)
        self.assertNotIn(source_url, message)
        self.assertTrue(raised.exception.__suppress_context__)
        self.assertIsNone(raised.exception.__cause__)

    def test_successful_save_returns_result_without_committing(self) -> None:
        """保存ヘルパーがcommitせず結果だけを返すこと"""

        releases = (
            ScraperCliRelease(
                title="公開可能なテスト値",
                published_at=date(2026, 8, 29),
                url="https://example.test/release",
                source_categories=("環境",),
            ),
        )
        fetched_at = datetime(2026, 8, 29, tzinfo=UTC)
        session = Mock(spec=Session)
        expected = PressReleaseSaveResult(
            saved_press_releases=(),
            skipped_count=1,
        )

        with patch.object(
            support,
            "save_press_releases",
            return_value=expected,
        ) as save:
            actual = support._save_without_exposing_snapshot(
                session,
                releases,
                fetched_at=fetched_at,
                phase="再投入",
            )

        self.assertIs(actual, expected)
        save.assert_called_once_with(
            session,
            releases,
            fetched_at=fetched_at,
        )
        session.commit.assert_not_called()

    def test_commit_failure_does_not_expose_database_details(self) -> None:
        """commit失敗時にDBの詳細や元の例外を診断に表示しないこと"""

        session = Mock(spec=Session)
        sensitive_value = "snapshot-secret-commit-value"
        session.commit.side_effect = StatementError(
            sensitive_value,
            "commit sensitive statement",
            {"value": sensitive_value},
            RuntimeError("database rejected commit"),
        )

        with self.assertRaises(AssertionError) as raised:
            support._commit_without_exposing_snapshot(session, phase="初回投入")

        message = str(raised.exception)
        self.assertEqual(
            message,
            "初回投入のcommitに失敗しました: StatementError",
        )
        self.assertNotIn(sensitive_value, message)
        self.assertTrue(raised.exception.__suppress_context__)
        self.assertIsNone(raised.exception.__cause__)

    def test_successful_commit_uses_session_commit(self) -> None:
        """commitヘルパーがSessionのcommitを1回呼ぶこと"""

        session = Mock(spec=Session)

        support._commit_without_exposing_snapshot(
            session,
            phase="再投入",
        )

        session.commit.assert_called_once_with()

    def test_source_url_order_failure_does_not_expose_urls(self) -> None:
        """記事の並びが異なる場合に実際のURLと期待したURLを診断に表示しないこと"""

        actual_url = "https://example.test/actual-secret-url"
        expected_url = "https://example.test/expected-secret-url"

        with self.assertRaises(AssertionError) as raised:
            support._assert_source_url_order(
                [actual_url],
                [expected_url],
                context="先頭ページ",
            )

        message = str(raised.exception)
        self.assertEqual(message, "先頭ページのsource_url順が一致しません。")
        self.assertNotIn(actual_url, message)
        self.assertNotIn(expected_url, message)


if __name__ == "__main__":
    unittest.main()
