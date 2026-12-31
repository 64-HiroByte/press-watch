import argparse
from collections.abc import Sequence
import sys
from pathlib import Path
from typing import TextIO

from integration_tests import run as integration_runner
from integration_tests.database import (
    TEST_DATABASE_PASSWORD_ENV,
    TEST_DATABASE_URL_ENV,
)
from integration_tests.real_snapshot_validation import (
    SnapshotValidationError,
    ValidatedSnapshot,
    load_validated_snapshot,
)


EXPECTED_SNAPSHOT_COUNT = 34_421
EXPECTED_SNAPSHOT_SHA256 = (
    "742ec50a03c4b69e8fc88fccd8a95856a94a18d895717c9a6834bcae144d3939"
)
SNAPSHOT_FETCHED_AT_TEXT = "2026-08-29T13:45:27.408274Z"
REAL_SNAPSHOT_PATH_ENV = "PRESSWATCH_REAL_SNAPSHOT_PATH"
SNAPSHOT_20261222_SHA256_ENV = "PRESSWATCH_SNAPSHOT_20261222_SHA256"


def load_real_snapshot(
    snapshot_path: Path, *, snapshot_20261222_sha256: str | None
) -> ValidatedSnapshot:
    """Compose起動前と統合テストで同じ原本の検証条件を適用

    Args:
        snapshot_path: 検証する取得済みJSONのパス
        snapshot_20261222_sha256: 2026年12月22日取得分の保全記録と照合したSHA-256。
            初回の原本を使う場合はNone

    Returns:
        選択した原本の取得完了日時と保存用データを含む検証結果

    Raises:
        SnapshotValidationError: 照合値が空、または入力が検証条件を満たさない場合
    """

    if snapshot_20261222_sha256 is not None:
        if not snapshot_20261222_sha256:
            raise SnapshotValidationError("2026年12月22日取得分のSHA-256が未指定です。")
        return load_validated_snapshot(
            snapshot_path,
            expected_count=34_797,
            expected_sha256=snapshot_20261222_sha256,
            fetched_at_text="2026-12-22T02:57:21.955441Z",
        )
    return load_validated_snapshot(
        snapshot_path,
        expected_count=EXPECTED_SNAPSHOT_COUNT,
        expected_sha256=EXPECTED_SNAPSHOT_SHA256,
        fetched_at_text=SNAPSHOT_FETCHED_AT_TEXT,
    )


def main(
    argv: Sequence[str] | None = None,
    *,
    stderr: TextIO | None = None,
) -> int:
    """初回または2026年12月22日に取得した原本を検証後に専用DBを起動

    Args:
        argv: プログラム名を除くCLI引数
        stderr: 入力検証エラーの出力先

    Returns:
        実データ検証とCompose停止処理を含む終了コード
    """

    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument(
        "--snapshot-2026-12-22",
        action="store_true",
        help=(
            "2026年12月22日の全月取得JSONを検証。"
            f"環境変数 {SNAPSHOT_20261222_SHA256_ENV} が必要"
        ),
    )
    parser.add_argument("snapshot_path", type=Path)
    args = parser.parse_args(argv)
    error_output = stderr or sys.stderr

    test_environment = integration_runner._sanitized_test_environment()
    if args.snapshot_2026_12_22:
        snapshot_20261222_sha256 = test_environment.get(SNAPSHOT_20261222_SHA256_ENV, "")
    else:
        test_environment.pop(SNAPSHOT_20261222_SHA256_ENV, None)
        snapshot_20261222_sha256 = None
    try:
        load_real_snapshot(
            args.snapshot_path,
            snapshot_20261222_sha256=snapshot_20261222_sha256,
        )
    except SnapshotValidationError as exc:
        print(f"入力検証に失敗しました: {exc}", file=error_output)
        return 1

    test_environment.pop(TEST_DATABASE_PASSWORD_ENV, None)
    test_environment.pop(TEST_DATABASE_URL_ENV, None)
    test_environment[REAL_SNAPSHOT_PATH_ENV] = str(args.snapshot_path.resolve())
    return integration_runner._run_with_local_postgresql(
        integration_runner._local_test_environment(test_environment)
    )


if __name__ == "__main__":
    raise SystemExit(main())
