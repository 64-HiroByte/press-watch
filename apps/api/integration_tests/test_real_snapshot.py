from collections.abc import Iterator
from datetime import datetime
import json
import os
from pathlib import Path
from time import perf_counter
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from integration_tests.database import prepare_test_database
from integration_tests.run_real_snapshot import (
    REAL_SNAPSHOT_PATH_ENV,
    SNAPSHOT_20261222_SHA256_ENV,
    load_real_snapshot,
)
from integration_tests.sql_statement_counter import count_save_sql_statements
from press_watch_api.commands.fetch_and_save_env_press import ScraperCliRelease
from press_watch_api.dependencies import get_db_session
from press_watch_api.main import app
from press_watch_api.services.fixed_category_csv import load_fixed_category_seed
from press_watch_api.services.fixed_category_seed import seed_fixed_categories
from press_watch_api.services.press_release_save import (
    PressReleaseSaveResult,
    save_press_releases,
)
from request_rate_limit_test_support import RATE_LIMIT_DEPENDENCY_OVERRIDE


_DEFAULT_PAGE_SIZE = 50
_SEARCH_QUERY = "気候変動"


@unittest.skipUnless(
    os.getenv(REAL_SNAPSHOT_PATH_ENV),
    "実データスナップショット検証runnerでだけ実行します。",
)
class RealSnapshotPostgreSQLIntegrationTest(unittest.TestCase):
    """実スナップショットの保存・一覧API・再投入の統合テスト"""

    @classmethod
    def setUpClass(cls) -> None:
        """原本の再検証に成功してからテスト専用DBを初期化"""

        snapshot_path = os.environ[REAL_SNAPSHOT_PATH_ENV]
        cls.snapshot = load_real_snapshot(
            Path(snapshot_path),
            snapshot_20261222_sha256=os.getenv(SNAPSHOT_20261222_SHA256_ENV),
        )
        cls.engine = prepare_test_database()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.engine.dispose()

    def test_save_api_and_duplicate_prevention_with_real_snapshot(self) -> None:
        """全件保存と再投入の確定後に件数・取得日時を照合し、一覧APIと保存SQL回数も検証すること"""

        timings: dict[str, float] = {}
        expected_count = self.snapshot.fetched_count
        total_pages = (expected_count + _DEFAULT_PAGE_SIZE - 1) // _DEFAULT_PAGE_SIZE
        last_page_start = (total_pages - 1) * _DEFAULT_PAGE_SIZE

        with Session(self.engine) as session:
            self.assertEqual(_row_count(session), 0)
            seed_fixed_categories(session, load_fixed_category_seed())
            _commit_without_exposing_snapshot(session, phase="固定カテゴリ準備")
            initial_before = _row_count(session)
            self.assertEqual(initial_before, 0)
            started_at = perf_counter()
            with count_save_sql_statements(self.engine) as initial_sql_counts:
                first_save_result = _save_without_exposing_snapshot(
                    session,
                    self.snapshot.releases,
                    fetched_at=self.snapshot.fetched_at,
                    phase="初回投入",
                )
            initial_saved_source_urls = [
                release.source_url
                for release in first_save_result.saved_press_releases
            ]
            _commit_without_exposing_snapshot(session, phase="初回投入")
            timings["initial_save"] = perf_counter() - started_at

            self.assertEqual(first_save_result.saved_count, expected_count)
            self.assertEqual(first_save_result.skipped_count, 0)
            _assert_source_url_order(
                initial_saved_source_urls,
                [release.url for release in self.snapshot.releases],
                context="初回保存結果",
            )
            initial_after = _row_count(session)
            self.assertEqual(initial_after, expected_count)
            initial_mismatches = _fetched_at_mismatches(session, self.snapshot.fetched_at)
            self.assertEqual(initial_mismatches, 0)

        ordered_releases = tuple(
            release
            for _, release in sorted(
                enumerate(self.snapshot.releases),
                key=lambda indexed_release: (
                    indexed_release[1].published_at,
                    indexed_release[0],
                ),
                reverse=True,
            )
        )

        def override_get_db_session() -> Iterator[Session]:
            """一覧APIの要求に専用DBへの接続を提供

            Yields:
                要求の処理が終わるまで使う専用DBのSession
            """
            with Session(self.engine) as session:
                yield session

        with (
            patch.dict(
                app.dependency_overrides,
                {
                    **RATE_LIMIT_DEPENDENCY_OVERRIDE,
                    get_db_session: override_get_db_session,
                },
            ),
            TestClient(app) as client,
        ):
            first_page, timings["first_page"] = _timed_get(
                client,
                "/press-releases",
                context="先頭ページ取得",
            )
            self.assertEqual(first_page.status_code, 200)
            first_page_payload = first_page.json()
            self.assertEqual(
                first_page_payload["pagination"],
                {
                    "page": 1,
                    "page_size": _DEFAULT_PAGE_SIZE,
                    "total_items": expected_count,
                    "total_pages": total_pages,
                },
            )
            _assert_item_count(
                first_page_payload["items"],
                _DEFAULT_PAGE_SIZE,
                context="先頭ページ",
            )
            _assert_source_url_order(
                [item["source_url"] for item in first_page_payload["items"]],
                [release.url for release in ordered_releases[:_DEFAULT_PAGE_SIZE]],
                context="先頭ページ",
            )

            last_page, timings["last_page"] = _timed_get(
                client,
                "/press-releases",
                params={"page": total_pages},
                context="最終ページ取得",
            )
            self.assertEqual(last_page.status_code, 200)
            last_page_payload = last_page.json()
            self.assertEqual(
                last_page_payload["pagination"],
                {
                    "page": total_pages,
                    "page_size": _DEFAULT_PAGE_SIZE,
                    "total_items": expected_count,
                    "total_pages": total_pages,
                },
            )
            _assert_item_count(
                last_page_payload["items"],
                expected_count - last_page_start,
                context="最終ページ",
            )
            _assert_source_url_order(
                [item["source_url"] for item in last_page_payload["items"]],
                [release.url for release in ordered_releases[last_page_start:]],
                context="最終ページ",
            )

            after_last_page, _ = _timed_get(
                client,
                "/press-releases",
                params={"page": total_pages + 1},
                context="最終ページ超過取得",
            )
            self.assertEqual(after_last_page.status_code, 200)
            after_last_page_payload = after_last_page.json()
            self.assertEqual(
                after_last_page_payload["pagination"],
                {
                    "page": total_pages + 1,
                    "page_size": _DEFAULT_PAGE_SIZE,
                    "total_items": expected_count,
                    "total_pages": total_pages,
                },
            )
            _assert_item_count(
                after_last_page_payload["items"],
                0,
                context="最終ページ超過",
            )

            matching_releases = tuple(
                release
                for release in ordered_releases
                if _SEARCH_QUERY.casefold() in release.title.casefold()
            )
            search_response, timings["title_search"] = _timed_get(
                client,
                "/press-releases",
                params={"q": _SEARCH_QUERY},
                context="タイトル検索",
            )
            self.assertEqual(search_response.status_code, 200)
            search_payload = search_response.json()
            self.assertEqual(
                search_payload["pagination"]["total_items"],
                len(matching_releases),
            )
            _assert_source_url_order(
                [item["source_url"] for item in search_payload["items"]],
                [release.url for release in matching_releases[:_DEFAULT_PAGE_SIZE]],
                context="タイトル検索",
            )

        with Session(self.engine) as session:
            duplicate_before = _row_count(session)
            self.assertEqual(duplicate_before, expected_count)
            started_at = perf_counter()
            with count_save_sql_statements(self.engine) as duplicate_sql_counts:
                second_save_result = _save_without_exposing_snapshot(
                    session,
                    self.snapshot.releases,
                    fetched_at=self.snapshot.fetched_at,
                    phase="再投入",
                )
            _commit_without_exposing_snapshot(session, phase="再投入")
            timings["duplicate_save"] = perf_counter() - started_at

            self.assertEqual(second_save_result.saved_count, 0)
            self.assertEqual(second_save_result.skipped_count, expected_count)
            duplicate_after = _row_count(session)
            self.assertEqual(duplicate_after, expected_count)
            duplicate_mismatches = _fetched_at_mismatches(session, self.snapshot.fetched_at)
            self.assertEqual(duplicate_mismatches, 0)

        self.assertEqual(initial_sql_counts.select, 2)
        self.assertEqual(initial_sql_counts.press_release_insert, 35)
        self.assertEqual(initial_sql_counts.insert, 35 + initial_sql_counts.classification_insert)
        self.assertEqual(duplicate_sql_counts.select, 0)
        self.assertEqual(duplicate_sql_counts.insert, 35)
        self.assertEqual(duplicate_sql_counts.classification_insert, 0)

        print(
            json.dumps(
                {
                    "fetched_count": self.snapshot.fetched_count,
                    "initial_before_count": initial_before,
                    "initial_saved_count": first_save_result.saved_count,
                    "initial_skipped_count": first_save_result.skipped_count,
                    "initial_after_count": initial_after,
                    "initial_fetched_at_mismatches": initial_mismatches,
                    "duplicate_before_count": duplicate_before,
                    "duplicate_saved_count": second_save_result.saved_count,
                    "duplicate_skipped_count": second_save_result.skipped_count,
                    "database_total_count": duplicate_after,
                    "duplicate_fetched_at_mismatches": duplicate_mismatches,
                    "sql_statement_counts": {
                        "initial": initial_sql_counts.to_json_dict(),
                        "duplicate": duplicate_sql_counts.to_json_dict(),
                    },
                    "search_query": _SEARCH_QUERY,
                    "search_total_items": len(matching_releases),
                    "timings_seconds": {
                        name: round(seconds, 6)
                        for name, seconds in timings.items()
                    },
                },
                ensure_ascii=False,
                sort_keys=True,
            ),
            flush=True,
        )


def _row_count(session: Session) -> int:
    """保存区間の外で記事の総件数を取得

    Args:
        session: テスト専用DBのセッション

    Returns:
        照会時点の記事件数
    """

    return session.execute(text("select count(*) from press_releases")).scalar_one()


def _fetched_at_mismatches(session: Session, expected: datetime) -> int:
    """保存確定後に取得完了日時が異なる記事を集計

    Args:
        session: テスト専用DBのセッション
        expected: 原本に対応する取得完了日時

    Returns:
        取得完了日時の不一致件数
    """

    return session.execute(
        text("select count(*) from press_releases where fetched_at != :expected"),
        {"expected": expected},
    ).scalar_one()


def _save_without_exposing_snapshot(
    session: Session,
    releases: tuple[ScraperCliRelease, ...],
    *,
    fetched_at: datetime,
    phase: str,
) -> PressReleaseSaveResult:
    """失敗時にスナップショットの値を表示せず保存する"""

    try:
        result = save_press_releases(
            session,
            releases,
            fetched_at=fetched_at,
        )
    except Exception as error:
        raise AssertionError(
            f"{phase}に失敗しました: {type(error).__name__}"
        ) from None

    return result


def _commit_without_exposing_snapshot(
    session: Session,
    *,
    phase: str,
) -> None:
    """失敗時にDB例外の詳細を表示せず保存結果をcommit"""

    try:
        session.commit()
    except Exception as error:
        raise AssertionError(
            f"{phase}のcommitに失敗しました: {type(error).__name__}"
        ) from None


def _assert_source_url_order(
    actual: list[str],
    expected: list[str],
    *,
    context: str,
) -> None:
    """不一致時にURLを表示せず順序を検証する"""

    if actual != expected:
        raise AssertionError(
            f"{context}のsource_url順が一致しません。"
        )


def _assert_item_count(
    items: list[object],
    expected_count: int,
    *,
    context: str,
) -> None:
    """不一致時にitem本文を表示せず件数を検証する"""

    if len(items) != expected_count:
        raise AssertionError(
            f"{context}のitems件数が一致しません。"
        )


def _timed_get(
    client: TestClient,
    path: str,
    *,
    params: dict[str, object] | None = None,
    context: str,
):
    started_at = perf_counter()
    try:
        response = client.get(path, params=params)
    except Exception as error:
        raise AssertionError(
            f"{context}に失敗しました: {type(error).__name__}"
        ) from None
    return response, perf_counter() - started_at


if __name__ == "__main__":
    unittest.main()
