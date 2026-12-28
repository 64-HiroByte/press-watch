"""差分取得に使う対象期間の決定と既知URLの取得"""

from datetime import date

from sqlalchemy.orm import Session

from press_watch_api.repositories.press_release import (
    get_latest_press_release_published_at,
    list_press_release_source_urls_published_from,
)


def list_known_release_urls_for_crawl(
    session: Session,
    *,
    month_count: int,
) -> tuple[str, ...]:
    """差分取得の既知URLとして直近の保存済みURLを取得

    Args:
        session: 取得に使うSQLAlchemyセッション
        month_count: 最新公開月を含めて取得する月数

    Returns:
        対象期間の取得済みURLを記事ID順に並べたタプル。記事がない場合は空タプル

    Raises:
        ValueError: 月数が0以下または日付範囲を超える場合
    """

    if month_count <= 0:
        raise ValueError("month_count must be positive")

    latest_published_at = get_latest_press_release_published_at(session)
    if latest_published_at is None:
        return ()

    published_from = _month_window_start(
        latest_published_at,
        month_count,
    )
    return list_press_release_source_urls_published_from(
        session,
        published_from,
    )


def _month_window_start(
    latest_published_at: date,
    month_count: int,
) -> date:
    """最新公開月を含む月範囲の開始日を算出

    Args:
        latest_published_at: 保存済み報道発表の最新公開日
        month_count: 最新公開月を含める月数

    Returns:
        月範囲の最初の月の1日

    Raises:
        ValueError: 算出結果がPythonの日付範囲より前になる場合
    """

    month_index = (
        latest_published_at.year * 12
        + latest_published_at.month
        - month_count
    )
    if month_index < 12:
        raise ValueError("month_count exceeds the supported date range")
    year, zero_based_month = divmod(month_index, 12)
    return date(year, zero_based_month + 1, 1)
