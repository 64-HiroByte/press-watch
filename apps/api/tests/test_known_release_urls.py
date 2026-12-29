"""差分取得に渡す既知URLと検索期間を検証"""

from datetime import date
import unittest
from unittest.mock import Mock

from sqlalchemy.orm import Session

from press_watch_api.services.known_release_urls import list_known_release_urls_for_crawl
from api_test_constants import (
    ENV_PRESS_RELEASE_URL_1 as SOURCE_URL_1,
    ENV_PRESS_RELEASE_URL_2 as SOURCE_URL_2,
)


class KnownReleaseUrlsTest(unittest.TestCase):
    """Sessionを模擬して期間の下限、返却URL、照会を省く条件を確認"""

    def test_list_known_release_urls_for_crawl_uses_latest_three_months(
        self,
    ) -> None:
        """最新公開月を含む直近3か月のsource_urlを返すこと"""

        session = Mock(spec=Session)
        session.scalar.return_value = date(2026, 7, 25)
        session.scalars.return_value = [SOURCE_URL_1, SOURCE_URL_2]

        source_urls = list_known_release_urls_for_crawl(
            session,
            month_count=3,
        )

        self.assertEqual(source_urls, (SOURCE_URL_1, SOURCE_URL_2))
        session.scalar.assert_called_once()
        session.scalars.assert_called_once()
        statement = session.scalars.call_args.args[0]
        self.assertIn(date(2026, 5, 1), statement.compile().params.values())

    def test_list_known_release_urls_for_crawl_handles_year_boundary(
        self,
    ) -> None:
        """最新公開月から3か月分を年またぎで計算すること"""

        session = Mock(spec=Session)
        session.scalar.return_value = date(2026, 1, 15)
        session.scalars.return_value = [SOURCE_URL_1]

        urls = list_known_release_urls_for_crawl(session, month_count=3)

        self.assertEqual(urls, (SOURCE_URL_1,))
        session.scalar.assert_called_once()
        session.scalars.assert_called_once()
        statement = session.scalars.call_args.args[0]
        self.assertIn(date(2025, 11, 1), statement.compile().params.values())

    def test_list_known_release_urls_for_crawl_returns_empty_for_empty_db(
        self,
    ) -> None:
        """保存済み報道発表がない場合は空のタプルを返すこと"""

        session = Mock(spec=Session)
        session.scalar.return_value = None

        source_urls = list_known_release_urls_for_crawl(
            session,
            month_count=3,
        )

        self.assertEqual(source_urls, ())
        session.scalar.assert_called_once()
        session.scalars.assert_not_called()

    def test_list_known_release_urls_for_crawl_rejects_non_positive_month_count(
        self,
    ) -> None:
        """既知URLの取得月数に0以下を許可しないこと"""

        for month_count in (0, -1):
            with self.subTest(month_count=month_count):
                session = Mock(spec=Session)
                with self.assertRaisesRegex(ValueError, "month_count must be positive"):
                    list_known_release_urls_for_crawl(session, month_count=month_count)
                session.scalar.assert_not_called()
                session.scalars.assert_not_called()

    def test_list_known_release_urls_for_crawl_rejects_date_range_overflow(
        self,
    ) -> None:
        """Pythonの日付範囲を超える月数を拒否すること"""

        session = Mock(spec=Session)
        session.scalar.return_value = date(1, 1, 1)

        with self.assertRaisesRegex(
            ValueError,
            "month_count exceeds the supported date range",
        ):
            list_known_release_urls_for_crawl(session, month_count=2)

        session.scalar.assert_called_once()
        session.scalars.assert_not_called()
