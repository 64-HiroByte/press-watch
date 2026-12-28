"""解析時に警告を発生させ、scraperのプロセス入口を実行"""

import runpy
import warnings
from unittest.mock import patch

from press_watch_scraper import _env_press_html


WARNING_MESSAGE = 'dummy-private-warning'
parse_press_releases = _env_press_html.parse_press_releases


def parse_with_warning(html: str, base_url: str) -> list[_env_press_html.PressRelease]:
    """警告を発生させてから通常のHTML解析を実行

    Args:
        html: 解析対象のHTML
        base_url: 相対URLを解決する起点

    Returns:
        HTMLから抽出した報道発表
    """
    warnings.warn(WARNING_MESSAGE, stacklevel=2)
    return parse_press_releases(html, base_url=base_url)


if __name__ == '__main__':
    warnings.simplefilter('always')
    with patch.object(_env_press_html, 'parse_press_releases', side_effect=parse_with_warning) as parse:
        try:
            runpy.run_module('press_watch_scraper', run_name='__main__', alter_sys=True)
        finally:
            parse.assert_called_once()
