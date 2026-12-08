"""scraper unittestで共有するテスト用URLと診断の合成値"""

EXAMPLE_BASE_URL = 'https://example.com'
EXAMPLE_INDEX_URL = f'{EXAMPLE_BASE_URL}/press/index.html'
MAY_ARCHIVE_PATH = '/press/202605.html'
EXAMPLE_MAY_ARCHIVE_URL = f'{EXAMPLE_BASE_URL}{MAY_ARCHIVE_PATH}'
EXAMPLE_APRIL_ARCHIVE_URL = f'{EXAMPLE_BASE_URL}/press/202604.html'
EXAMPLE_MAY_RELEASE_URL = f'{EXAMPLE_BASE_URL}/press/may.html'
ENV_HOST = 'www.env.go.jp'
ENV_ORIGIN_URL = f'https://{ENV_HOST}'

DIAGNOSTIC_USERNAME = 'review-user'

# HTML解析でCR・CRLFはLFとなる。診断では解析後の制御文字をエスケープ表記で保持する。
DIAGNOSTIC_HTML_URL_PREFIX_CASES = (
    ('https://', 'https://'),
    ('//', '//'),
    ('HTTP://', 'HTTP://'),
    ('https:/\n/', r'https:/\n/'),
    ('https:/\r/', r'https:/\n/'),
    ('https:/\t/', r'https:/\t/'),
    ('http:\t//', r'http:\t//'),
    ('/\r\n/', r'/\n/'),
    ('h\tt\nt\rps:\r/\t/', r'h\tt\nt\nps:\n/\t/'),
)
