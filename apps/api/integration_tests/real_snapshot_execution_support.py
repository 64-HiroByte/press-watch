"""実データ統合テストで記事や応答の内容を失敗時の診断に含めないための補助処理"""

from datetime import datetime
from time import perf_counter

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from press_watch_api.commands._scraper_cli import ScraperCliRelease
from press_watch_api.services.press_release_save import (
    PressReleaseSaveResult,
    save_press_releases,
)


def _save_without_exposing_snapshot(
    session: Session,
    releases: tuple[ScraperCliRelease, ...],
    *,
    fetched_at: datetime,
    phase: str,
) -> PressReleaseSaveResult:
    """commitを呼び出し元に任せ、スナップショットの記事を保存

    Args:
        session: テスト専用DBのセッション
        releases: 検証済みの原本から読み込んだ記事
        fetched_at: 原本の取得完了日時
        phase: 診断に表示できる固定の投入区分

    Returns:
        保存処理が返した結果そのもの

    Raises:
        AssertionError: 保存に失敗した場合に投入区分と例外の型名だけを報告
    """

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
    """DB例外の詳細を表示せずに変更を確定

    Args:
        session: 変更を確定するテスト専用DBのセッション
        phase: 診断に表示できる固定の作業名

    Raises:
        AssertionError: commitに失敗した場合に作業名と例外の型名で報告
    """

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
    """URLを診断に含めずに記事の順序を検証

    Args:
        actual: 保存結果または一覧APIから得た記事URLの並び
        expected: 原本から求めた記事URLの並び
        context: 診断に表示できる固定の検証対象名

    Raises:
        AssertionError: URLの内容または順序が異なる場合
    """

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
    """記事の内容を診断に含めずに一覧の件数を検証

    Args:
        items: 一覧APIが返した記事
        expected_count: 対象ページで期待する記事数
        context: 診断に表示できる固定の検証対象名

    Raises:
        AssertionError: 記事件数が期待値と異なる場合
    """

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
    """一覧APIの取得時間を計測し、失敗時に応答の内容を伏せて報告

    Args:
        client: 一覧APIを呼び出すテストクライアント
        path: 取得先のパス
        params: ページ指定や検索条件、省略時はNone
        context: 診断に表示できる固定の操作名

    Returns:
        取得した応答そのものと取得にかかった秒数の組

    Raises:
        AssertionError: 取得に失敗した場合に操作名と例外の型名で報告
    """

    started_at = perf_counter()
    try:
        response = client.get(path, params=params)
    except Exception as error:
        raise AssertionError(
            f"{context}に失敗しました: {type(error).__name__}"
        ) from None
    return response, perf_counter() - started_at
