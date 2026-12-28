"""報道発表の保存時に適用する入力規約を検証"""

from datetime import UTC, date, datetime, timedelta, timezone
import unittest

from pydantic import ValidationError

from press_watch_api.schemas.press_release_create import PressReleaseCreate
from api_test_constants import ENV_PRESS_RELEASE_URL_1 as SOURCE_URL_1


class PressReleaseCreateSchemaTest(unittest.TestCase):
    """報道発表保存DTOのテスト"""

    def test_press_release_create_requires_timezone_aware_fetched_at(
        self,
    ) -> None:
        """取得日時にtimezone naiveな値を許可しないこと"""

        with self.assertRaises(ValidationError):
            PressReleaseCreate(
                title="報道発表",
                source_url=SOURCE_URL_1,
                published_at=date(2026, 5, 26),
                source_categories=["総合政策"],
                fetched_at=datetime(2026, 5, 26, 10, 0),
            )

    def test_press_release_create_normalizes_fetched_at_to_utc(self) -> None:
        """UTC+9の19時をUTCの10時に変換し、空の取得元カテゴリをNoneにすること"""

        fetched_at = datetime(
            2026,
            5,
            26,
            19,
            0,
            tzinfo=timezone(timedelta(hours=9)),
        )

        dto = PressReleaseCreate(
            title="報道発表",
            source_url=SOURCE_URL_1,
            published_at=date(2026, 5, 26),
            source_categories=[],
            fetched_at=fetched_at,
        )

        self.assertEqual(dto.fetched_at, datetime(2026, 5, 26, 10, 0, tzinfo=UTC))
        self.assertEqual(dto.fetched_at.utcoffset(), timedelta(0))
        self.assertIsNone(dto.source_categories)

    def test_press_release_create_rejects_empty_required_text(self) -> None:
        """必須文字列に空文字列を許可しないこと"""

        with self.assertRaises(ValidationError):
            PressReleaseCreate(
                title="  ",
                source_url=SOURCE_URL_1,
                published_at=date(2026, 5, 26),
                source_categories=["総合政策"],
                fetched_at=datetime(2026, 5, 26, 10, 0, tzinfo=UTC),
            )

    def test_press_release_create_rejects_invalid_source_url(self) -> None:
        """保存対象のASCII HTTP(S) URI以外を許可しないこと"""

        cases = (
            ("", "must not be empty"),
            ("ftp://example.com/press/1", "unsupported_scheme"),
            (
                "https://user:password@example.com/press/1",
                "credentials_not_allowed",
            ),
            (
                "https://example.com/press/invalid path.html",
                "unsafe_character",
            ),
            (
                "https://example.com/press/invalid<path.html",
                "unsafe_character",
            ),
            (
                "https://example.com/press/invalid\\path.html",
                "unsafe_character",
            ),
            (
                "https://example.com/press/invalid%ZZpath.html",
                "invalid_percent_escape",
            ),
            (
                "https://example.com/press/日本語.html",
                "non_ascii_character",
            ),
            (
                "https://exa%20mple.com/press/1",
                "invalid_host_or_port",
            ),
            (
                "https://example.com:invalid/press/1",
                "invalid_host_or_port",
            ),
        )

        for source_url, reason in cases:
            with self.subTest(source_url=source_url):
                with self.assertRaises(ValidationError) as raised:
                    PressReleaseCreate(
                        title="報道発表",
                        source_url=source_url,
                        published_at=date(2026, 5, 26),
                        source_categories=["総合政策"],
                        fetched_at=datetime(
                            2026,
                            5,
                            26,
                            10,
                            0,
                            tzinfo=UTC,
                        ),
                    )
                self.assertIn(reason, str(raised.exception))

    def test_press_release_create_accepts_percent_encoded_unicode_url(
        self,
    ) -> None:
        """percent encode済みの日本語パスをURIとして許可すること"""

        source_url = (
            "https://example.com/press/"
            "%E6%97%A5%E6%9C%AC%E8%AA%9E.html"
        )

        dto = PressReleaseCreate(
            title="報道発表",
            source_url=source_url,
            published_at=date(2026, 5, 26),
            source_categories=["総合政策"],
            fetched_at=datetime(2026, 5, 26, 10, 0, tzinfo=UTC),
        )

        self.assertEqual(dto.source_url, source_url)
