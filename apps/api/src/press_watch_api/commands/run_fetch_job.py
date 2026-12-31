"""定期取得の実行モードに応じた接続準備、プロセス管理、結果の報告"""

from collections.abc import Mapping, Sequence
import importlib.util
import io
import os
import sys
import time

from press_watch_api.db_tls import certificate_environment

from ._cli_diagnostics import (
    STDERR_FD,
    DiagnosticParser,
    _DiagnosticStream,
    replace_with_devnull,
    write_nonblocking,
)
from ._fetch_arguments import build_fetch_parser, validate_fetch_args
from ._job_connection import connection_environment
from ._job_lock import lock_worker
from ._job_supervisor import (
    GRACE_SECONDS,
    HEARTBEAT_TIMEOUT,
    RUN_SECONDS,
    SUPERVISOR_FAILURE_REASON,
    supervise_processes,
)
from ._scraper_cli import scraper_is_ready


FETCH_MODULE = 'press_watch_api.commands.fetch_and_save_env_press'


def _dependencies_ready() -> bool:
    """DBドライバー、取得コマンドの依存、scraperの起動環境を接続せずに確認

    Returns:
        必要なモジュールが見つかり、取得コマンドを読み込めてscraperの配置が整っていればTrue
    """
    if not all(importlib.util.find_spec(name) for name in ('psycopg', 'sqlalchemy')):
        return False
    if not scraper_is_ready():
        return False
    try:
        importlib.import_module(FETCH_MODULE)
    except (ImportError, OSError):
        return False
    return True


def _report(reason: str, code: int) -> None:
    """停止処理を遅らせないよう、stderrの空きを待たずに終了理由と終了コードを出力

    Args:
        reason: 固定の終了理由
        code: プロセス終了コード
    """
    message = f'job reason={reason} exit_code={code}\n'
    if sys.stderr is None:
        return
    if isinstance(sys.stderr, io.StringIO):
        sys.stderr.write(message)
        return
    try:
        write_nonblocking(sys.stderr.fileno(), message)
    except (OSError, ValueError):
        # 終了報告は再試行せず、確定した終了コードを維持する。
        pass


def _default_lock_command(expected_identity: tuple[str, str] | None) -> list[str]:
    """定期取得管理コマンドをロック保持モードで起動する引数を組み立て

    Args:
        expected_identity: 診断時に照合するロール名とDB名。通常取得時はNone

    Returns:
        照合条件を含むロック保持プロセスの起動コマンド
    """
    return [
        sys.executable,
        '-m',
        'press_watch_api.commands.run_fetch_job',
        '--lock-worker',
        *(expected_identity or ()),
    ]


def supervise(
    command: Sequence[str],
    environment: Mapping[str, str],
    *,
    lock_command: Sequence[str] | None = None,
    timeout: float = RUN_SECONDS,
    grace: float = GRACE_SECONDS,
    heartbeat_timeout: float = HEARTBEAT_TIMEOUT,
    check_only: bool = False,
    expected_identity: tuple[str, str] | None = None,
) -> int:
    """定期取得のプロセス管理を開始し、終了理由と終了コードを報告

    Args:
        command: 新しいセッションで実行する記事取得・保存コマンドとその引数
        environment: CAファイル指定を含む検証済み接続環境
        lock_command: ロック保持プロセスの起動コマンド。テストで差し替える場合に指定
        timeout: 実行管理の開始からの実行時間上限
        grace: 取得処理のプロセスグループへの停止通知から強制終了までの猶予
        heartbeat_timeout: ロック保持プロセスからの最大無応答時間
        check_only: ロック取得・解放の確認だけを行うか
        expected_identity: 診断時に同じ接続で照合するロール名・DB名

    Returns:
        成功時は0、ロック競合時は3、時間切れは124、
        SIGINTによる中断は130、SIGTERMによる中断は143、その他の異常は1
    """
    reason, code = supervise_processes(
        command,
        environment,
        lock_command=lock_command or _default_lock_command(expected_identity),
        timeout=timeout,
        grace=grace,
        heartbeat_timeout=heartbeat_timeout,
        check_only=check_only,
    )
    _report(reason, code)
    return code


def main(argv: Sequence[str] | None = None) -> int:
    """引数に応じて、準備、DB接続の確認、記事の取得、ロックの保持のいずれかを実行

    接続確認と記事取得では、一時CA証明書の後始末を終えてから結果を報告する。
    後始末に失敗した場合は、設定エラーとして報告する。

    Args:
        argv: プログラム名を除くCLI引数。省略時は起動時の引数を使用

    Returns:
        成功時は0、ロック競合時は3、
        時間切れは124、SIGINTによる中断は130、SIGTERMによる中断は143、その他の異常は1。
        内部のロック保持モードでは引数の数が不正なら2、それ以外はlock_workerの終了コード

    Raises:
        SystemExit: ヘルプ表示は0、引数エラーは2、ヘルプや引数エラーの出力に失敗した場合は1
    """
    started = time.monotonic()
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments[:1] == ['--lock-worker']:
        if len(arguments) not in (1, 3):
            return 2
        expected = (arguments[1], arguments[2]) if len(arguments) == 3 else None
        return lock_worker(expected)
    error_output = sys.stderr
    if error_output is not None and not isinstance(error_output, io.StringIO):
        error_output = _DiagnosticStream(error_output.fileno())
    parser = DiagnosticParser(error_output)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--prepare-only', action='store_true')
    modes.add_argument('--check-db-only', action='store_true')
    parser.add_argument('--expected-db-user')
    parser.add_argument('--expected-db-name')
    options, rest = parser.parse_known_args(arguments)
    expected_identity = None
    if options.check_db_only:
        if not options.expected_db_user or not options.expected_db_name:
            parser.reject(
                '--check-db-only requires --expected-db-user and --expected-db-name',
            )
        expected_identity = (options.expected_db_user, options.expected_db_name)
    elif options.expected_db_user is not None or options.expected_db_name is not None:
        parser.reject('identity expectations require --check-db-only')
    fetch_parser = build_fetch_parser(error_output)
    args = fetch_parser.parse_args(rest)
    validate_fetch_args(fetch_parser, args)
    if args.archive_month_limit is not None and args.archive_month_limit < 0:
        fetch_parser.reject('--archive-month-limit must be greater than or equal to 0.')
    if (
        args.from_file is not None
        and args.archive_month_limit is not None
        and args.archive_month_limit > 0
    ):
        fetch_parser.reject('--from-file cannot be used with --archive-month-limit.')
    if options.prepare_only:
        if not _dependencies_ready():
            _report('dependencies_missing', 1)
            return 1
        _report('prepared acquisition=false', 0)
        return 0
    try:
        env = connection_environment(os.environ)
        # 子プロセスがDB接続を使い終えるまで、一時的なCA証明書を残す。
        with certificate_environment():
            env['PGSSLROOTCERT'] = os.environ['PGSSLROOTCERT']
            try:
                fetch_command = [sys.executable, '-m', FETCH_MODULE, *rest]
                reason, code = supervise_processes(
                    fetch_command,
                    env,
                    lock_command=_default_lock_command(expected_identity),
                    check_only=options.check_db_only,
                    timeout=max(0, RUN_SECONDS - (time.monotonic() - started)),
                )
            except Exception:
                reason, code = SUPERVISOR_FAILURE_REASON, 1
    except Exception:
        reason, code = 'configuration_failed', 1
    _report(reason, code)
    return code


if __name__ == '__main__':
    try:
        if sys.stderr is None or sys.argv[1:2] == ['--lock-worker']:
            replace_with_devnull(STDERR_FD)
        raise SystemExit(main())
    except OSError:
        raise SystemExit(1) from None
