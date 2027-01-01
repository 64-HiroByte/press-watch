"""定期取得用のDB接続条件の検証と子プロセス環境の構築"""

from collections.abc import Mapping

from sqlalchemy.engine import make_url

from press_watch_api.config import DATABASE_URL_ENV


# 保存用の接続では、接続待ちの秒数もURLのクエリに文字列で渡す。
_CONNECT_TIMEOUT_SECONDS = '5'
_STATEMENT_TIMEOUT_MS = 30_000
_LOCK_TIMEOUT_MS = 5_000


def connection_environment(environment: Mapping[str, str]) -> dict[str, str]:
    """対象URLのTLS指定を検証し、親プロセスのlibpq設定を取り除いた接続環境を生成

    Args:
        environment: 明示された対象URLとCAを含む継承元環境

    Returns:
        対象URL、CA、接続待ち・SQL待ちの上限を設定した子プロセス環境

    Raises:
        ValueError: CAまたはDirect接続用URLの形式・接続情報・TLS指定が不適切な場合
    """
    if not environment.get('PRESSWATCH_DB_CA_CERT', '').strip():
        raise ValueError('job CA is required')

    invalid_url_message = 'job requires a Direct URL with only sslmode=verify-full'
    database_url = environment.get(DATABASE_URL_ENV, '')
    try:
        url = make_url(database_url)
    except Exception:
        url = None
    if url is None:
        raise ValueError(invalid_url_message)

    if url.drivername not in ('postgresql', 'postgresql+psycopg'):
        raise ValueError(invalid_url_message)

    host = url.host
    if not host or host.startswith(('/', '@')) or ',' in host or 'pooler' in host.lower():
        raise ValueError(invalid_url_message)

    if not (url.username and url.password and url.database):
        raise ValueError(invalid_url_message)

    if set(url.query) != {'sslmode'} or url.query['sslmode'] != 'verify-full':
        raise ValueError(invalid_url_message)

    env = {
        key: value
        for key, value in environment.items()
        if not key.startswith('PG')
        and key not in (DATABASE_URL_ENV, 'PRESSWATCH_LOCK_FD')
    }
    url = url.set(drivername='postgresql+psycopg').update_query_dict(
        {
            'connect_timeout': _CONNECT_TIMEOUT_SECONDS,
            'options': (
                f'-c statement_timeout={_STATEMENT_TIMEOUT_MS} '
                f'-c lock_timeout={_LOCK_TIMEOUT_MS}'
            ),
        }
    )
    env[DATABASE_URL_ENV] = url.render_as_string(hide_password=False)
    return env
