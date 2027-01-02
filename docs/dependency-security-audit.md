# 依存ライブラリの再監査記録

2027年1月2日（日本時間）に、[初回の65件](dependency-security.md#初回の勧告一覧)をすべて確認し、開発元の公開勧告から93件、通常リリースから1件を追加した。
固定版に該当する勧告は合計159件で、公開サービスで悪用可能な件数はこの集計からは分からない。
追加分には初回以前から公表されていたものも含む。
この調査では依存を変更しておらず、解消済みとしたものはない。

| 対象 | 初回を再確認 | 追加 | 合計 | 先に確認すること |
| --- | ---: | ---: | ---: | --- |
| Python | 26 | 31 | 57 | 内部APIの直接要求と、外部HTMLを読む取得ジョブ |
| pnpm本体 | 1 | 0 | 1 | 依存を再解決する前に修正版を用意する |
| Webの通常依存から到達 | 2 | 1 | 3 | BabelのJSX変換を含むビルド経路 |
| Webの開発専用 | 36 | 62 | 98 | shadcnのCLIを使う前に親依存と修正版を確認する |

## 照合範囲

基準は [d8af7c1](https://github.com/64-HiroByte/press-watch/commit/d8af7c1f2aae28c5a525b52e3e132f6de1a944b4)。
初回の [main](https://github.com/64-HiroByte/press-watch/commit/19734809c3a6a06ffc5737fb963212ed52344993) から計画と進捗表だけが変わった。
次回は[継続監査の手順](dependency-security.md#継続監査の手順)で同じ単位を比較する。

| ファイル | 抽出した名前と版 | SHA-256 |
| --- | --- | --- |
| [API](../apps/api/uv.lock) | 外部50組 | `5cd7e3d322452c69b8a128d26c662f38d1ad5510ee059d481a70a66751ff875a` |
| [scraper](../packages/scraper/uv.lock) | 外部4組、うちtyping-extensionsをAPIと共有 | `dd110ed26cb2d5cdce8a655a40586f7a727e6fc8f2de8bd701b58431b450abe7` |
| [pnpm](../pnpm-lock.yaml) | 本体とOS別バイナリ15組、ワークスペース491組 | `9c5c9381476e2738b0a4fb9adf525d9a4c2a359c1963971ca9ed08309a0f6a6f` |

Python標準のtomllibとRubyのYAML.load_streamで読み、ローカルプロジェクト2件を除いた。
pnpmの両文書でpackagesと、ピア依存の組み合わせを除いたsnapshotsのキーが一致した。
任意・OS別を含め、起点から到達しなかった固定版はない。
491組のうち通常のみ72組、通常と開発の両方51組、開発のみ368組だった。

### 情報源ごとの結果

公表日の下限を設けず、OSVとGitHubには固定版559組とDockerのuv 0.13.11を照会した。
外部パッケージの照会には公開名・版・エコシステムだけを使った。
表の応答数は通信回数ではなく確認した対象数で、再試行は重複させていない。

| 情報源 | 照会対象と応答 | 判定 |
| --- | --- | --- |
| [OSV](https://api.osv.dev/v1/querybatch) | 560組中560組、詳細82 ID中82件 | GHSA 64件と同じ勧告のPYSEC 18件。semverの2版をまとめてPython 25件、npm 39件 |
| [GitHub Advisory Database](https://github.com/advisories) | 560組中560組。reviewed、unreviewed、malwareの各区分と個別IDを照合 | 版指定で63件、Makoの表記を補正して64件。FastAPIと開発元の追加93件は個別IDでも掲載を確認できず、PyYAMLの1件はCVE検索で特定 |
| [PyPI](https://pypi.org/) | uvを含む54組中54組 | 別名統合後23件。FastAPI、Mako、python-multipartのGHSA-vffw-93wf-4j4qは版別応答に含まれなかった |
| [npm](https://registry.npmjs.org/) | 506組中506組 | 配布版と開発元を確認。tw-animate-css 1.4.0の保守終了表示は勧告に加算しない |
| 開発元のGitHub Security Advisories | 開発元・CIツールなど346参照の全ページに応答（移転先が同じものを含む） | 初回63件と追加93件。source-map-jsとzodは共通DBを根拠とした |
| 通常リリース | 同じ346参照の全ページに応答。271参照に20,475件、75参照は公開リリースなし | タイトルと本文の検索で118参照の1,710件が該当。個別のタグと勧告を突き合わせ、PyYAMLを追加 |

固定版の一括照会は失敗・未照会とも0組。
照会開始時の名前解決失敗は接続可能な環境で再照会し、開発元の旧名・誤った参照先5件は配布情報などから正式な参照先に修正した。
PythonはPyPIの配布名でも再照会し、7組の表記差を確認した。
開発元は配布メタデータのリポジトリを起点に、移転・欠落分を公式資料で補い、ランタイムやCIツールも加えた。
Beautiful SoupはGitHubの勧告一覧に含めず、[配布元](https://pypi.org/project/beautifulsoup4/4.14.3/)と両DB、[4.15.0の公式告知](https://groups.google.com/g/beautifulsoup/c/61r4yAKRY4g)で確認した。
当該告知の数値文字参照による異常終了はhtml.parser向けで、現在のlxml経路とは異なる。

通常リリースは初めに勧告の該当先や主要ツールなど50参照で直近の安定版を確認し、続いて全346参照でプレリリースを含む履歴全体を検索した。
この集合の取得失敗・未照会はともに0参照である。
CVE、GHSA、security、bypass、injection、quadratic、無限ループや認可、情報漏えい等を示す英語表現を検索し、候補を絞って固定版や利用機能と照合した。
全本文の目視確認はしておらず、検索語を含まない修正、GitHub Releases以外にだけ載る修正、版を明示しない告知は見落とす可能性がある。
公開リリースがない場合も開発元の勧告と配布元の確認を省かない。
共通DBの個別IDが404の場合は開発元の公開状況と一括検索結果を突き合わせ、掲載を確認できなかった記録を残した。
通信障害や権限エラーはこの判定に含めない。

### 初回との差異と判定方法

- [Mako](https://github.com/advisories/GHSA-5639-2j2p-m4mx) はGitHubの版指定で `mako` では返らず、`Mako` と個別IDで確認した。
- [FastAPI](https://github.com/fastapi/fastapi/security/advisories/GHSA-f56c-v883-vx8r) は開発元の本文で0.123.2以上0.163.2未満が対象であり、0.136.0を含む。
  版の検索結果だけで除外しない。
- 開発元の公開済み勧告をページ末尾まで読み、取り下げ、別系列、対象外の固定版、同じIDの重複を除いた。
  例えばsysteminformationのGHSA-pvj6-666g-vrj8は5系と6系を重ねず、5系の修正を追う。
  版の上限がない古い記録は修正系列と通常リリースを確認した。
  Next.jsの9月分は[16.3.8](https://github.com/vercel/next.js/releases/tag/v16.3.8)、12月分は[16.5.2](https://github.com/vercel/next.js/releases/tag/v16.5.2)に修正がある。
- lxmlの[XPath](https://github.com/lxml/lxml/security/advisories/GHSA-p8vp-2pg3-qf7w)、[外部DTD](https://github.com/lxml/lxml/security/advisories/GHSA-27mw-m39x-fm32)、[内部実体](https://github.com/lxml/lxml/security/advisories/GHSA-59qx-3jjv-x996)は対象版欄が6.1.3で、6.1.0への適用は未確認。
  159件の外で追跡し、[6.2.0の修正](https://lxml.de/changes-6.2.0.html)と実際のwheel内のlibxml2を更新時に照合する。
  現在はBeautiful SoupのHTML解析で、直接のXPath・XMLイベント処理は確認していない。

## 導入経路と対応判断

以下の判断は後掲の同じパッケージの全IDに適用する。
159件はすべて更新対象とし、互換性、配布状況、新規勧告、全経路と本番反映は更新作業で再確認する。
修正欄は個々の勧告の候補で、採用版を確定するものではない。
現在の使い方で到達しにくい処理も、公開条件やツールの使い方が変われば再評価する。

導入経路は、ルートから固定版まで同じノードを繰り返さずにたどったパッケージ列で数えた。
Pythonは指定されたextraを展開し、同じ列の重複を除いた。
pnpmはimportersの依存区分を分け、snapshotsで通常・任意の辺をたどった。
同じ版への複数経路を含むため、件数は勧告数とは一致しない。

### Pythonの16パッケージ、42経路

| 固定版 | 経路数と主な導入元 | 到達性と更新時の判断 |
| --- | --- | --- |
| fastapi 0.136.0 | 1、API直接 | [一覧API](../apps/api/src/press_watch_api/routers/press_releases.py)がクエリを読む。[Webの検証](../apps/web/lib/press-release-query.ts)と[転送](../apps/web/lib/press-releases-api.ts)でカテゴリ20と他4項目までに絞る。内部から直接届く要求には効かないため優先する |
| starlette 1.3.1 | 1、FastAPI | [固定ルート](../apps/api/src/press_watch_api/main.py)でもパス照合は通る。末尾改行による一致を確認する。複合パス、フォーム受付、Windowsの静的配信は使っていない |
| pydantic 2.13.2 | 4、FastAPI・CLI・追加型・設定 | スキーマを利用する。外部JSONの追加キー、複数ホストのURL、分数を受ける公開ルートは確認できず、更新後も入力の拒否条件を確認する |
| anyio 4.13.0 | 6、Starlette・HTTPX・watchfiles | 非同期基盤。外部のパスを単一コマンドにした起動、プロセスプール、利用者指定の国際化ドメインへの接続は確認できず。[4.17.0](https://github.com/agronholm/anyio/releases/tag/4.17.0)でプロセス起動の修正も確認する |
| idna 3.11 | 10、APIのAnyIO・HTTPX・email-validator | [API](../apps/api/src/press_watch_api/)に利用者指定のホスト名やメールアドレスをこれらのライブラリに渡す処理は確認できず。外部URLの受付やメール検証を追加する前に再評価する |
| dnspython 2.8.0 | 2、email-validator | メール配送先のDNS検証は公開APIにない |
| python-multipart 0.0.26 | 1、FastAPI standard | GET中心でフォームやファイルを受け付けない。受付追加前に境界処理と保存先を確認する |
| python-dotenv 1.2.2 | 4、Uvicorn・設定 | シェル向け一覧を評価する処理は確認できず。CLIの出力を実行しない |
| pyyaml 6.0.3 | 3、Uvicorn | APIに利用者のYAMLを読み込む経路は確認できず。設定ファイルを外部から受け取らず、6.0.5以降で確認する |
| websockets 16.0 | 3、Uvicorn | WebSocketルートはない。[API起動](../infra/docker/python.Dockerfile)時のプロトコル処理まで無効とは判断せず、接続の受け付けを確認する |
| urllib3 2.6.3 | 1、FastAPI CLI → cloud CLI → sentry-sdk | APIからのSDKの明示的な初期化は確認できず。転送、圧縮応答、プロキシの設定時に見直す。別環境の[取得処理](../packages/scraper/src/press_watch_scraper/_env_press_http.py)は標準urllibを使う |
| mako 1.3.12 | 1、Alembic | Windowsで利用者指定テンプレートを探索する構成はない。移行手順を検証する |
| pydantic-settings 2.13.1 | 1、FastAPI standard | 入れ子の秘密情報ディレクトリを外部指定する経路は確認できず。合成設定で検証する |
| sqlalchemy 2.0.49 | 2、直接・Alembic | [検索処理](../apps/api/src/press_watch_api/repositories/)は固定の識別子を使う。入力を識別子にしないことを維持し、移行処理も検証する |
| soupsieve 2.8.3 | 1、Beautiful Soup | [抽出処理](../packages/scraper/src/press_watch_scraper/_env_press_html.py)は固定セレクター。外部HTMLの深さとキャッシュ保持には注意し、特に全月保存前に更新する。任意の疑似クラス・属性式は受け取らない |
| lxml 6.1.0 | 1、scraper直接 | 同じ抽出処理のHTML読み込みに利用。CDATAの書き出しは確認できず、同梱物と抽出差を確認する |

### pnpm管理下の19パッケージ、240経路

[ワークスペース設定](../pnpm-workspace.yaml)にグローバル仮想ストアの有効化指定はなく、[Docker](../infra/docker/web.Dockerfile)と[CI](../.github/workflows/web-checks.yml)は固定インストールを使う。
個人設定の上書きは不明であり、pnpm 12.8.1（本体1経路）は新たな解決前に更新する。
候補の再評価では[12.23〜12.24系](https://github.com/pnpm/pnpm/security/advisories/GHSA-fjv5-c46m-mwj3)と[12.25系](https://github.com/pnpm/pnpm/security/advisories/GHSA-pr7v-3fmr-r8wp)の別件も確認する。

| 固定版 | 通常経路 | 開発経路 | 入口と更新時の判断 |
| --- | ---: | ---: | --- |
| semver 6.3.1 | 2 | 56 | Next.jsとshadcnからBabel経由。外部からバージョン範囲を受け取らない |
| semver 7.8.5 | 0 | 2 | shadcnからconf経由。Next.js → sharpの7.8.6は修正済みで表の経路数から除いた |
| source-map-js 1.2.1 | 1 | 5 | Next.js → PostCSSのほか、Tailwind、PostCSS直接、shadcn。信頼できないソースマップを処理しない |
| @babel/generator 7.29.8 | 4 | 128 | Next.js・shadcnからBabel経由。リポジトリ外のJSXをビルドに混ぜない。実際の圧縮設定と生成物を確認する |

以下はすべて開発用shadcnからの経路で、[CSSの読み込み](../apps/web/app/globals.css)とCLIの起動を区別する。
MCPサーバーやCLIを公開していない。
更新までは信頼できない作業ディレクトリでCLIを実行せず、外部指定のレジストリ、設定、プロキシ、雛形を使わない。

| 固定版 | 開発経路数 | 主な導入元と注意する処理 |
| --- | ---: | --- |
| @modelcontextprotocol/sdk 1.31.0 | 1 | shadcn直接。接続、認証、タスクの分離 |
| @hono/node-server 2.1.3 | 1 | MCP SDK。静的配信、応答処理と接続の切り替え |
| hono 4.13.12 | 2 | MCP SDK・node-server。経路の照合、検証、描画 |
| body-parser 2.3.0 | 2 | Express。圧縮された要求の処理 |
| qs 6.16.0 | 4 | Express・body-parser。クエリ変換 |
| express-rate-limit 8.7.0 | 1 | MCP SDK。制限回数の管理 |
| ip-address 10.7.3 | 3 | express-rate-limit・socks。IPv6の解析 |
| cross-spawn 7.0.6 | 5 | MCP SDK・execa。Windowsのコマンド実行 |
| systeminformation 5.33.15 | 2 | @dotenvx/dotenvx。OSごとのコマンド探索と実行 |
| undici 7.30.0 | 4 | shadcn・registry・dotenvx。転送先の検証とキャッシュ |
| fast-uri 3.1.8 | 6 | ajv。URIの正規化 |
| js-yaml 4.3.2 | 2 | cosmiconfig。設定の読み書き |
| minimatch 10.2.6 | 2 | @ts-morph/common。ファイル名の照合 |
| postcss-selector-parser 7.1.6 | 1 | shadcn直接。CSS解析 |
| zod 3.25.76 | 5 | shadcn・registry・MCP SDK・zod-to-json-schema。大きな入力の検証 |

## 通常リリースで確認した補足事項

- [PyYAML 6.0.5](https://github.com/yaml/pyyaml/releases/tag/6.0.5)でCVE-2026-142207を確認した。
  GitHubの未審査レコードは対象パッケージ欄が空で、名前と版の検索で返らなかった。
  CVEでの再照会によりDB掲載は12月2日、開発元の修正版公開は12月15日と判明した。
  [6.0.4](https://github.com/yaml/pyyaml/releases/tag/6.0.4)のマージキー展開の修正も更新時に検証する。
- [shadcn 4.23.1](https://github.com/shadcn-ui/ui/releases/tag/shadcn%404.23.1)のts-morph更新は初回のminimatchの1件に対応するため加算しない。
  undiciの[プロトコル相対URLへの転送](https://github.com/nodejs/undici/security/advisories/GHSA-v75p-g438-v7rr)と[中間の転送先の扱い](https://github.com/nodejs/undici/security/advisories/GHSA-mqg3-3v4r-cm32)は7系で7.30.1からが対象で、7.30.0を含まない。
  [pnpm 12.20.0](https://github.com/pnpm/pnpm/releases/tag/v12.20.0)で言及されたnode-gyp内のundiciは別コピーのため、同梱の有無をpnpm更新前に確認する。
- 勧告IDや固定版への適用を確定できない通常修正は件数に足さず、依存更新担当が1月9日または該当ツールの次回使用前の早い方で見直す。
  APIではRich経由で導入したPygments 2.20.0とmarkdown-it-py 4.0.0に外部からのコードやMarkdownを渡さない。
  処理時間への影響はPygmentsの[2.21.1での修正](https://github.com/pygments/pygments/releases/tag/2.21.1)とmarkdown-it-pyの[4.4.0での修正](https://github.com/executablebooks/markdown-it-py/releases/tag/v4.4.0)を参照する。
  開発用の[pkce-challenge 5.0.1](https://github.com/crouchcd/pkce-challenge/releases/tag/6.0.2)と[eventsource-parser 3.1.1](https://github.com/rexxars/eventsource-parser/releases/tag/v4.1.3)は別系列での修正なので、MCPサーバーや外部ストリームを利用する前に適用範囲を確認する。
  [AnyIO 4.17.0](https://github.com/agronholm/anyio/releases/tag/4.17.0)のローカルソケット作成時の競合も、現在のTCP待受から変更する前に確認する。

## 実行環境と別枠の確認

- 本番は1月1日の配置確認記録でWeb `99f19675`、API `f214b3e9`、取得ジョブ `9560aedf` が有効だった。
  Webは[0ad5ae9](https://github.com/64-HiroByte/press-watch/commit/0ad5ae94cec2077c744b53443f2efa1f13e3e93d)と現行のソース・依存指定が一致する。
  APIは当時の指定コミット、ジョブは送信記録とのイメージ識別子の一致に基づく推定で、現在の配置や実測値ではない。
  [配置条件](deployment.md)にある内部限定のAPIと、Web経由の利用を前提とした。
- [Pythonイメージ](../infra/docker/python.Dockerfile)は3.14-slim、ビルドのuvは0.13.11で、ジョブにだけuvとscraper環境も入る。
  [Webイメージ](../infra/docker/web.Dockerfile)はNode.js 24.24.0-bookworm-slimで、Corepack経由で導入し、実行時にはstandaloneを使う。
  いずれもベースのdigestは定義に固定されている。
  実イメージのOSパッケージやCA、Pythonのパッチ版、同梱物は本番・Dockerに接続せず、未確認として残した。
  OSの判定には配布版と修正のバックポートを[Debianの記録](https://security-tracker.debian.org/tracker/)で照合する必要がある。
- [Python CI](https://github.com/64-HiroByte/press-watch/actions/runs/53116863164)はCPython 3.14.11とuv 0.14.0を選択した。
  [DB統合ジョブ](https://github.com/64-HiroByte/press-watch/actions/runs/53116863164/job/164483049152)の `postgres:17` は起動記録上17.12で、本番DBの版はこの結果から判断しない。
  [Web CI](https://github.com/64-HiroByte/press-watch/actions/runs/51949146982)はNode.js 24.24.0とpnpm 12.8.1を使用した。
  製品の検証を実行した過去のpush記録で、今回の文書CIとは別である。
  [Python](../.github/workflows/api-tests.yml)と[Web](../.github/workflows/web-checks.yml)で使ったcheckout v6、setup-python v6、setup-uv v8.1.0、setup-node v7、action-setup v6、upload-artifact v7の6指定をGitHubのactions区分と開発元で確認し、該当を検出しなかった。
  可動タグのため次回も実行ログの解決先を確認する。
- 手元のNode.js 24.24.0でundici 7.30.4、OpenSSL 3.5.10、Corepack 0.37.0、npm 11.21.3を確認した。
  [Node.jsの修正](https://nodejs.org/en/blog/release/v24.24.0)と同梱版を参照し、開発用のundici 7.30.0の指摘をそのまま転記していない。
  Next.js同梱のRSCは[Next.jsの修正情報](https://nextjs.org/blog/december-2026-security-release)を基準とし、ReactとReact DOMの直接指定19.3.1だけでは判定しない。
  Tailwindのoxide-wasm32-wasiに列挙された6同梱物も、内包された版はロックファイルから確定できない。
- 手元のWebのNext.jsは16.4.5、APIのcertifiは2026.2.25のままで、固定版は16.5.2と2026.10.18。
  両仮想環境の作成記録はPython 3.14.3、ホストのuvは0.11.2で、[CA](https://github.com/astral-sh/uv/security/advisories/GHSA-hq85-5cpj-mr62)と[ZIP](https://github.com/astral-sh/uv/security/advisories/GHSA-vjvj-3m3f-fgmm)の修正前である。
  ホストPythonの既定CAと旧certifiには[対象の認証局](https://github.com/certifi/python-certifi/security/advisories/GHSA-6q48-6c7w-9gw2)が残る。
  Pythonでの公開情報照会には既存のcertifi 2026.10.18のCA一覧だけを指定した。
  2つの展開済みキャッシュと各RECORDの一致、対象CAの除外を確認したが、元wheelのハッシュは未確認。
  [接続条件](local-development.md#ホストでの依存取得と実サイトへの接続)を満たすまで手元の依存取得、開発サーバー起動、実サイト接続を見合わせる。

## 試行と再確認

1. pnpm 12.8.1を再度OSVに照会し、[既存勧告](https://github.com/advisories/GHSA-jg5c-8mvg-5wph)を検出した。
   FastAPI 0.136.0は同じ照会で0件となり、開発元で確認した1件を保持した。
2. js-yaml 4.3.2の[12月6日の公表](https://github.com/nodeca/js-yaml/security/advisories/GHSA-2xrw-5p2q-h55j)と[12月30日のDB掲載](https://github.com/advisories/GHSA-2xrw-5p2q-h55j)を分けて記録した。
   さらに[1月2日の勧告](https://github.com/nodeca/js-yaml/security/advisories/GHSA-82pm-4f9v-ffh7)を含む3件が開発元にあり、初回の候補4.3.3では足りない。
3. ローカルで応答なし、不正なJSON、結果数不足、エラー応答を失敗と判定した。
   正常な1件分の空の結果と、IDを1つ含む結果はそれぞれ0件と1件になった。

担当はPressWatchの依存更新担当とし、次回の確認日は2027年1月9日（日本時間）とする。
以下の期限が先に来る場合はその時点で確認し、対処できなければ該当操作を保留する。

| 再確認の期限 | 保留理由と当面の対応 | 前倒しする条件 |
| --- | --- | --- |
| 依存の再解決・手元での利用前 | pnpm、uv、証明書と手元の版を隔離環境で再検証する。未修正の環境を使わない | 新たな配布物の導入、信頼対象の変更 |
| API更新時 | 互換性と内部からの到達性を再確認し、Webの上限とAPIの非公開を維持する | 外部公開、入力形式・転送条件の変更 |
| 次の全月保存前 | Soup Sieveとlxmlの修正・同梱版を照合し、定期取得の月数制限を維持する | 取得先や抽出条件の変更、異常な負荷 |
| 次のWebビルド・CLI利用前 | shadcn、Babel、同梱物、保守終了のCSS依存を再評価し、外部提供の設定を実行しない | CLIの公開、外部コードや雛形の取り込み |
| 本番反映の判断前 | 配置・OS・CA・ランタイムの実測は別途承認後に取得する。現行の公開範囲を広げない | 配置元の変更、重大な告知、切り戻し |

## 初回65件の照合表

[初回一覧](dependency-security.md#初回の勧告一覧)の同じIDの行に固定版・影響条件・重大度・修正候補・CVEを保持した。
全行が再現し、初回から取り下げや対象外への変更は確認されなかった。
source-map-jsは[修正版1.2.2のリリース](https://github.com/7rulnik/source-map-js/releases/tag/v1.2.2)を9月30日に確認できるが、初出日は不明。
日付はUTCで、開発元はリポジトリでの公表日、DBはGitHub Advisory Databaseへの掲載日を示す。
OSVのGHSAレコードのpublishedはこのDB掲載日と一致し、OSV自身が取り込んだ時刻は不明。
PYSECは別名とそのレコードのpublishedを併記した。
「不明」は開発元の独立した公表日を特定できず、「未掲載」は今回の検索と個別参照で掲載を確認できなかったことを表す。

| 依存 | 勧告 | 開発元 | DB | PYSEC別名と日付 |
| --- | --- | --- | --- | --- |
| anyio | [GHSA-5p39-cfhj-2xmp](https://github.com/advisories/GHSA-5p39-cfhj-2xmp) | 2026-07-07 | 2026-09-18 | PYSEC-2026-4024 2026-10-01 |
| anyio | [GHSA-82r6-8w77-94w6](https://github.com/advisories/GHSA-82r6-8w77-94w6) | 2026-07-07 | 2026-09-18 | PYSEC-2026-4025 2026-10-01 |
| dnspython | [GHSA-45c3-73f7-pv4m](https://github.com/advisories/GHSA-45c3-73f7-pv4m) | 2026-10-09 | 2026-10-27 | — |
| dnspython | [GHSA-vvf4-9x63-8xvv](https://github.com/advisories/GHSA-vvf4-9x63-8xvv) | 2026-11-04 | 2026-11-13 | — |
| fastapi | [GHSA-f56c-v883-vx8r](https://github.com/fastapi/fastapi/security/advisories/GHSA-f56c-v883-vx8r) | 2026-11-17 | 未掲載 | — |
| idna | [GHSA-65pc-fj4g-8rjx](https://github.com/advisories/GHSA-65pc-fj4g-8rjx) | 2026-05-12 | 2026-05-19 | PYSEC-2026-215 2026-06-05 |
| mako | [GHSA-5639-2j2p-m4mx](https://github.com/advisories/GHSA-5639-2j2p-m4mx) | 2026-09-22 | 2026-10-05 | PYSEC-2026-4243 2026-10-15 |
| pydantic-settings | [GHSA-4xgf-cpjx-pc3j](https://github.com/advisories/GHSA-4xgf-cpjx-pc3j) | 2026-06-19 | 2026-06-19 | — |
| python-multipart | [GHSA-pp6c-gr5w-3c5g](https://github.com/advisories/GHSA-pp6c-gr5w-3c5g) | 2026-04-29 | 2026-05-06 | PYSEC-2026-3039 2026-07-13 |
| python-multipart | [GHSA-5rvq-cxj2-64vf](https://github.com/advisories/GHSA-5rvq-cxj2-64vf) | 2026-06-04 | 2026-06-15 | PYSEC-2026-3036 2026-07-13 |
| python-multipart | [GHSA-v9pg-7xvm-68hf](https://github.com/advisories/GHSA-v9pg-7xvm-68hf) | 2026-06-04 | 2026-06-15 | PYSEC-2026-3040 2026-07-13 |
| python-multipart | [GHSA-6jv3-5f52-599m](https://github.com/advisories/GHSA-6jv3-5f52-599m) | 2026-06-04 | 2026-06-15 | PYSEC-2026-3037 2026-07-13 |
| python-multipart | [GHSA-vffw-93wf-4j4q](https://github.com/advisories/GHSA-vffw-93wf-4j4q) | 2026-06-04 | 2026-06-15 | PYSEC-2026-3041 2026-07-13 |
| soupsieve | [GHSA-836r-79rf-4m37](https://github.com/advisories/GHSA-836r-79rf-4m37) | 2026-06-01 | 2026-07-09 | PYSEC-2026-3072 2026-07-13 |
| soupsieve | [GHSA-j934-xhv5-fg8f](https://github.com/advisories/GHSA-j934-xhv5-fg8f) | 2026-09-06 | 2026-09-17 | PYSEC-2026-4171 2026-10-01 |
| soupsieve | [GHSA-6655-6qjp-jx7x](https://github.com/advisories/GHSA-6655-6qjp-jx7x) | 2026-11-04 | 2026-11-13 | — |
| soupsieve | [GHSA-gjv8-xp57-g29c](https://github.com/advisories/GHSA-gjv8-xp57-g29c) | 2026-09-06 | 2026-09-17 | PYSEC-2026-4170 2026-10-01 |
| soupsieve | [GHSA-7g44-g9rc-x53w](https://github.com/advisories/GHSA-7g44-g9rc-x53w) | 2026-11-04 | 2026-11-13 | — |
| soupsieve | [GHSA-2wc2-fm75-p42x](https://github.com/advisories/GHSA-2wc2-fm75-p42x) | 2026-06-01 | 2026-07-09 | PYSEC-2026-3071 2026-07-13 |
| soupsieve | [GHSA-mmhr-3c5m-f64f](https://github.com/advisories/GHSA-mmhr-3c5m-f64f) | 2026-11-04 | 2026-11-13 | — |
| soupsieve | [GHSA-4j63-6c4x-wfg4](https://github.com/advisories/GHSA-4j63-6c4x-wfg4) | 2026-11-04 | 2026-11-13 | — |
| urllib3 | [GHSA-8988-9cw3-xx77](https://github.com/advisories/GHSA-8988-9cw3-xx77) | 2026-09-15 | 2026-09-30 | PYSEC-2026-4175 2026-10-01 |
| urllib3 | [GHSA-mf9v-mfxr-j63j](https://github.com/advisories/GHSA-mf9v-mfxr-j63j) | 2026-05-07 | 2026-05-11 | PYSEC-2026-142 2026-05-13 |
| urllib3 | [GHSA-qccp-gfcp-xxvc](https://github.com/advisories/GHSA-qccp-gfcp-xxvc) | 2026-05-07 | 2026-05-11 | PYSEC-2026-141 2026-05-13 |
| urllib3 | [GHSA-vxq7-64xx-v4gw](https://github.com/advisories/GHSA-vxq7-64xx-v4gw) | 2026-09-15 | 2026-09-30 | PYSEC-2026-4177 2026-10-01 |
| urllib3 | [GHSA-gh4c-6fx4-qh6g](https://github.com/advisories/GHSA-gh4c-6fx4-qh6g) | 2026-09-15 | 2026-09-30 | PYSEC-2026-4176 2026-10-01 |
| pnpm | [GHSA-jg5c-8mvg-5wph](https://github.com/advisories/GHSA-jg5c-8mvg-5wph) | 2026-11-20 | 2026-12-22 | — |
| semver | [GHSA-rfgr-cjwv-66j6](https://github.com/advisories/GHSA-rfgr-cjwv-66j6) | 2026-12-15 | 2026-12-15 | — |
| source-map-js | [GHSA-68fv-2mgg-jv7q](https://github.com/advisories/GHSA-68fv-2mgg-jv7q) | 不明 | 2026-09-18 | — |
| @hono/node-server | [GHSA-qv5m-9pm6-hqp3](https://github.com/advisories/GHSA-qv5m-9pm6-hqp3) | 2026-11-02 | 2026-11-12 | — |
| @hono/node-server | [GHSA-jpvv-r467-5p4w](https://github.com/advisories/GHSA-jpvv-r467-5p4w) | 2026-11-02 | 2026-11-12 | — |
| @modelcontextprotocol/sdk | [GHSA-46jr-4wx8-v453](https://github.com/advisories/GHSA-46jr-4wx8-v453) | 2026-10-15 | 2026-10-20 | — |
| @modelcontextprotocol/sdk | [GHSA-6prh-2h8m-c8cw](https://github.com/advisories/GHSA-6prh-2h8m-c8cw) | 2026-10-02 | 2026-10-20 | — |
| @modelcontextprotocol/sdk | [GHSA-rvq5-wwqv-78pq](https://github.com/advisories/GHSA-rvq5-wwqv-78pq) | 2026-10-05 | 2026-10-20 | — |
| @modelcontextprotocol/sdk | [GHSA-22jm-h49p-29qw](https://github.com/advisories/GHSA-22jm-h49p-29qw) | 2026-10-02 | 2026-10-20 | — |
| body-parser | [GHSA-27r3-jxmh-p828](https://github.com/advisories/GHSA-27r3-jxmh-p828) | 2026-10-22 | 2026-10-23 | — |
| cross-spawn | [GHSA-w3gc-668g-rf8f](https://github.com/advisories/GHSA-w3gc-668g-rf8f) | 2026-11-28 | 2026-12-04 | — |
| cross-spawn | [GHSA-m6qr-m48x-3xhh](https://github.com/advisories/GHSA-m6qr-m48x-3xhh) | 2026-11-28 | 2026-12-04 | — |
| cross-spawn | [GHSA-ghv9-86vm-4v8m](https://github.com/advisories/GHSA-ghv9-86vm-4v8m) | 2026-11-28 | 2026-12-01 | — |
| fast-uri | [GHSA-w74x-v6f9-j3xg](https://github.com/advisories/GHSA-w74x-v6f9-j3xg) | 2026-10-19 | 2026-10-23 | — |
| fast-uri | [GHSA-wjr9-j795-jxcr](https://github.com/advisories/GHSA-wjr9-j795-jxcr) | 2026-10-19 | 2026-10-23 | — |
| fast-uri | [GHSA-xhq7-xmqj-769h](https://github.com/advisories/GHSA-xhq7-xmqj-769h) | 2026-10-19 | 2026-10-23 | — |
| fast-uri | [GHSA-333x-w4r6-6crp](https://github.com/advisories/GHSA-333x-w4r6-6crp) | 2026-10-19 | 2026-10-23 | — |
| hono | [GHSA-fchq-xxfc-3c5m](https://github.com/advisories/GHSA-fchq-xxfc-3c5m) | 2026-12-12 | 2026-12-22 | — |
| hono | [GHSA-3gg2-335m-rxc6](https://github.com/advisories/GHSA-3gg2-335m-rxc6) | 2026-11-01 | 2026-11-12 | — |
| hono | [GHSA-4m76-xfj5-7975](https://github.com/advisories/GHSA-4m76-xfj5-7975) | 2026-11-01 | 2026-11-12 | — |
| hono | [GHSA-h7mg-cq63-vhpq](https://github.com/advisories/GHSA-h7mg-cq63-vhpq) | 2026-11-01 | 2026-11-12 | — |
| hono | [GHSA-46wx-v44x-9hh2](https://github.com/advisories/GHSA-46wx-v44x-9hh2) | 2026-11-01 | 2026-11-12 | — |
| hono | [GHSA-4h7h-rv7c-7m2v](https://github.com/advisories/GHSA-4h7h-rv7c-7m2v) | 2026-11-01 | 2026-11-12 | — |
| ip-address | [GHSA-rxp7-6hxx-x8q5](https://github.com/advisories/GHSA-rxp7-6hxx-x8q5) | 2026-10-11 | 2026-10-22 | — |
| js-yaml | [GHSA-2xrw-5p2q-h55j](https://github.com/advisories/GHSA-2xrw-5p2q-h55j) | 2026-12-06 | 2026-12-30 | — |
| minimatch | [GHSA-c859-jr93-m5j4](https://github.com/advisories/GHSA-c859-jr93-m5j4) | 2026-11-11 | 2026-12-01 | — |
| minimatch | [GHSA-g3hv-75wg-m249](https://github.com/advisories/GHSA-g3hv-75wg-m249) | 2026-10-27 | 2026-10-30 | — |
| postcss-selector-parser | [GHSA-67xj-gfww-g738](https://github.com/advisories/GHSA-67xj-gfww-g738) | 2026-11-08 | 2026-12-22 | — |
| qs | [GHSA-6pq8-jhm2-2vcw](https://github.com/advisories/GHSA-6pq8-jhm2-2vcw) | 2026-10-14 | 2026-10-27 | — |
| systeminformation | [GHSA-3f7j-7jwc-fxfj](https://github.com/advisories/GHSA-3f7j-7jwc-fxfj) | 2026-10-21 | 2026-10-28 | — |
| undici | [GHSA-qrxm-fqhp-jwvm](https://github.com/advisories/GHSA-qrxm-fqhp-jwvm) | 2026-10-15 | 2026-10-27 | — |
| undici | [GHSA-2m5v-pch6-74hx](https://github.com/advisories/GHSA-2m5v-pch6-74hx) | 2026-10-15 | 2026-10-27 | — |
| undici | [GHSA-9fm3-97px-rjf6](https://github.com/advisories/GHSA-9fm3-97px-rjf6) | 2026-10-15 | 2026-10-27 | — |
| undici | [GHSA-4qv8-2p9j-2685](https://github.com/advisories/GHSA-4qv8-2p9j-2685) | 2026-10-15 | 2026-10-23 | — |
| undici | [GHSA-f72v-6w45-q472](https://github.com/advisories/GHSA-f72v-6w45-q472) | 2026-10-15 | 2026-10-23 | — |
| undici | [GHSA-4w7w-5xrc-9h26](https://github.com/advisories/GHSA-4w7w-5xrc-9h26) | 2026-10-15 | 2026-10-27 | — |
| undici | [GHSA-55wc-3pg8-jfw6](https://github.com/advisories/GHSA-55wc-3pg8-jfw6) | 2026-10-15 | 2026-10-27 | — |
| undici | [GHSA-xjj6-f33q-929c](https://github.com/advisories/GHSA-xjj6-f33q-929c) | 2026-10-15 | 2026-10-23 | — |
| zod | [GHSA-mrhx-c7xc-m3w5](https://github.com/advisories/GHSA-mrhx-c7xc-m3w5) | 不明 | 2026-10-01 | — |

## 追加分（Python）

開発元の公表日（UTC）と該当する系列の修正候補を示す。
OSVの固定版照会には出なかった。
追加94件のうち共通DBで掲載を確認できたのはPyYAMLのみである。
重大度はDBと明記したものを除いて開発元の評価で、利用経路と対応は[導入経路と対応判断](#導入経路と対応判断)を参照する。

| 依存 | 開発元の勧告と別名 | 公表日 | 重大度 | 影響条件 | 修正候補 |
| --- | --- | --- | --- | --- | --- |
| pyyaml | [GHSA-q489-h3j7-j39m](https://github.com/advisories/GHSA-q489-h3j7-j39m) · CVE-2026-142207 | 2026-12-15（修正版公開） | MEDIUM（DB） | 60進整数の読み込みでCPU消費 | 6.0.5 |
| anyio | [GHSA-g36m-r6gw-cj73](https://github.com/agronholm/anyio/security/advisories/GHSA-g36m-r6gw-cj73) | 2026-11-19 | HIGH | 単一のPathLikeをプロセス起動時にシェルが解釈 | 4.17.0（リリース記載） |
| python-multipart | [GHSA-qj86-fwff-p8c8](https://github.com/Kludex/python-multipart/security/advisories/GHSA-qj86-fwff-p8c8) · CVE-2026-149228 | 2026-12-17 | MEDIUM | フォームの境界や区切りの走査でCPU消費 | 0.0.35 |
| python-multipart | [GHSA-v2qr-c7qm-5hwr](https://github.com/Kludex/python-multipart/security/advisories/GHSA-v2qr-c7qm-5hwr) · CVE-2026-154999 | 2026-12-17 | MEDIUM | Windowsでアップロード先を逸脱 | 0.0.36 |
| python-multipart | [GHSA-2mhv-3mch-9wvq](https://github.com/Kludex/python-multipart/security/advisories/GHSA-2mhv-3mch-9wvq) · CVE-2026-154331 | 2026-12-17 | LOW | 引用符内の解釈差でヘッダー引数を誤認 | 0.0.35 |
| soupsieve | [GHSA-5c98-gc4v-vm2w](https://github.com/facelessuser/soupsieve/security/advisories/GHSA-5c98-gc4v-vm2w) | 2026-12-19 | MEDIUM | 入れ子のtextareaに対する:placeholder-shownの処理負荷 | 4.1.6 |
| soupsieve | [GHSA-6c29-59v4-26r3](https://github.com/facelessuser/soupsieve/security/advisories/GHSA-6c29-59v4-26r3) | 2026-12-01 | MEDIUM | 小文字化キャッシュが文書の文字列を保持 | 4.1.4 |
| soupsieve | [GHSA-3f94-v2f2-4x3g](https://github.com/facelessuser/soupsieve/security/advisories/GHSA-3f94-v2f2-4x3g) | 2026-11-18 | LOW | CSSエスケープで疑似クラスの除外を回避 | 4.1.2 |
| soupsieve | [GHSA-624v-2mmw-6jvq](https://github.com/facelessuser/soupsieve/security/advisories/GHSA-624v-2mmw-6jvq) | 2026-11-20 | MEDIUM | 同種の要素の位置を調べると処理負荷が増大 | 4.1.3 |
| soupsieve | [GHSA-gcq2-p324-qj2v](https://github.com/facelessuser/soupsieve/security/advisories/GHSA-gcq2-p324-qj2v) | 2026-11-18 | HIGH | 文書全体での:lang()の照合負荷 | 4.1.2 |
| soupsieve | [GHSA-crc3-r666-fwc8](https://github.com/facelessuser/soupsieve/security/advisories/GHSA-crc3-r666-fwc8) | 2026-11-20 | LOW | :lang()の候補数に応じて処理負荷が増大 | 4.1.3 |
| soupsieve | [GHSA-98qm-p6jx-5wj2](https://github.com/facelessuser/soupsieve/security/advisories/GHSA-98qm-p6jx-5wj2) | 2026-11-14 | HIGH | 入れ子の:nth-last-childでCPU消費 | 4.1.1 |
| soupsieve | [GHSA-f3mv-fm3p-593v](https://github.com/facelessuser/soupsieve/security/advisories/GHSA-f3mv-fm3p-593v) | 2026-11-10 | MEDIUM | 部分一致・末尾一致の属性セレクターでCPU消費 | 4.1 |
| soupsieve | [GHSA-8jvp-3x96-xpqw](https://github.com/facelessuser/soupsieve/security/advisories/GHSA-8jvp-3x96-xpqw) · CVE-2026-126189 | 2026-11-04 | MEDIUM | :has()の照合でCPU消費 | 4.0.1 |
| soupsieve | [GHSA-x25m-vx33-v837](https://github.com/facelessuser/soupsieve/security/advisories/GHSA-x25m-vx33-v837) · CVE-2026-126194 | 2026-11-04 | MEDIUM | 空の候補でセレクター数の制限を回避 | 2.9.2 |
| urllib3 | [GHSA-rhw4-jf8v-p749](https://github.com/urllib3/urllib3/security/advisories/GHSA-rhw4-jf8v-p749) · CVE-2026-141412 | 2026-12-15 | HIGH | 低水準の転送処理でプロキシヘッダーが漏れる | 2.8.1 |
| urllib3 | [GHSA-8qhf-47q9-4g2j](https://github.com/urllib3/urllib3/security/advisories/GHSA-8qhf-47q9-4g2j) · CVE-2026-141413 | 2026-12-15 | HIGH | 複数のgzipデータの展開でメモリ枯渇 | 2.8.1 |
| urllib3 | [GHSA-3964-798m-7ccq](https://github.com/urllib3/urllib3/security/advisories/GHSA-3964-798m-7ccq) · CVE-2026-141414 | 2026-12-15 | HIGH | 負のチャンク長の処理で応答停止 | 2.8.1 |
| urllib3 | [GHSA-c576-wqhc-7pm8](https://github.com/urllib3/urllib3/security/advisories/GHSA-c576-wqhc-7pm8) · CVE-2026-141415 | 2026-12-15 | MEDIUM | brotlicffiで分割応答の展開が終了しない | 2.8.1 |
| lxml | [GHSA-23p9-v872-36p9](https://github.com/lxml/lxml/security/advisories/GHSA-23p9-v872-36p9) | 2026-11-27 | MEDIUM | CDATAの書き出しで領域外読み取り | 6.2.0 |
| pydantic | [GHSA-qpmf-fgh3-ff25](https://github.com/pydantic/pydantic/security/advisories/GHSA-qpmf-fgh3-ff25) · CVE-2026-133429 | 2026-10-29 | MEDIUM | JSON検証時に追加キーの検証を回避 | 2.14.2 |
| pydantic | [GHSA-955g-x97g-8mcp](https://github.com/pydantic/pydantic/security/advisories/GHSA-955g-x97g-8mcp) · CVE-2026-133428 | 2026-10-29 | MEDIUM | 複数ホストのURL検証でCPUとメモリを消費 | 2.14.0 |
| pydantic | [GHSA-gj4f-r7mf-jjxh](https://github.com/pydantic/pydantic/security/advisories/GHSA-gj4f-r7mf-jjxh) · CVE-2026-133426 | 2026-10-29 | MEDIUM | 分数の指数に上限がなく負荷が増大 | 2.14.0 |
| pydantic | [GHSA-3r8g-cqwr-jr29](https://github.com/pydantic/pydantic/security/advisories/GHSA-3r8g-cqwr-jr29) · CVE-2026-133424 | 2026-10-29 | MEDIUM | 別名付きフィールドで追加データの検証を回避 | 2.14.2 |
| python-dotenv | [GHSA-3f4c-pq79-c39p](https://github.com/theskumar/python-dotenv/security/advisories/GHSA-3f4c-pq79-c39p) · CVE-2026-142609 | 2026-12-26 | HIGH | CLIのシェル向け出力で変数名をコマンドとして解釈 | 1.2.5 |
| sqlalchemy | [GHSA-r8f3-r58r-x62g](https://github.com/sqlalchemy/sqlalchemy/security/advisories/GHSA-r8f3-r58r-x62g) | 2026-12-04 | HIGH | 引用した識別子内でもプレースホルダーが置換される | 2.0.59 |
| starlette | [GHSA-g2cf-gvmv-xqv6](https://github.com/Kludex/starlette/security/advisories/GHSA-g2cf-gvmv-xqv6) · CVE-2026-155725 | 2026-12-18 | HIGH | フォームの文字コード指定で処理負荷が増大 | 1.11.0 |
| starlette | [GHSA-c375-xmjr-3hg8](https://github.com/Kludex/starlette/security/advisories/GHSA-c375-xmjr-3hg8) · CVE-2026-156195 | 2026-12-19 | MEDIUM | 複合ルートの正規表現で処理負荷が増大 | 1.11.2 |
| starlette | [GHSA-r9ph-x68w-rx5r](https://github.com/Kludex/starlette/security/advisories/GHSA-r9ph-x68w-rx5r) · CVE-2026-155940 | 2026-12-18 | MEDIUM | 経路末尾の改行を許容 | 1.11.1 |
| starlette | [GHSA-x93w-7jmp-whwp](https://github.com/Kludex/starlette/security/advisories/GHSA-x93w-7jmp-whwp) · CVE-2026-152758 | 2026-12-19 | LOW | Windows上の静的ファイルで代替データストリームを公開 | 1.11.2 |
| websockets | [GHSA-6m5v-9gmr-5665](https://github.com/python-websockets/websockets/security/advisories/GHSA-6m5v-9gmr-5665) | 2026-10-30 | MEDIUM | 空の断片を蓄積しメモリ枯渇 | 17.4 |

## 追加分（pnpm管理下）

開発元の公表日（UTC）と該当する系列の修正候補を示す。
OSVの固定版照会には出なかった。
追加94件のうち共通DBで掲載を確認できたのはPyYAMLのみである。
重大度はDBと明記したものを除いて開発元の評価で、利用経路と対応は[導入経路と対応判断](#導入経路と対応判断)を参照する。

| 依存 | 開発元の勧告と別名 | 公表日 | 重大度 | 影響条件 | 修正候補 |
| --- | --- | --- | --- | --- | --- |
| @hono/node-server | [GHSA-fc93-c74h-77mv](https://github.com/honojs/node-server/security/advisories/GHSA-fc93-c74h-77mv) | 2026-12-15 | LOW | 書き込みエラーの内容が500応答に含まれる | 2.1.13 |
| @hono/node-server | [GHSA-v2xw-v38h-4hcm](https://github.com/honojs/node-server/security/advisories/GHSA-v2xw-v38h-4hcm) | 2026-12-15 | MEDIUM | 静的ファイルの起点省略で公開範囲を逸脱 | 2.1.13 |
| @hono/node-server | [GHSA-vpwj-rpc9-pr89](https://github.com/honojs/node-server/security/advisories/GHSA-vpwj-rpc9-pr89) | 2026-12-15 | MEDIUM | 転送中のファイル増大で応答の境界がずれる | 2.1.13 |
| @hono/node-server | [GHSA-2qhq-466j-6xf6](https://github.com/honojs/node-server/security/advisories/GHSA-2qhq-466j-6xf6) | 2026-12-15 | MEDIUM | パスの正規化差でアクセス制御を回避 | 2.1.13 |
| @hono/node-server | [GHSA-2vv2-chgx-hvvc](https://github.com/honojs/node-server/security/advisories/GHSA-2vv2-chgx-hvvc) | 2026-12-15 | MEDIUM | 不正な応答ヘッダーでプロセス停止 | 2.1.13 |
| @hono/node-server | [GHSA-9p9w-j23h-x3px](https://github.com/honojs/node-server/security/advisories/GHSA-9p9w-j23h-x3px) | 2026-12-15 | MEDIUM | Hostの検査漏れで要求パスが変わる | 2.1.13 |
| @hono/node-server | [GHSA-v58w-qm4h-mqpq](https://github.com/honojs/node-server/security/advisories/GHSA-v58w-qm4h-mqpq) | 2026-12-15 | MEDIUM | WebSocket拒否時にファイル記述子が枯渇 | 2.1.13 |
| @hono/node-server | [GHSA-v7w6-2782-mvq5](https://github.com/honojs/node-server/security/advisories/GHSA-v7w6-2782-mvq5) | 2026-12-15 | MEDIUM | Upgrade拒否時にソケットが枯渇 | 2.1.13 |
| @hono/node-server | [GHSA-8wcc-wqxr-28qp](https://github.com/honojs/node-server/security/advisories/GHSA-8wcc-wqxr-28qp) | 2026-11-20 | MEDIUM | WebSocket以外のUpgradeで接続が残る | 2.1.10 |
| @hono/node-server | [GHSA-qhm2-7mpr-ghjp](https://github.com/honojs/node-server/security/advisories/GHSA-qhm2-7mpr-ghjp) | 2026-11-20 | MEDIUM | Upgrade時の接続リセットでプロセス停止 | 2.1.11 |
| @hono/node-server | [GHSA-fj57-4f93-cfw6](https://github.com/honojs/node-server/security/advisories/GHSA-fj57-4f93-cfw6) | 2026-11-11 | MEDIUM | 静的ファイルのパスの二重復号で制御を回避 | 2.1.7 |
| @hono/node-server | [GHSA-7v5p-43qr-wch5](https://github.com/honojs/node-server/security/advisories/GHSA-7v5p-43qr-wch5) · CVE-2026-126344 | 2026-11-02 | MEDIUM | WebSocketの接続先解釈でOrigin検査を回避 | 2.1.6 |
| hono | [GHSA-mw99-gmf7-9h45](https://github.com/honojs/hono/security/advisories/GHSA-mw99-gmf7-9h45) | 2026-12-22 | HIGH | HEAD要求の応答処理が継続 | 4.13.28 |
| hono | [GHSA-4g8q-x826-x59j](https://github.com/honojs/hono/security/advisories/GHSA-4g8q-x826-x59j) | 2026-12-14 | MEDIUM | 末尾スラッシュで経路の制限を回避 | 4.13.27 |
| hono | [GHSA-j3r2-rrfw-mq2r](https://github.com/honojs/hono/security/advisories/GHSA-j3r2-rrfw-mq2r) | 2026-12-14 | MEDIUM | 複数のメディア型で検証を省略 | 4.13.27 |
| hono | [GHSA-35wx-x9pq-979x](https://github.com/honojs/hono/security/advisories/GHSA-35wx-x9pq-979x) | 2026-12-14 | MEDIUM | マウント先への転送で制限を回避 | 4.13.27 |
| hono | [GHSA-w7f3-43qv-6mx9](https://github.com/honojs/hono/security/advisories/GHSA-w7f3-43qv-6mx9) | 2026-12-14 | MEDIUM | ワイルドカードが空の区間に一致 | 4.13.27 |
| hono | [GHSA-wc4m-2pcm-27j4](https://github.com/honojs/hono/security/advisories/GHSA-wc4m-2pcm-27j4) | 2026-12-14 | MEDIUM | LinearRouterが長い一致を見落とす | 4.13.27 |
| hono | [GHSA-c3fr-c59r-vjqg](https://github.com/honojs/hono/security/advisories/GHSA-c3fr-c59r-vjqg) | 2026-12-22 | MEDIUM | Promiseの描画で文字列を未処理のまま出力 | 4.13.28 |
| hono | [GHSA-586x-c76g-h528](https://github.com/honojs/hono/security/advisories/GHSA-586x-c76g-h528) | 2026-11-26 | MEDIUM | 制約付きの経路で部分一致を許可 | 4.13.23 |
| hono | [GHSA-656w-x92q-369m](https://github.com/honojs/hono/security/advisories/GHSA-656w-x92q-369m) | 2026-11-26 | MEDIUM | HTTPメソッドの扱いでプロトタイプを汚染 | 4.13.23 |
| hono | [GHSA-mhwf-w6q6-q58w](https://github.com/honojs/hono/security/advisories/GHSA-mhwf-w6q6-q58w) | 2026-11-26 | MEDIUM | 相対URLの先頭区間を失う | 4.13.23 |
| hono | [GHSA-74fm-fwc7-3fwp](https://github.com/honojs/hono/security/advisories/GHSA-74fm-fwc7-3fwp) | 2026-11-11 | MEDIUM | 静的ファイルの二重復号で制限を回避 | 4.13.18 |
| hono | [GHSA-39q9-qp46-w8xg](https://github.com/honojs/hono/security/advisories/GHSA-39q9-qp46-w8xg) | 2026-11-11 | MEDIUM | 要求本文の細分化でメモリ枯渇 | 4.13.18 |
| hono | [GHSA-92p4-j3wq-jmqx](https://github.com/honojs/hono/security/advisories/GHSA-92p4-j3wq-jmqx) | 2026-11-11 | MEDIUM | Content-Typeの表記差で検証を省略 | 4.13.18 |
| js-yaml | [GHSA-82pm-4f9v-ffh7](https://github.com/nodeca/js-yaml/security/advisories/GHSA-82pm-4f9v-ffh7) | 2027-01-02 | HIGH | 疎な数値アンカー名で読み込み時にCPU消費 | 4.4.1 |
| js-yaml | [GHSA-g2q5-q47w-mgwf](https://github.com/nodeca/js-yaml/security/advisories/GHSA-g2q5-q47w-mgwf) | 2027-01-01 | HIGH | 疎な数値キーで読み込み時にCPU消費 | 4.4.0 |
| js-yaml | [GHSA-crgq-37j7-w85h](https://github.com/nodeca/js-yaml/security/advisories/GHSA-crgq-37j7-w85h) | 2027-01-01 | HIGH | 別名参照による深い構造で出力時に停止 | 4.4.0 |
| qs | [GHSA-w4cr-vjpx-p82q](https://github.com/ljharb/qs/security/advisories/GHSA-w4cr-vjpx-p82q) · CVE-2026-110910 | 2026-10-27 | LOW | 空配列のキーを符号化せずクエリが変わる | 6.16.2 |
| systeminformation | [GHSA-vjgw-gvh6-7w9h](https://github.com/sebhildebrandt/systeminformation/security/advisories/GHSA-vjgw-gvh6-7w9h) | 2026-12-28 | HIGH | Windowsのシステムドライブ直下のファイルを実行 | 5.33.44 |
| systeminformation | [GHSA-pvj6-666g-vrj8](https://github.com/sebhildebrandt/systeminformation/security/advisories/GHSA-pvj6-666g-vrj8) | 2026-12-27 | MEDIUM | LinuxのUUID取得時に作業ディレクトリのプログラムを実行 | 5.33.43 |
| systeminformation | [GHSA-cgx9-p34r-75qf](https://github.com/sebhildebrandt/systeminformation/security/advisories/GHSA-cgx9-p34r-75qf) | 2026-12-26 | MEDIUM | プロセス名の改行で列挙に失敗 | 5.33.41 |
| systeminformation | [GHSA-w2gv-c366-p9rx](https://github.com/sebhildebrandt/systeminformation/security/advisories/GHSA-w2gv-c366-p9rx) | 2026-12-20 | HIGH | バージョン取得時に作業ディレクトリのファイルを実行 | 5.33.37 |
| systeminformation | [GHSA-jc7g-8chq-g2f5](https://github.com/sebhildebrandt/systeminformation/security/advisories/GHSA-jc7g-8chq-g2f5) | 2026-12-18 | LOW | OpenSSLの版の取得が終了しない | 5.33.35 |
| systeminformation | [GHSA-wgvp-m8rf-75vh](https://github.com/sebhildebrandt/systeminformation/security/advisories/GHSA-wgvp-m8rf-75vh) | 2026-12-18 | LOW | Linuxのプロセス名でCPU使用量の表示が変わる | 5.33.35 |
| systeminformation | [GHSA-hrr9-r2w5-rj82](https://github.com/sebhildebrandt/systeminformation/security/advisories/GHSA-hrr9-r2w5-rj82) | 2026-11-25 | MEDIUM | 大量のプロセスの列挙で異常終了 | 5.33.26 |
| systeminformation | [GHSA-6v32-5p2r-h3h4](https://github.com/sebhildebrandt/systeminformation/security/advisories/GHSA-6v32-5p2r-h3h4) | 2026-11-25 | MEDIUM | ネットワーク名のNULで異常終了 | 5.33.24 |
| systeminformation | [GHSA-4rq7-f537-x35q](https://github.com/sebhildebrandt/systeminformation/security/advisories/GHSA-4rq7-f537-x35q) | 2026-11-18 | HIGH | Windowsで読み込み時に作業ディレクトリのコマンドを実行 | 5.33.23 |
| systeminformation | [GHSA-29pr-gmw8-94jw](https://github.com/sebhildebrandt/systeminformation/security/advisories/GHSA-29pr-gmw8-94jw) | 2026-11-17 | LOW | サービス照会時にPowerShellが入力を解釈 | 5.33.22 |
| systeminformation | [GHSA-xj2j-6qq2-rp5r](https://github.com/sebhildebrandt/systeminformation/security/advisories/GHSA-xj2j-6qq2-rp5r) | 2026-11-17 | LOW | Windowsの環境変数展開でコマンド実行 | 5.33.22 |
| systeminformation | [GHSA-4j79-qhcg-f5wv](https://github.com/sebhildebrandt/systeminformation/security/advisories/GHSA-4j79-qhcg-f5wv) | 2026-11-15 | MEDIUM | MACアドレス取得時にコマンド出力を再解釈 | 5.33.20 |
| systeminformation | [GHSA-x5hw-v97f-qxfr](https://github.com/sebhildebrandt/systeminformation/security/advisories/GHSA-x5hw-v97f-qxfr) | 2026-10-30 | MEDIUM | ファイルシステム容量の取得で例外が未処理 | 5.33.18 |
| systeminformation | [GHSA-w25q-r74p-rw95](https://github.com/sebhildebrandt/systeminformation/security/advisories/GHSA-w25q-r74p-rw95) | 2026-10-30 | MEDIUM | 疎通確認で非同期処理の失敗が未処理 | 5.33.17 |
| undici | [GHSA-qfv9-2fjm-5p4m](https://github.com/nodejs/undici/security/advisories/GHSA-qfv9-2fjm-5p4m) · CVE-2026-144348 | 2026-12-04 | LOW | 共有ヘッダーからプロキシ認証情報が漏れる | 7.30.4 |
| undici | [GHSA-fgj4-8x8v-fqhm](https://github.com/nodejs/undici/security/advisories/GHSA-fgj4-8x8v-fqhm) · CVE-2026-141996 | 2026-12-04 | HIGH | 転送先でサーバー名を再利用しTLS検証が不十分 | 7.30.4 |
| undici | [GHSA-h5rf-4xrf-76mc](https://github.com/nodejs/undici/security/advisories/GHSA-h5rf-4xrf-76mc) · CVE-2026-141997 | 2026-12-04 | HIGH | HTTP/1.1応答解析中の異常終了 | 7.30.4 |
| undici | [GHSA-hx5c-5pjj-2548](https://github.com/nodejs/undici/security/advisories/GHSA-hx5c-5pjj-2548) · CVE-2026-139839 | 2026-12-04 | MEDIUM | バックグラウンド再検証で利用者間のキャッシュ混同 | 7.30.4 |
| undici | [GHSA-5p8q-mfqp-v63m](https://github.com/nodejs/undici/security/advisories/GHSA-5p8q-mfqp-v63m) · CVE-2026-139849 | 2026-12-04 | HIGH | 環境指定プロキシでTLSオプションが失われる | 7.30.4 |
| undici | [GHSA-mf4q-95qj-5v8f](https://github.com/nodejs/undici/security/advisories/GHSA-mf4q-95qj-5v8f) · CVE-2026-139829 | 2026-12-04 | HIGH | 要求本文の処理エラーで異常終了 | 7.30.4 |
| undici | [GHSA-8gc2-q8ww-ghwg](https://github.com/nodejs/undici/security/advisories/GHSA-8gc2-q8ww-ghwg) · CVE-2026-137980 | 2026-12-04 | HIGH | 細かい応答データでキャッシュのメモリ枯渇 | 7.30.4 |
| undici | [GHSA-w33r-f3gw-3gch](https://github.com/nodejs/undici/security/advisories/GHSA-w33r-f3gw-3gch) · CVE-2026-137987 | 2026-12-04 | HIGH | HTTP/2の再接続が止まらない | 7.30.4 |
| undici | [GHSA-g489-q6j6-rh55](https://github.com/nodejs/undici/security/advisories/GHSA-g489-q6j6-rh55) · CVE-2026-139823 | 2026-12-04 | MEDIUM | Hostの不一致でキャッシュ汚染 | 7.30.4 |
| undici | [GHSA-pj2v-wx4q-45vc](https://github.com/nodejs/undici/security/advisories/GHSA-pj2v-wx4q-45vc) · CVE-2026-135194 | 2026-12-04 | MEDIUM | 破棄・再試行処理で例外が未処理 | 7.30.4 |
| undici | [GHSA-gc94-vjfp-fm7x](https://github.com/nodejs/undici/security/advisories/GHSA-gc94-vjfp-fm7x) · CVE-2026-132045 | 2026-12-04 | LOW | キャッシュ制御ヘッダーの解析でCPU消費 | 7.30.4 |
| undici | [GHSA-qpmw-hmf2-3j36](https://github.com/nodejs/undici/security/advisories/GHSA-qpmw-hmf2-3j36) · CVE-2026-129981 | 2026-12-04 | MEDIUM | ETagの不一致時に利用者間でキャッシュ混同 | 7.30.4 |
| undici | [GHSA-7xg3-fphp-28hg](https://github.com/nodejs/undici/security/advisories/GHSA-7xg3-fphp-28hg) · CVE-2026-120474 | 2026-11-05 | MEDIUM | 同一オリジンの転送後にキャッシュ混同 | 7.30.2 |
| undici | [GHSA-3g9m-rv3r-w5w2](https://github.com/nodejs/undici/security/advisories/GHSA-3g9m-rv3r-w5w2) · CVE-2026-120222 | 2026-11-05 | MEDIUM | キャッシュから応答を再生すると異常終了 | 7.30.2 |
| undici | [GHSA-5rm8-gv32-r954](https://github.com/nodejs/undici/security/advisories/GHSA-5rm8-gv32-r954) · CVE-2026-116630 | 2026-11-05 | MEDIUM | 別オリジンへの転送後の再検証で情報漏えい | 7.30.2 |
| undici | [GHSA-9v6h-8rgp-m69f](https://github.com/nodejs/undici/security/advisories/GHSA-9v6h-8rgp-m69f) · CVE-2026-120415 | 2026-11-05 | MEDIUM | 配列形式のヘッダーを転送時に除去できない | 7.30.2 |
| undici | [GHSA-r4pc-4jcp-7pqc](https://github.com/nodejs/undici/security/advisories/GHSA-r4pc-4jcp-7pqc) · CVE-2026-120423 | 2026-11-05 | MEDIUM | 空白により配布物の完全性検証を回避 | 7.30.2 |
| @babel/generator | [GHSA-3fx7-qvcv-cffr](https://github.com/babel/babel/security/advisories/GHSA-3fx7-qvcv-cffr) | 2026-11-26 | HIGH | JSX属性を圧縮すると文字参照が実行可能な構文に変化 | 7.29.15 |
| express-rate-limit | [GHSA-cppf-2hm6-mrvm](https://github.com/express-rate-limit/express-rate-limit/security/advisories/GHSA-cppf-2hm6-mrvm) | 2026-11-18 | MEDIUM | プロトタイプ汚染でレート制限が無効 | 8.7.5 |
| express-rate-limit | [GHSA-j3cq-92fq-qg5f](https://github.com/express-rate-limit/express-rate-limit/security/advisories/GHSA-j3cq-92fq-qg5f) · CVE-2026-126204 | 2026-10-29 | LOW | 過去の要求が現在の制限回数を減らす | 8.7.2 |
