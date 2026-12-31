"""定期取得のDBセッションロックの保持と親プロセスへの状態通知"""

import os
import socket

from sqlalchemy.engine import make_url

from press_watch_api.config import DATABASE_URL_ENV


LOCK_KEY = 0x5052455353574154
HEARTBEAT_SECONDS = 5

# ロックを保持する接続の待ち時間は、保存用の接続とは別に設定する。
_CONNECT_TIMEOUT_SECONDS = 5
_STATEMENT_TIMEOUT_MS = 5_000
_LOCK_TIMEOUT_MS = 5_000


def lock_worker(expected_identity: tuple[str, str] | None = None) -> int:
    """同じDB接続でロックを保持し、定期的に接続を確認する子プロセス

    Args:
        expected_identity: 診断時に照合するロール名・DB名、取得時はNone

    Returns:
        競合または正常な解放は0、主体の不一致・接続・通信・監視エラーは1
    """
    import psycopg

    channel = None
    try:
        fd = int(os.environ['PRESSWATCH_LOCK_FD'])
        if fd < 3:
            return 1
        channel = socket.socket(fileno=fd)
        channel.settimeout(HEARTBEAT_SECONDS)
        url = make_url(os.environ[DATABASE_URL_ENV])
        with psycopg.connect(
            host=url.host,
            port=url.port or 5432,
            dbname=url.database,
            user=url.username,
            password=url.password,
            sslmode='verify-full',
            sslrootcert=os.environ['PGSSLROOTCERT'],
            connect_timeout=_CONNECT_TIMEOUT_SECONDS,
            options=(
                f'-c statement_timeout={_STATEMENT_TIMEOUT_MS} '
                f'-c lock_timeout={_LOCK_TIMEOUT_MS}'
            ),
            autocommit=True,
        ) as connection:
            if expected_identity is not None:
                actual = connection.execute(
                    'SELECT current_user, current_database()',
                ).fetchone()
                if actual != expected_identity:
                    channel.send(b'failed')
                    return 1
            locked = connection.execute(
                'SELECT pg_try_advisory_lock(%s)',
                (LOCK_KEY,),
            ).fetchone()[0]
            channel.send(b'locked' if locked else b'conflict')
            if not locked:
                return 0
            while True:
                try:
                    message = channel.recv(100)
                    if message == b'stop' or not message:
                        return 0
                except TimeoutError:
                    connection.execute('SELECT 1').fetchone()
                    channel.send(b'alive')
    except Exception:
        try:
            if channel is not None:
                channel.send(b'failed')
        except OSError:
            # 親プロセスに通知できなくても、終了コードで失敗を伝える。
            pass
        return 1
    finally:
        if channel is not None:
            channel.close()
