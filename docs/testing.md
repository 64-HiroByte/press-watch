# テストと検証

[ローカル開発手順](local-development.md)で必要なツールを用意します。
ここではテスト、専用検証DB、CIを扱います。

## API unittestを実行する

API unittestは実際のPostgreSQLを起動せずに実行できます。

```bash
cd apps/api
PYTHONPATH=src uv run --locked --no-env-file python -m unittest discover -s tests
cd ../..
```

`apps/api/tests/`の記事取得・保存コマンドのテストは、次の責務ごとに分けています。

| テストファイル | 確認する内容 |
| --- | --- |
| `test_fetch_and_save_command.py` | 引数検証、DB設定、取得失敗の診断 |
| `test_fetch_and_save_transaction.py` | Sessionの管理、commit・rollback・close、commit後の出力 |
| `test_fetch_and_save_scraper.py` | scraperの起動条件、引数・環境変数、JSON復元、進捗・失敗の伝達、一時ファイル |
| `test_scraper_process.py` | 子プロセスの標準出力と診断用パイプの読取り、停止と回収 |
| `test_cli_diagnostics.py` | CLI起動時の診断、FD切り替え失敗時の後始末、標準ストリームの欠落・切断・詰まり、結果出力の障害 |

報道発表の保存と一覧APIは、次のテストで確認します。

| テストファイル | 確認する内容 |
| --- | --- |
| `test_press_release_create.py` | 保存DTOの入力規約、空カテゴリと取得日時の正規化 |
| `test_press_release_save.py` | 取得結果から保存DTOへの変換、原本保存、重複除外、新規記事の分類 |
| `test_known_release_urls.py` | 差分取得の対象期間、既知URL、DB照会を省く条件 |
| `test_press_releases_api.py` | `PressReleaseListApiTest` でHTTP操作、`PressReleaseListOpenApiTest` で依存の差し替えを使わないOpenAPI検証 |

APIとscraperのテストでは、テスト本体を各`tests/test_*.py`、共有する補助コードや子プロセスから実行する補助コードを`tests/*_support.py`に置きます。
HTMLやJSONなどの入力データは`tests/fixtures/`に置きます。

トランザクション、子プロセス制御、診断を個別に確認する場合は、次のようにファイル名を指定します。

```bash
cd apps/api
PYTHONPATH=src uv run --locked --no-env-file python -m unittest discover -s tests -p 'test_fetch_and_save_transaction.py'
PYTHONPATH=src uv run --locked --no-env-file python -m unittest discover -s tests -p 'test_scraper_process.py'
PYTHONPATH=src uv run --locked --no-env-file python -m unittest discover -s tests -p 'test_cli_diagnostics.py'
cd ../..
```

保存DTO、既知URL取得、一覧APIのOpenAPI定義だけを個別に確認する場合は、次のように指定します。

```bash
cd apps/api
PYTHONPATH=src:tests uv run --locked --no-env-file python -m unittest \
  test_press_release_create test_known_release_urls test_press_releases_api.PressReleaseListOpenApiTest
cd ../..
```

[実データ統合テスト](../apps/api/integration_tests/test_real_snapshot.py)の[情報保護用の補助処理](../apps/api/integration_tests/real_snapshot_execution_support.py)は、合成データとMockで個別に確認できます。
[情報保護テスト](../apps/api/tests/test_real_snapshot_execution_safety.py)では、保存とcommitの分担、一覧APIに渡す条件と取得時間、失敗時に元の例外の詳細や記事・URL・応答の内容を診断に出さないことを確認します。
この確認には実データもDBも不要です。

```bash
cd apps/api
PYTHONPATH=src uv run --locked --no-env-file python -m unittest discover -s tests -p 'test_real_snapshot_execution_safety.py'
cd ../..
```

## scraper unittestを実行する

scraperのテストはAPIと別のディレクトリで実行します。

```bash
cd packages/scraper
PYTHONPATH=src uv run --locked --no-env-file python -m unittest discover -s tests
cd ../..
```

`packages/scraper/tests/`のCLIとHTTP取得のテストは、次の責務ごとに分けています。

| テストファイル | 確認する内容 |
| --- | --- |
| `test_cli.py` | 基本実行、引数検証 |
| `test_cli_archive.py` | 月別巡回、停止条件、rate limiterの共有 |
| `test_cli_output.py` | 出力保存、進捗、stdout抑制、エラー時の診断と出力ファイルの保持 |
| `test_cli_crawl_state.py` | 巡回stateの保存、再開、検証、削除 |
| `test_env_press_fetch.py` | 要求間隔、同一オリジンの転送、URL検証と応答の復号 |
| `test_robots_fetch.py` | robots.txtの確認と再利用、禁止時の未送信、通常取得の転送と診断 |
| `test_snapshot_fetch.py` | 全月保存時の送信先、転送拒否、応答と制限案内の検査、再開、件数指定との違い |

共通のCLIテスト補助は`cli_test_support.py`、子プロセスで警告を発生させる補助は`scraper_cli_subprocess_support.py`にあります。
robots.txtと全月保存のテストでは、`http_test_support.py`の合成HTTP応答を共有します。
個別実行では、巡回stateのテストも含めて`discover`にファイル名を指定します。

```bash
cd packages/scraper
PYTHONPATH=src uv run --locked --no-env-file python -m unittest discover -s tests -p 'test_cli_archive.py'
PYTHONPATH=src uv run --offline --no-python-downloads --locked --no-env-file python -m unittest discover -s tests -p 'test_robots_fetch.py'
PYTHONPATH=src uv run --offline --no-python-downloads --locked --no-env-file python -m unittest discover -s tests -p 'test_snapshot_fetch.py'
cd ../..
```

## CIの実行範囲と必須チェック

`.github/workflows/api-tests.yml`は、PRと`main`・Phaseブランチへのpushで動きます。
すべての変更で`git diff --check`を実行し、変更ファイルに応じてPythonテストを実行または省略します。

空白検査は、PRではbaseとの差分、既存ブランチへのpushではpush前との差分、新規ブランチの初回pushでは空ツリーとの差分を比較します。
空ツリーとの比較では既存ファイルの全行が追加扱いになるため、普段の差分に含まれない既存行も検査対象になります。
2026年9月30日の新規Phaseブランチ公開では、この比較により以前から存在するMarkdownの末尾2スペース5行が検出されました。
既存文書の強制改行を変更せずに検査との不整合を解消するため、Markdown用のパス別ルールを採用します。

空白検査のパス別ルールは、ルートの`.gitattributes`でローカルとCIに共有します。
Markdown（`*.md`）は、末尾2スペースによる強制改行を維持するため、`whitespace=-blank-at-eol`で行末空白を許容します。
この設定は2スペースだけに限定せず、1スペース・タブ・コードブロック内を含むMarkdownの行末空白全般に適用されます。
Markdownでも、末尾に追加された空行、インデント内のスペース直後のタブ、競合マーカーは引き続き検出します。
Markdown以外のファイルでは、行末空白の検査も維持します。
詳細は[Gitのwhitespace属性](https://git-scm.com/docs/gitattributes#_checking_whitespace_errors)を参照してください。

| 変更内容 | API unittest・Scraper unittest・PostgreSQL integration |
| --- | --- |
| Markdown（`*.md`）のみ | 3種類とも省略 |
| `apps/web/**`、ルートの`package.json`・`pnpm-lock.yaml`・`pnpm-workspace.yaml`、`infra/docker/web.Dockerfile`のみ | 3種類とも省略 |
| 上記のファイルだけを組み合わせた変更、または差分なし | 3種類とも省略 |
| 上記以外を一つでも含む変更 | 3種類とも実行 |

API・scraperのコード、テスト、Python依存、migration、固定カテゴリCSV、workflow、共有設定は実行対象です。
`.gitattributes`や`.editorconfig`の変更も共有設定として、Pythonテスト3種類の実行対象です。
改名では移動元の削除も判定するため、Pythonファイルを省略対象のパスへ移してもテストを実行します。
API unittestには実際のscraper子プロセスを使う確認があるため、Python内の実行範囲は分割していません。
省略対象の設定をPythonでも使うようにした場合は、変更判定も見直してください。

省略時、API・scraperジョブは理由を表示して成功し、Python環境の構築とテストstepを省きます。
DB統合ジョブはジョブ全体を省略するため、PostgreSQLサービスも起動しません。
変更判定や空白確認が失敗した場合、または判定結果が`true`・`false`以外の場合は、API・scraperジョブを失敗させます。
必須チェックが未報告になることを避けるため、workflow全体を`paths`などで省略する構成にはしません。

CIと手元の手順では、API・scraperの単体テストとPostgreSQL 17の統合テストに同じテストモジュールを使います。
手元の手順では、環境ファイルから設定を読み込まないように、CIの `uv run --locked` に `--no-env-file` を加えます。
CIのDB統合テストはGitHub Actions内の一時的なPostgreSQL 17を使い、開発DBやSupabaseには接続しません。
通常CIでは実データスナップショット検証1件をskipします。
確認結果は成功とskipを分けて記録し、CI全体の成功だけで製品テストを実行済みとは判断しません。

PRでは最新コミットだけでなく、baseからのPR全体の差分を判定します。
workflow変更を含むPRに文書だけのコミットを追加しても、Pythonテスト3種類は実行対象のままです。
workflow変更を含むPRでは3種類の実行経路を確認し、省略経路は変更を取り込んだPhaseブランチをbaseにした別のPRで確認します。
Phase 6-5の実行経路はPR #102とマージ後push、省略経路は文書のみのPR #103で確認済みです。
タスクブランチへのpush自体はworkflowの起動対象ではないため、pushだけで省略経路を確認することはできません。

### Web CIの実行範囲

`.github/workflows/web-checks.yml`はPRと`main`・Phaseブランチへのpushで起動します。
workflow全体にパス条件を付けず、変更判定と空白検査を実行してからWeb検証の実行・省略を決めます。
比較範囲は既存Python CIと同じくPR全体、push前後、新規ブランチは空ツリーとの差分です。
`.github/scripts/web-checks-required.sh`はNUL区切りと`--no-renames`で削除・改名元も判定します。

| 変更内容 | Web検証 |
| --- | --- |
| Markdown（`*.md`）のみ | 理由を表示して省略 |
| `apps/web/**`のMarkdown以外 | 実行 |
| ルートのマニフェスト・lockfile・workspace、Oxc設定、`.editorconfig`・`.gitattributes` | 実行 |
| workflow・CI判定スクリプト・Web Dockerfile | 実行 |
| `.dockerignore`・`infra/compose.production-test.yml` | 実行 |
| Python専用変更、その他上記の実行対象を含まない変更、差分なし | 理由を表示して省略 |

実行対象を一つでも含むと、Ubuntu 24.04、Node.js 24.24.0、pnpm 12.8.1でfrozen install、型生成、型チェック、lint、format確認、ビルド、Chromium画面テストを順に実行します。
ChromiumのLinux依存はActions内で取得し、ブラウザーとテスト生成物はルートの`tmp/playwright/`へ保存します。
画面テスト失敗時のtrace・スクリーンショットは`playwright-diagnostics` artifactで7日間保持する設定です。
[PR #112の初回Web CI](https://github.com/64-HiroByte/press-watch/actions/runs/38200939844)で、失敗時の保存stepの成功と`playwright-diagnostics` artifactの生成を確認済みです。
成功runではこのstepが省略されます。
変更判定や空白検査の失敗、不正な判定出力を成功や省略へ置き換えません。
新しくWebで使う共有設定や別のソース配置を追加した場合は、変更判定の対象も見直します。

新規workflow・ルートOxc設定・CI判定スクリプトの変更は、既存Python CIのAPI・scraper・一時PostgreSQLも実行対象にします。
実CI確認では対象SHA、実行step、実行・省略理由を確認し、ローカルの判定確認だけで実CIも確認済みとは扱いません。
実行経路はPR #102とマージ後pushで確認済みです。
省略経路は、統合済みの`phase-6/frontend`をbaseとする文書のみのPR #103で確認済みです。
commit・push・PR作成・マージ、GitHubの必須チェック・ruleset変更には、それぞれ定めた承認が必要です。

### 必須チェックの段階適用

テストの実行と、失敗時にマージを止めるGitHub rulesetの設定は別に管理します。
集約ジョブは追加せず、既存のジョブ名を個別に必須チェックへ指定しています。

| 対象・適用時期 | 必須チェック | 適用状況 |
| --- | --- | --- |
| `main` | `API unittest`・`Scraper unittest`・`PostgreSQL integration` | [protect-main](https://github.com/64-HiroByte/press-watch/rules/17208440)で適用済み |
| `phase-5/api` | `API unittest`・`Scraper unittest`・`PostgreSQL integration` | [protect-phase-5-api](https://github.com/64-HiroByte/press-watch/rules/24108046)で適用済み |

2026年9月28日にmainのscraper必須化とPhaseの3チェック必須化を適用しました。
2026年9月29日に[統合PR #91](https://github.com/64-HiroByte/press-watch/pull/91)でDBテストの報告・実行・成功と、他にmain向けのopen PRがないことを確認し、mainへDB統合の必須チェックを追加しました。
変更直前のrulesetを保存し、変更後にrulesetと各ブランチの適用ルールを再取得して、対象条件・必須チェック・提供元・例外設定を確認しました。
`protect-main`の対象はデフォルトブランチ（`~DEFAULT_BRANCH`、現在は`main`）で、DBチェック追加以外の既存設定は維持しています。
`protect-phase-5-api`は`refs/heads/phase-5/api`だけを対象とし、PR経由と3チェックを要求します。
削除禁止とforce push禁止は`main`の既存設定を維持し、Phase専用rulesetには追加していません。
将来のPhaseブランチへの適用は、各Phaseの開始時に確認します。

両rulesetは`active`で、対象の除外とbypass actorは空です。
すべての必須チェックの提供元はGitHub Actions（`integration_id: 15368`）です。
PRの必須レビュー数は0で、CODEOWNER承認・最終pushの承認・会話解決の要求と、古い承認の取り消しは無効です。
指定レビュアーは空で、マージ方式は`merge`・`squash`・`rebase`を許可しています。
最新baseへの追従義務（`strict_required_status_checks_policy`）とブランチ作成時のチェック免除（`do_not_enforce_on_create`）は、ともに`false`です。
最新化を必須にしていないため、baseが更新された後の組み合わせまで常に検証する保証はありません。
Phase全体をmainへ統合する前には、PRのhead SHAに加え、CIがcheckoutしたマージ結果のSHAとその親コミットを確認し、最新のmain・Phaseの組み合わせを検証できていることを確かめます。
一致しない場合は統合を止め、現在の組み合わせを検証する方法と必要な追加承認を確認します。
[既存runの再実行](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/re-run-workflows-and-jobs)は元のSHAとrefを使用するため、base更新後の組み合わせを確認した証拠にはなりません。

2026年9月29日の設定確認時点では、mainへのDB統合workflowの取り込みは統合PR #91のマージ待ちでした。
DB統合ジョブを含まないmain向けPRは必須チェックが未報告になるため、設定変更前に既存PRへの影響を確認しています。
当時は、CI見直しの完了とPhase 5全体の完了・main統合を区別して確認しました。
その後、[統合PR #91](https://github.com/64-HiroByte/press-watch/pull/91)はmainへマージ済みです。
Phase 5の確認結果は[確認実績](#phase-5の確認実績)、現在の進捗と残作業は[タスク一覧](tasks.md)を参照してください。

### 実行経路と省略経路の確認状況

#### Phase 6-5の確認実績

PR #102とマージ後のPhaseへのpushについて、各jobのstepとログを確認しました。
job全体の成功だけでなく、検証stepが実行されて成功し、Web・API・scraperの省略通知stepは実行されなかったことを確認しています。

| 対象 | head SHA | 実CI |
| --- | --- | --- |
| PR #102 | `71772f2ae12ab80618ff5e3b1490c9aa44df1308` | [Web checks](https://github.com/64-HiroByte/press-watch/actions/runs/37645292645)・[Python tests](https://github.com/64-HiroByte/press-watch/actions/runs/37645292413) |
| マージ後の`phase-6/frontend`へのpush | `af34c0d875741b0d12aef098a796de40285b8b76` | [Web checks](https://github.com/64-HiroByte/press-watch/actions/runs/37649495029)・[Python tests](https://github.com/64-HiroByte/press-watch/actions/runs/37649495024) |
| PR #103（文書のみ・検証省略） | `703b3fce4f26ce0725a3d86d31bb316091e6a647` | [Web checks](https://github.com/64-HiroByte/press-watch/actions/runs/37734517894)・[Python tests](https://github.com/64-HiroByte/press-watch/actions/runs/37734517872) |

PR #102の各jobがcheckoutしたマージ結果は`81dc6b8a0f0c6127df3de212e952bb1787c70f17`です。
その親は当時のbase `2ef556f82fc59f74d5519ad5ba940d243944f7f6`と上記のPR headに一致し、変更判定・空白検査はbaseからこのマージ結果までを比較しました。
マージ後pushの各jobは実際のマージコミット`af34c0d875741b0d12aef098a796de40285b8b76`をcheckoutし、push前の`2ef556f82fc59f74d5519ad5ba940d243944f7f6`から比較しました。
両比較範囲にはworkflow・CI判定スクリプト・Webソース・依存の変更が含まれるため、WebとPythonの両方が実行対象です。

- Webでは変更判定・空白検査、frozen install、型生成・型チェック、lint、format確認、本番ビルド、ChromiumとLinux依存の導入、画面テストの各stepが成功しました。
  両runのログでlintの警告・エラー0件、format適合、Playwrightの3テスト成功を確認しました。
  CLIと同じ共通scripts・Oxc設定を参照し、format確認の対象にMarkdownを含めていません。
- PythonではAPI・scraper・PostgreSQL統合のテストstepが省略されずに実行され、成功しました。
  両runのログでAPI 256件成功、scraper 138件成功、DB統合64件中63件成功・1件skipを確認しました。
  DBのskipは専用runnerでだけ実行する実データスナップショット検証であり、通常CIの対象外です。
- 画面テストの保証範囲はMock表示と本番`/mock`の404であり、API接続・検索の製品動作は確認していません。
  失敗時artifactアップロードは実CIでは未確認で、上記の成功runでは該当stepが省略されました。
- 同構成の省略経路は、`phase-6/frontend`をbaseとする文書のみの[PR #103](https://github.com/64-HiroByte/press-watch/pull/103)で確認しました。
  変更判定jobがcheckoutしたマージ結果は`8de12e7006bee5c81caeed4e555ad81598b30558`で、その親はbase `af34c0d875741b0d12aef098a796de40285b8b76`と上記のPR headに一致しました。
  両workflowの空白検査・変更判定はこのbaseからマージ結果までを比較し、差分が3つのMarkdownのみのためWeb・Pythonとも検証不要と判定しました。
  Webの`Detect Web changes`と空白検査、`Skip Web validation`は成功し、Web validationのcheckout・環境準備・依存取得・型生成・型チェック・lint・format確認・ビルド・Chromium導入・画面テストは省略されました。
  Pythonの`Detect changes`と空白検査、`Skip API unit tests`・`Skip scraper unit tests`は成功し、API・scraper検証jobのcheckout・Python／uvの環境準備・テストstepは省略されました。
  PostgreSQL integrationはjob全体が省略され、runner未割当・stepなしで、PostgreSQLサービスも起動していません。
  Web validation・API unittest・Scraper unittestの成功は省略通知の正常終了であり、製品テストを実行して成功した結果ではありません。
  上記の証拠runはDocs追記前のheadを対象とし、追記後の最新headのCI確認はPRと最終報告で別に示します。
- 文書のみのPRを省略経路の代表例とし、すべての変更組合せを実CIで確認したとは扱いません。
  既存のローカル変更判定16ケースの確認は、実CIの証拠と分けて再利用します。

ローカルでは、秘密ファイルを含めない一時環境でfrozen install・型生成・型チェック・lint・format確認・ビルド・画面テスト3件の成功を確認しています。
型・lint・format・画面テストの負例と、lint例外の対象外で6ルールすべてが違反を検出することも確認済みです。
検証用ファイルを削除した後の成功も確認しています。

#### Phase 5の確認実績

- main向け[統合PR #91のCI](https://github.com/64-HiroByte/press-watch/actions/runs/36440452446)を2026年9月29日に確認しました。
  対象のPhase先端は`780937b1f9dcb5123ebecf01f5dd8f8ad4a15fa1`で、API 256件成功、scraper 138件成功、DB統合64件中63件成功・1件skipを実ログから確認しました。
  各テストstepは実行されて成功し、DBのskipは通常CIの対象外である実データスナップショット検証です。
  全ジョブがcheckoutしたマージ結果は`23833c1fc4ed8e26bd7604adb87e21de59a61a34`で、親コミットはmainの`b9ed483b17b9c496d36090d8693cd14303a0be4f`と上記のPhase先端に一致しました。
  設定変更後に`gh pr checks 91 --required`で3種類が必須として認識され、この統合PRのCIが3種類とも成功していることを確認しました。
- 実行経路は[PR #87のCI](https://github.com/64-HiroByte/press-watch/actions/runs/36388456975)で、API・scraper・DB統合のテストstepの実行と成功を確認済みです。
  前タスクで確認した件数は、API 256件成功、scraper 138件成功、DB統合64件中63件成功・1件skipです。
  DB統合のskipは通常CIで意図した実データスナップショット検証です。
- 文書専用変更の省略経路は[PR #88のCI](https://github.com/64-HiroByte/press-watch/actions/runs/36410395503)（先端`eb5225d`）で確認済みです。
  空白確認・変更判定は成功し、API・scraperは省略stepが成功、Python・uvのセットアップとテストstepはskipでした。
  DB統合はジョブ全体がskipし、runner未割当・stepなしのためPostgreSQLサービスも起動していません。
  `gh pr checks 88 --required`で3ジョブが必須として認識され、API・scraperの成功とDB統合のskipでチェック条件を満たすことを確認しました。
  下書き状態によるマージ制約と、必須チェックの成否を分けて確認しました。
  以後の追記コミットでも、push後に最終的なPR先端に対応するチェックを確認します。
- フロントエンド専用変更の判定は、前タスクのローカル検証を再利用します。
  今回実CIで直接確認する範囲は文書専用変更です。

## PostgreSQL 17 DB統合テストを実行する

DB統合テストは既存のAPI unittestと別ディレクトリ、別コマンドで実行します。

リポジトリルートで[ローカルDocker接続先](local-development.md#ローカルdocker接続先)を確認し、確認したcontextを `PW_DOCKER_CONTEXT` に設定します。
停止中も含め、専用projectの既存コンテナやネットワークが表示されたら、削除せずに実行を止めます。
ポート55432に別の処理がある場合や、回収まで専用projectを単独で使えない場合も停止します。
このrunnerは専用projectでコンテナを再作成し、異常終了時にも回収処理を行います。

```bash
pw_check_docker && env -u DOCKER_HOST docker --context "${PW_DOCKER_CONTEXT:?}" ps -a \
  --filter label=com.docker.compose.project=press-watch-postgresql-integration
```

同じシェルで次を実行します。
通常のDB統合テストでは `pw_integration` で子プロセスの起動・回収まで同じcontextへ固定します。
実データを扱う場合は[専用runnerの隔離手順](#完成済み実データスナップショットを検証する)を使います。

```bash
pw_integration() (
  pw_check_docker || exit 1
  existing=$(env -u DOCKER_HOST docker --context "$PW_DOCKER_CONTEXT" ps -aq \
    --filter label=com.docker.compose.project=press-watch-postgresql-integration) || exit 1
  networks=$(env -u DOCKER_HOST docker --context "$PW_DOCKER_CONTEXT" network ls -q \
    --filter label=com.docker.compose.project=press-watch-postgresql-integration) || exit 1
  if [ -n "$existing$networks" ]; then
    printf 'テスト専用projectの既存コンテナまたはネットワークがあります。\n' >&2
    exit 1
  fi
  cd apps/api || exit 1
  env -u DATABASE_URL \
    -u PRESSWATCH_DB_CA_CERT \
    -u PRESSWATCH_TEST_DATABASE_URL \
    -u PRESSWATCH_TEST_POSTGRES_PASSWORD \
    -u PRESSWATCH_REAL_SNAPSHOT_PATH \
    -u PRESSWATCH_SNAPSHOT_20261222_SHA256 \
    -u DOCKER_HOST \
    DOCKER_CONTEXT="${PW_DOCKER_CONTEXT:?}" PYTHONPATH=src \
    uv run --locked --no-env-file python -m "$@"
)
pw_integration integration_tests.run
```

このコマンドは`infra/compose.test.yml`を使い、テスト専用PostgreSQL 17を`127.0.0.1:55432`で起動します。
実行ごとに一時的なテスト専用パスワードを生成します。
`--no-env-file` も指定し、uvが環境ファイルから除去済みの設定を読み戻すことを防ぎます。
製品DB、外部のテストDB、実データスナップショット、別のDocker接続設定を親shellから引き継がず、ローカルCompose経路へ固定します。
親shellのlibpq用`PG*`環境変数は子プロセスへ引き継がず、SQLAlchemyとAlembicの接続先IPを`127.0.0.1`、`search_path`を`public`へ固定します。

テストはDBを変更する前に、接続URLのdriver、host、port、DB名、ユーザー名を検証します。
実接続後もDB名、ユーザー名、PostgreSQLのメジャーバージョン、`current_schema()`が`public`を返すこと、migration管理外テーブルがないことを確認します。
安全条件を満たさない場合は、Alembic migrationやデータ操作を開始せずに失敗します。

安全確認後、テスト専用DBだけを`downgrade base`で初期化し、既存migrationを`upgrade head`まで適用します。
実スキーマ、PostgreSQL固有の配列型、ILIKE、固定カテゴリの制約と削除規則を確認します。
通常のDBテストでは、外部transactionを終了時にrollbackしてテストデータを分離します。
既存のmigration再適用テストでは、一度commitしたデータが`downgrade base`と`upgrade head`によるDB再構築で消えることを確認します。
固定カテゴリmigrationの部分downgradeテストでは、報道発表1行をcommitし、旧head`9f2c7a4e1d63`で新3テーブルだけが消えてその行が残ることと、現在head`a51eab6808f3`への再upgrade後も同じ行が残ることを確認します。

固定カテゴリseedのテストは外側のtransactionに包まず、CLI自身のcommit・rollbackを実際のDBへ反映します。
初回投入、書込みのない再実行、不足補完、不整合拒否、途中失敗の取消、既存ID・原本・分類結果の保持を別Sessionから確認します。
確認後は、成功・失敗にかかわらずテストデータを外部キーに沿った順序で削除します。

新規保存時の分類テストでも、CLI自身のcommit・rollbackを実際のDBへ反映します。
原本と分類結果を一緒に保存し、重複した記事は既存の行を保つことを別の接続から確認します。
新規記事の分類に必要な定義がない場合や、定義が一致しない場合は保存を拒否することも確認します。
分類結果を1,000組ずつ登録し、途中で失敗した場合は先に保存した分まで取り消すことを確認します。
ルール取得は新規行がある保存呼出しで2 SELECT、全件skipでは0回であることも確認します。

再分類テストでは、CLIの全件置換・再実行、原本全列と定義の保持、0件でも行うルール検証を別接続から確認します。
実際の外部キー違反と、後半バッチの取得・判定・削除失敗や中断で、削除済みの旧分類も含めて全体がrollbackされることを確認します。
repositoryへ一部IDを渡すテストでは指定外IDの結果保持を確認し、全件対象のCLIテストとは区別します。
再分類区間のSELECT・INSERT・DELETE・UPDATEを専用listenerで数え、SQL本文やパラメーターは保存しません。

カテゴリ絞り込みテストでは、合成データを用意してHTTPから実際のrepositoryを通します。
単一・複数OR、タイトル検索とのAND、文字としての`%`・`_`、未分類・未定義・定義未投入、ページ境界と重複防止を確認します。
保存済みの全所属を検索カテゴリ以外も含めて返し、挿入順・数値ID・slug順と異なる表示順、所属なしの空配列も確認します。
API要求中は種別ごとのSQL回数だけを数え、記事のあるページは件数・記事・所属の3 SELECT、件数取得で判定できる0件・超過ページは1 SELECTで書込みがないことを確認します。
同じ取得経路でページ内の記事数を1・10・50・100件に変えても3 SELECTであることを確認し、fixture準備や検証用照会は要求区間の計測に含めません。
件数取得後の同時更新で一覧が空になる応答はunittestで確認し、所属取得を省略して取得済みの件数と要求ページを保持します。
要求前後の原本全列・カテゴリとキーワードの定義・分類結果を比較し、更新されないことも確認します。

公開日範囲検索のテストも、同じ合成データとHTTP・実repositoryの経路を使います。
両端の当日を含み前後を除くこと、片側・未指定・同日・正常0件、タイトルとカテゴリORとのANDを確認します。
ページ送り用には範囲内の21件と、タイトル・所属は一致する範囲外の行を用意します。
日付で絞り込んでから件数・一覧・ページを求めること、同日のID降順・重複防止・全所属・超過ページの要求ページ保持を確認します。
要求中だけを計測して記事ありは3 SELECT、件数で判定できる空ページは1 SELECTと書込みの不在を確認し、原本・カテゴリ・キーワード・所属の4テーブル全列を要求前後で比較します。
同時更新で記事取得結果が空になる場合は日付条件付きのunittestで確認し、実DBの合成データでは同時更新を起こしません。
日付の形式・実在日・逆順の422と、Session終了失敗時の元の422の保持・初期化失敗の優先順位は、実dependencyを使うunittestで確認します。
この検証は専用DB上の合成データを対象とし、常設DBの準備や開発DB・Supabase・実データの検証を完了したものではありません。

固定カテゴリ選択肢のテストもHTTPから実際のrepositoryを通します。
挿入順・数値ID・slug順と異なる表示順、正常0件、分類キーワードや記事がなくても定義を取得できることを確認します。
要求区間のSQLは定義あり・0件とも1 SELECTで書込みがなく、要求前後の原本・カテゴリ・キーワード・分類結果の全列が保持されることを確認します。
SQL本文やパラメーターは記録せず、操作種別と回数だけを数えます。

テストデータはtmpfsに置かれ、成功時と失敗時のどちらでもテスト専用Compose projectを停止します。
通常の開発DBが使う`127.0.0.1:5432`、`postgres17_data`、旧`postgres_data`、Supabaseには接続しません。
`55432`が別のプロセスに使われている場合は、別ポートへ自動で切り替えずに起動を失敗させます。

### 完成済み実データスナップショットを検証する

環境省報道発表の全月取得JSONを、専用runnerからテスト専用PostgreSQL 17へ投入します。
パスだけを指定すると[初回取得の34,421件](data-operations.md#永続開発dbで実データを確認する)、`--snapshot-2026-12-22` を付けると[2026年12月22日取得の34,797件](scraping-env-go-jp.md#phase-8の全月取得結果)を検証します。
[公開前の本番記事スナップショット](deployment.md#バックアップと公開前の復元確認)は別の手順で照合します。

1. Git管理外の原本と保全記録を読み取り専用で扱い、引き継いだ件数・SHA-256・その原本の巡回が初めて完了した日時を照合します。
   2026年12月22日の巡回は再開後に初めて完了し、その後JSONを再生成していません。
   投入日時やファイル更新日時は使わず、不一致時は期待値を変更せずに停止します。
2. [APIの隔離手順](#既存テストでの確認)に沿って、APIのソース、`integration_tests`、`request_rate_limit_test_support.py`、migration、設定、lockfileと `infra/compose.test.yml` を同じ相対位置に用意します。
   依存関係の準備（`uv sync --locked`）から空の環境を使い、一時HOME・一時領域・必要なPATH・`PYTHONPATH=src` を設定します。
   外部のDB設定、`PRESSWATCH_DB_CA_CERT`、既存のテスト用設定や `PG*` を引き継ぎません。
3. [Docker CLIの隔離例](production-docker.md#合成データによる検証手順)のうち、専用の `DOCKER_CONFIG`、Composeプラグイン、認証ヘルパーを含まないPATH、既知のローカルUnix socketへの固定を使います。
   runnerが `docker` を起動できるよう、一時binにDocker CLIへのリンクを置きます。
   一時HOMEに切り替える前に確認したsocketの絶対パスを使い、最初の確認から回収まで同じ `DOCKER_HOST` を維持します。
   `DOCKER_HOST` を解除する `pw_integration` は通しません。
4. 同じ隔離環境で次の関数を定義し、起動直前にコンテナ（停止中を含む）とネットワークをComposeのプロジェクトラベルと名前で別々に確認します。
   確認に失敗した場合や、どちらかの条件に一致する資源がある場合は、既存資源を削除せずに停止します。
   ポート55432の競合、並行利用、接続先の不確実性がある場合も開始しません。

   ```bash
   pw_check_snapshot_project() (
     project=press-watch-postgresql-integration
     for filter in "label=com.docker.compose.project=$project" "name=$project"; do
       containers=$(docker ps -aq --filter "$filter") || exit 1
       networks=$(docker network ls -q --filter "$filter") || exit 1
       if [ -n "$containers$networks" ]; then
         printf 'テスト専用projectの既存コンテナまたはネットワークがあります。\n' >&2
         exit 1
       fi
     done
   )
   ```

5. 隔離コピーの `apps/api` で、検証する原本の絶対パスを `snapshot_path` に指定し、次のどちらか一方を実行します。
   `--snapshot-2026-12-22` を指定するときだけ、照合済みの保全記録のSHA-256を `PRESSWATCH_SNAPSHOT_20261222_SHA256` に設定して子プロセスへ渡します。
   入力ファイルから計算した値を期待値にせず、原本・保全記録・保存先・接続情報をログやGitに残しません。

初回取得（Issue #70）

```bash
pw_check_snapshot_project && .venv/bin/python -B -m integration_tests.run_real_snapshot "${snapshot_path:?}"
```

2026年12月22日取得（34,797件）

```bash
pw_check_snapshot_project && .venv/bin/python -B -m integration_tests.run_real_snapshot --snapshot-2026-12-22 "${snapshot_path:?}"
```

runnerはCompose起動前にSHA-256、JSON構造、件数、各項目の型、保存DTO、詳細ページURLの重複、取得完了日時の形式を検証します。
通常のDB統合テスト一式も実行し、実データテストでは原本を同じ条件で再検証してから専用DBを初期化します。
初回保存をcommitし、一覧・検索の確認後、同じDBの別Sessionで同じデータを再投入します。
両方のcommit後にDB記事件数と全行の取得日時を検査し、これらの照会は保存時のSQL回数に含めません。

実データテストの集計出力がなければ、通常CIと同様にこのテストがskipされた可能性があるため合格にしません。
集計出力と期待件数を照合し、テスト一式の成功とrunnerの終了コード0を確認します。
先行テストの失敗後も後続のテストが再度安全確認を行ってDBを初期化する場合があるため、失敗時は実行済みの範囲を確認します。
成否にかかわらず、runnerの回収処理後に専用コンテナ・ネットワークの残存とポート解放を確認し、原本のSHA-256を再照合します。

#### Phase 8の隔離DBへの投入と再投入の結果

2026年12月24日、`f66a1e4` に専用runner・実データ統合テスト・runner単体テストの変更を加え、macOS arm64、Python 3.14.3、uv 0.11.2、PostgreSQL 17.10で検証しました。
初回と再投入のどちらも、全記事の取得日時は `2026-12-22T02:57:21.955441Z` と一致しました。

| 操作 | 投入前 | 新規保存 | スキップ | commit後 | 取得日時の不一致 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 初回投入 | 0 | 34,797 | 0 | 34,797 | 0 |
| 再投入 | 34,797 | 0 | 34,797 | 34,797 | 0 |

一覧は50件ずつで全696ページ、最終47件、697ページ目は0件でした。
「気候変動」のタイトル検索は705件で、保存結果と各検査対象ページのURL順も原本から求めた期待値と一致しました。
保存区間のSELECT・INSERTは初回が2回・70回（記事35回、分類35回）、再投入が0回・35回（分類0回）でした。

実データを含むDB統合テストは73件すべて成功し、runnerは終了コード0でした。
API単体テストは316件成功・Linux専用11件skip、scraperは177件成功・Linux専用1件skipでした。
初回原本の選択と子プロセスへの検証条件の引き渡しは模擬テストで確認し、初回原本は再投入していません。
専用コンテナ・ネットワークの撤去、ポート解放、検証前後の原本のSHA-256一致を確認しました。

実DBでの検証を終えた後、原本を指定するオプションと環境変数の名前に取得日を使うよう変更しました。
変更後は関連単体テスト22件とCLIの動作を確認し、実DBへの投入・再投入は再実行していません。

## Phase 8のセキュリティ更新の検証

2026年12月25日、`c431b16`に依存更新を加えた候補を[隔離環境](#隔離検証の準備と実行経路)で検証しました。
対象版と更新を見送った理由は[配置手順](deployment.md#2026年12月25日の公開候補の判断)を参照してください。

| 対象 | 確認結果 |
| --- | --- |
| Web | Node.js 24.24.0、pnpm 12.8.1でグローバル仮想ストアを無効にし、更新した51配布物の公開後24時間経過とnpmのintegrityを照合。frozen install、型生成・型チェック、lint、format確認、本番ビルド、模擬APIを使うPlaywright 198件が成功 |
| API・scraper | macOS arm64、Python 3.14.3、uv 0.13.11で両lockfileから再現。API 327件とscraper 178件のうちmacOSでスキップした11件と1件はLinuxコンテナで実行し、全件成功 |
| PostgreSQL 17 | 専用の一時DBで統合テスト72件が成功。実データスナップショットの1件は対象外 |
| 本番用イメージ | Linux arm64でWeb・API・job・scheduled-jobをビルド。非rootでの起動、standaloneのsharp 0.35.6によるPNG生成を確認 |
| 定期取得 | `scheduled-job`は通信なしの`--prepare-only`で終了コード0。外部通信を遮断した新規`job`では空のキャッシュから`uv run --locked`でscraperを起動し、合成HTMLで初回62件保存、再投入62件スキップを確認 |
| WebとAPIの接続 | [合成データの7ページ](production-docker.md#docker内のhttp照合)で記事の件数とタイトルを照合。未設定・匿名・Basic認証に戻した各状態でJS・CSSと第三者表示を確認。APIの422、429と待機後の200を確認 |

HTTPで直接照合する場合は、Webが生成する順序で検索条件を指定します。
例えば`?q=土壌&categories=air`の順にします。
順序が異なると、ブラウザーでURLが正規化されるまで初回HTMLには一覧が含まれません。
この結果には本番配置、実サイトの巡回、今回の差分に対するGitHub Actionsの実行は含みません。

### Pythonの信頼ストアの追加確認

2026年12月26日、前日と同じLinux arm64のAPI（イメージID先頭 `0f8830ca50e8`）と`scheduled-job`（`f67dbe307b0f`）を再構成し、通信を遮断して確認しました。
APIとscraperの各Python 3.14.10で`ssl.get_default_verify_paths()`を調べ、CAファイルに加えて[証明書ディレクトリのハッシュ名のファイル](https://docs.openssl.org/3.5/man3/SSL_CTX_load_verify_locations/)も個別に読み込みました。
どちらの環境でも、CAファイルの148件とディレクトリの148件は証明書の内容が一致し、`emSign ECC Root CA - G3`はありませんでした。
APIのcertifi 2026.10.18の117件にも対象はありませんでした。
検証時は`SSL_CERT_FILE`と`SSL_CERT_DIR`の指定はありません。
この結果は[ホストのPython](local-development.md#ホストでの依存取得と実サイトへの接続)やRailwayの稼働環境には適用できません。

## Webのテストと検証

### Phase 7のNode.jsセキュリティ更新

[24.22.3](https://nodejs.org/en/blog/release/v24.22.3)で、2026年11月11日公開の[セキュリティ修正](https://nodejs.org/en/blog/vulnerability/november-2026-security-releases/)を取り込みます。

2026年11月1日にNode.jsを24.21.0から24.22.2へ更新し、ルートVolta・Webの継承設定・Web Dockerfile・Web CIの版指定を揃えました。
[24.22.1](https://nodejs.org/en/blog/release/v24.22.1)のDNS・TLS・Brotli・HTTP等のセキュリティ修正と、[24.22.2](https://nodejs.org/en/blog/release/v24.22.2)のV8・stream修正を取り込みました。

#### 隔離検証の準備と実行経路

[画面テストの許可ファイル](#webの画面テスト)だけを更新前後の別コピーへ用意し、既存依存・生成物・秘密ファイル・認証設定を含めません。
Dockerのbuild contextも同じ許可ファイルから別に作り、ローカル検証後の`node_modules`・`.next`を渡しません。
依存はnpm公開レジストリ、Node.jsは公式配布元、ChromiumはPlaywright公式配布先から取得します。

必要ファイルをコピーした検証環境へ移動してから、コマンドを次の環境で起動します。
`validation_root`は今回作成した検証領域の絶対パスとし、設定・cache・state・storeの空ディレクトリをその中へ作成します。
`node_bin`には比較対象のNode.js実体があるディレクトリを指定します。
Node.jsを複数版で比較する場合は、それぞれの実体が入ったディレクトリを指定します。
`pnpm_bin`には確認したpnpm実行ファイルの絶対パスを指定します。

```bash
env -i \
  HOME="$HOME" PATH="$node_bin:$(dirname "$pnpm_bin"):/usr/bin:/bin" \
  LANG=en_US.UTF-8 TMPDIR="$validation_root" \
  XDG_CONFIG_HOME="$validation_root/config" \
  XDG_CACHE_HOME="$validation_root/cache" \
  XDG_STATE_HOME="$validation_root/state" \
  PNPM_CONFIG_NPMRC_AUTH_FILE=/dev/null PNPM_CONFIG_USERCONFIG=/dev/null \
  NPM_CONFIG_USERCONFIG=/dev/null NPM_CONFIG_GLOBALCONFIG=/dev/null \
  PNPM_CONFIG_REGISTRY=https://registry.npmjs.org/ \
  PNPM_CONFIG_STORE_DIR="$validation_root/store" \
  PNPM_CONFIG_CACHE_DIR="$validation_root/cache/pnpm" \
  NEXT_TELEMETRY_DISABLED=1 \
  PLAYWRIGHT_BROWSERS_PATH="$PWD/tmp/playwright/browsers" \
  PLAYWRIGHT_SKIP_BROWSER_GC=1 \
  "$pnpm_bin" install --frozen-lockfile
```

同じ環境指定で、型生成・型チェック・lint・format確認・build・ブラウザー取得・通常画面テスト・再型チェック・frozen再インストールを実行します。
pnpm自身はネイティブ実行ファイルのため、版表示だけでWebが使うNode.js版を判定しません。
frozen install後、検証コピーのルートと`apps/web`で`node -p 'process.version + " " + process.execPath'`と`pnpm exec node -p 'process.version + " " + process.execPath'`を確認します。
インストール前の`pnpm exec`は`verifyDepsBeforeRun: error`で拒否されるため、依存確認を緩めず実行順序を守ります。

pnpmはユーザーの`.npmrc`だけでなく、macOSでは`~/Library/Preferences/pnpm/config.yaml`も読みます。
そのため、npm設定の無効化に加えて`PNPM_CONFIG_NPMRC_AUTH_FILE`と`XDG_CONFIG_HOME`を指定し、認証情報を含みうるファイルへのフォールバックを防ぎます。
[公式設定手順](https://pnpm.io/configuring#global-configuration)と[pnpm 12.8.1の認証設定の実装](https://github.com/pnpm/pnpm/blob/v12.8.1/pnpm/crates/config/src/auth_sources.rs)を参照します。

Docker CLIも検証専用の設定ディレクトリを使い、既存の`~/.docker/config.json`やcontext設定を読み取り・コピーしません。
通常のDocker CLIは、認証情報を含みうるホストのproxy設定をbuild argsやコンテナ環境変数へ自動反映するため、build contextやマウントから秘密ファイルを除くだけでは不十分です。
また、空のディレクトリを`DOCKER_CONFIG`に指定しても、macOSではPATH上の`docker-credential-osxkeychain`を自動検出します。
[Docker CLI設定](https://docs.docker.com/reference/cli/docker/#configuration-files)、[proxyの自動反映](https://docs.docker.com/engine/cli/proxy/)、[認証helperの検出](https://docs.docker.com/reference/cli/docker/login/#default-behavior)を参照します。

再検証では、承認済みの`validation_root`内に専用設定を新規作成し、次の関数を同じシェルで使います。
この例はmacOSのDocker Desktopで、既知のローカルsocketへ接続する構成です。
PATHは`/usr/bin:/bin`に限定し、認証helperが見つかった場合やsocketが存在しない場合は停止します。
BuildxはDocker Desktop同梱の実行ファイルだけを専用設定から参照し、DockerのbinディレクトリをPATHへ追加しません。
別の配置・OSではCLI・socket・認証helperの探索条件を先に確認し、既存contextや通常のPATHへ自動的に戻しません。

```bash
test -x /Applications/Docker.app/Contents/Resources/bin/docker || exit 1
test -x /Applications/Docker.app/Contents/Resources/cli-plugins/docker-buildx || exit 1
docker_validation_config="$(mktemp -d "${validation_root:?}/docker-cli.XXXXXX")" || exit 1
mkdir "$docker_validation_config/cli-plugins" || exit 1
ln -s /Applications/Docker.app/Contents/Resources/cli-plugins/docker-buildx \
  "$docker_validation_config/cli-plugins/docker-buildx" || exit 1

docker_validation_cli() {
  test -d "${docker_validation_config:?}" || return 1
  test -S "$HOME/.docker/run/docker.sock" || return 1
  if env -i PATH=/usr/bin:/bin /bin/sh -c \
    'command -v docker-credential-osxkeychain >/dev/null 2>&1'; then
    printf '%s\n' '認証helperが見つかったため、Docker検証を中止します。' >&2
    return 1
  fi
  env -i HOME="$HOME" PATH=/usr/bin:/bin TMPDIR="${validation_root:?}" \
    DOCKER_CONFIG="$docker_validation_config" \
    DOCKER_HOST="unix://$HOME/.docker/run/docker.sock" \
    BUILDX_CONFIG="$docker_validation_config/buildx" \
    /Applications/Docker.app/Contents/Resources/bin/docker "$@"
}
```

以後のDocker操作は`docker_validation_cli build ...`・`docker_validation_cli run ...`のように呼び出し、終了・専用資源の削除まで同じ経路を使います。
`env -i`で既存のDocker接続先・TLS・proxy等の環境変数も引き継がず、ホストの設定・認証ストア・シェル起動ファイルを変更しません。
専用設定へlogin情報やproxy設定を追加せず、匿名取得や接続に失敗した場合は停止して原因と必要な承認を確認します。
この隔離はホストのCLI側を対象とし、Docker Desktop・daemon側の既存ネットワーク設定は変更しません。

Docker内で開発時の型チェックやlintを確認するときは、Web Dockerfileの`development`ターゲットを使い、`.oxlintrc.json`・`.oxfmtrc.json`・`.editorconfig`・`.gitattributes`を検証コピーから`/workspace`の対応位置へ読み取り専用でマウントします。
コンテナ内のルートで`pnpm install --frozen-lockfile`を実行し、ルートの開発依存であるOxlint・Oxfmtも確認します。
ホストの認証設定や既存ボリュームは渡さず、pnpmの認証・グローバル設定は同様に隔離します。
`XDG_CACHE_HOME`を切り替える場合、Corepackにはビルド時の取得先`COREPACK_HOME=/root/.cache/node/corepack`を明示します。
pnpm storeもビルド時の`/root/.local/share/pnpm/store`を使い、コンテナ内の既存依存と整合させます。
このキャッシュ・storeは専用コンテナ内にあり、ホストの既存設定を変更しません。
`COREPACK_ENABLE_NETWORK=0 pnpm --version`で取得済みの12.8.1を使えることも確認します。

コンテナ内の合成応答サーバーは`127.0.0.1:3107`、本番Webは`0.0.0.0:3000`で起動し、Webの接続先をその合成応答サーバーに限定します。
ホストへの公開は`127.0.0.1:3108:3000`だけとし、`http://localhost:3108/`で確認します。
ローカルの通常画面テストでは[使用ポート](#webの画面テスト)を確認し、ポート占有時は既存サーバーを再利用・終了せず検証を止めます。
検証終了時は今回起動したサーバー・コンテナを終了し、専用イメージとDocker CLI専用設定を含む検証用ディレクトリを削除します。
Voltaの取得キャッシュはプロジェクトで継続利用し、Dockerの共有キャッシュは一括削除しません。

#### 2026年11月1日の検証結果と残る確認

| 確認項目 | macOS arm64 | Web単体Docker / Linux arm64 |
| --- | --- | --- |
| 更新前後のNode.js実体 | 24.21.0 / 24.22.2、Volta実体とpnpm子プロセスを確認 | 24.21.0 / 24.22.2、`/usr/local/bin/node`とpnpm子プロセスを確認 |
| pnpm・依存再現性 | 12.8.1、frozen install・再インストール成功、lockfile不変 | 12.8.1、Corepack経路とネットワーク禁止時の版確認、frozen install・再インストール成功、lockfile不変 |
| 型生成・型チェック・lint・format確認・本番build | 更新前後とも成功 | 更新前後とも成功 |
| 通常画面テスト | 更新前176件・更新後176件が成功し、テスト後の型チェックも成功 | 通常画面テスト一式は未実施。下記の本番画面比較を実施 |
| sharp | 更新前後とも0.35.5の読み込み・PNG生成成功 | 更新前後とも0.35.5の読み込み・PNG生成成功 |

ローカルとDockerの両方で、合成応答に接続した本番画面をPC 1280×720・モバイル390×844で比較しました。
更新前後で文言・タイトル・日本語設定は一致し、ブラウザーのconsole警告・エラーとpageerrorはありませんでした。
モバイル画像は完全一致し、PC画像は11画素の微小差がありましたが、差分領域を目視して文言・配置の差がないことを確認しました。
productionの`/mock`・`/ui-foundation`はHTTP 404でした。

ビルドと画面の検証は一時コピーで行いました。

Node.js更新はPR #129で実CI確認まで完了しました。
上記のローカル・Docker結果と、GitHub Actionsの実CI確認は別の検証です。
Node.js更新時点では、実API・DB・実サイトへの接続、デプロイ・公開、本人による手動確認は行っていません。

#### 24.22.3への更新時の検証結果

macOS arm64の隔離コピーで24.22.2と24.22.3を比較し、両方でpnpm 12.8.1によるfrozen install、型生成・型チェック、lint・書式確認、本番ビルドが成功しました。
既存のPlaywrightは認証・ヘルスチェック、検索・絞り込み・ページ移動、要求数制限の429と復帰を含めて両方で181件成功しました。
テスト後の型チェックとfrozen再インストールも成功し、lockfileが一致することを確認しました。
Volta経由の実行版はルートと `apps/web` で24.22.3でした。

Dockerでは指定のdigestからLinux arm64の`production`ターゲットをビルドし、Node.js 24.22.3のstandaloneを模擬APIで起動しました。
外部ネットワークを遮断したコンテナ内でヘルスチェックの200、未認証の401、認証後の一覧・検索・絞り込み・ページ移動のURLへの200、開発用ページの404を確認しました。
この記録はローカルと隔離Dockerでの結果です。

### Webの型チェックとビルド

新規インストール後は、開発サーバーや古い生成物に依存せず型情報を生成してから確認します。

```bash
pnpm install --frozen-lockfile
pnpm typegen:web
pnpm typecheck:web
pnpm build:web
```

`next typegen`は型情報を生成し、`typecheck:web`はTypeScriptの型チェック、`build:web`は本番ビルドを実行します。
TypeScriptは`^7.0.2`、lockfileの解決版は7.0.2で、`tsc`はインストール先のOS・CPUに対応するネイティブバイナリーを使用します。
optional dependencyに含まれるプラットフォーム用パッケージも必要なため、インストール時にoptional dependencyを一括で省略しません。
Next.js 16.5.2のビルドも既定のCLI経路で同じプロジェクト内のTypeScriptを使用し、`experimental.useTypeScriptCli`の追加設定は不要です。
`pnpm --filter @press-watch/web exec tsc --version`でCLIの版を確認できます。
[Next.jsの型生成手順](https://nextjs.org/docs/app/api-reference/cli/next#next-typegen-options)に従い、`next-env.d.ts`は手動で編集しません。
Next.js 16.5.2では`root-params.d.ts`への参照も生成されます。
型生成・ビルドでは`.next/types/`、開発起動では`.next/dev/types/`を参照するため、`next-env.d.ts`の自動差分と`tsconfig.json`への必要な変更を確認します。
型エラーやビルドエラーを無視する設定は追加しません。

依存更新の比較では、必要なマニフェスト・lockfile・設定・Webソースだけを一時環境へコピーし、秘密ファイル・既存の`node_modules`・`.next`・`tsbuildinfo`を含めません。
更新前後で上記の手順を実行し、同じ画面サイズで文言・レイアウト・タイトル・日本語設定とブラウザ・サーバーのエラーを確認します。
更新後は`pnpm install --frozen-lockfile`を再実行し、lockfileが変わらないことも確認します。
Web単体Dockerでも、表示だけでなく、コンテナ内の`/workspace`から型生成・`pnpm typecheck:web`・`pnpm build:web`を実行し、Linux用コンパイラーの版と起動を確認します。
ループバック限定で起動した開発サーバーは、確認後に終了します。

### Webのlint・formatとCursor連携

lintはWebのJavaScript・JSX・TypeScript・TSXを対象とし、既定のTypeScript・Unicorn・OxcにReact・Next.js・JSXアクセシビリティのプラグインを加えます。
correctnessカテゴリの警告を有効にし、`--deny-warnings`で警告もCLI・CIの失敗として扱います。
formatはWebの対応ソース・CSS・JSONを対象とし、2スペース、ダブルクォート、セミコロン、行幅100を共有します。
import・package.jsonキー・Tailwindクラスの並べ替えは無効です。
Markdown、Next.jsの生成ファイル、依存とビルド・テスト生成物は共有設定で除外します。

Mock・テーマ初期化・共通Label部品と一覧のスクロール・ドロワー操作を維持するため、次の6ルールを該当する8ファイルに限定して例外にします。
例外は`.oxlintrc.json`の`overrides`へ置き、その他のファイルでは同じルールを有効にします。

| ルール | 対象（`apps/web/`からの相対パス） | 理由 |
| --- | --- | --- |
| `react/set-state-in-effect` | `components/theme-selector.tsx`、`components/press-releases/theme-toggle.tsx`、`components/mock/workbench.tsx` | hydration後のテーマ表示と画面幅の初期化で使う状態更新を維持する |
| `jsx-a11y/prefer-tag-over-role` | `components/mock/category-toggles.tsx`、`components/press-releases/theme-toggle.tsx`、`components/mock/workbench.tsx`、`app/mock/page.tsx`、`components/press-releases/scroll-region.tsx` | テーマ・Mockの名前付きgroup・searchと、製品・Mockで共用する一覧のregion、対応するCSSを維持する |
| `jsx-a11y/label-has-associated-control` | `components/ui/label.tsx` | 共通部品の`htmlFor`をprops経由で受け取り、呼び出し側で入力欄と対応させる |
| `jsx-a11y/click-events-have-key-events` | `components/mock/workbench.tsx` | 見本内のリンクから伝播するclickを受けて遷移を止める既存処理を維持する |
| `jsx-a11y/no-noninteractive-tabindex` | `components/press-releases/scroll-region.tsx` | 名前付き一覧領域へフォーカスし、キーボードでスクロールできる構成を維持する |
| `jsx-a11y/no-noninteractive-element-interactions` | `components/mock/workbench.tsx`、`components/press-releases/sidebar-filters.tsx` | 見本内の遷移抑止と、dialogの背景クリック・フォーカス制御を維持する |

ファイル単位の例外なので、そのファイルへ今後追加するコードにも適用されます。
後続の製品実装で対象部品を変更する際は、必要性を見直し、入力ラベル・キーボード操作・フォーカスを画面テストと実操作で確認します。

```bash
pnpm lint:web
pnpm format:check:web
# 書式を変更するときだけ実行します。
pnpm format:web
```

`apps/web`からは`pnpm lint`・`pnpm format:check`・`pnpm format`を使えます。
いずれもルートの共有設定を参照し、チェック用のコマンドはファイルを書き換えません。

Cursorでは公式拡張`oxc.oxc-vscode`を使い、プロジェクトをリポジトリルートで開きます。
既存の`.vscode/settings.json`のキーとMarkdown用設定を残し、次の設定を追加します。
`.vscode/`はGit管理外のため各環境で設定し、全体設定へ追加しません。

```json
{
  "oxc.lint.run": "onType",
  "oxc.configPath": ".oxlintrc.json",
  "oxc.fmt.configPath": ".oxfmtrc.json",
  "[javascript][javascriptreact][typescript][typescriptreact]": {
    "editor.defaultFormatter": "oxc.oxc-vscode",
    "editor.formatOnSave": true,
    "editor.codeActionsOnSave": {
      "source.fixAll.oxc": "never"
    }
  }
}
```

lintは診断表示だけを行い、保存時のlint自動修正は無効にします。
TypeScript・TSXの検証用ファイルに書式違反を入れて実際に保存し、Oxfmtの書式へ変わることを確認します。
別に未使用変数などを入れ、Oxlintの診断が表示され、保存しても自動修正されないことを確認します。
OxcのOutputでプロジェクト内の実行ファイル、Oxlint 1.87.0・Oxfmt 0.72.0と設定を確認し、必要なら`Oxc: Restart oxlint Server`・`Oxc: Restart oxfmt Server`を実行します。
Markdownでは前述の実保存・強制改行と、採用版LSPによる除外を別々に確認します。

リポジトリルートを開いたCursorで公式Oxc拡張1.63.0とプロジェクト内のOxlint 1.87.0・Oxfmt 0.72.0の検出を確認しました。
TypeScript・TSXのそれぞれで、保存時の整形と未使用変数のlint警告表示を確認しました。
保存後も未使用変数と警告が残り、lintによる自動修正が行われないことを確認しました。
末尾2スペースを含むMarkdownは保存前後のバイト列が一致し、プレビューでも強制改行を確認しました。
検証専用ファイルは確認後に削除しています。

### Webの画面テスト

Playwright 1.63.0をWebの開発依存へ置き、Chromium、1280×720、1 worker、リトライ0で実行します。
`dev-mock`はdevelopmentの通常一覧と既存の取得失敗表示への切替を確認します。
`production-smoke`はproductionの実API取得を応答制御サーバーへ接続し、一覧・取得状態・入力境界・復旧・要求数と`/mock`・`/ui-foundation`のHTTP 404を確認します。
`public-access`はBasic認証情報を送らず、匿名での記事表示・検索・カテゴリ絞り込み・日付指定・ページ送りを確認します。
両モードでHTML・RSC・先読み・静的ファイルの取得とキャッシュ制御を検査します。
`request-rate-limit` では限定運用の一覧要求の共有枠、HTTP 429と `Retry-After`、拒否時のAPI非到達、補充後の再取得と記事表示を確認します。
公開時はWebに有効なBasic認証情報を残した場合（`public-rate-limit`）と設定しない場合（`public-rate-limit-no-credentials`）の両方で、認証情報を送らずに同じ検証を行います。
対象ファイルと接続先はprojectごとに指定し、Mockの公開ガードを維持します。
通常カテゴリ操作の画面テストは`tests/e2e/category.spec.ts`を`production-smoke`の明示的な`testMatch`へ登録しています。
Web URLとAPI送信の分離、旧Webキーの除去、カンマ表記・重複指定・修正フォームの確認は`tests/e2e/url.spec.ts`へ置き、同じprojectで実行します。

秘密ファイルを自動読込みさせずに検証するときは、必要なファイルだけを一時環境へコピーします。
許可するものはルートのマニフェスト・lockfile・workspace・Oxc設定・空白設定と、Webのマニフェスト・Next.js／TypeScript／PostCSS／部品設定・製品ソース・テスト・公開アセットです。
今回の確認ではコピーするファイルを個別に選び、`.env`・`.env.*`、認証設定、既存の`node_modules`・`.next`・`next-env.d.ts`・`tsbuildinfo`を含めていません。
起動用の環境変数にも外部API用の値を渡さず、一時環境で依存を再現します。

検証環境のルートから次の順序で実行します。

```bash
pnpm install --frozen-lockfile
pnpm typegen:web
pnpm typecheck:web
pnpm lint:web
pnpm format:check:web
pnpm build:web
PLAYWRIGHT_BROWSERS_PATH="$PWD/tmp/playwright/browsers" PLAYWRIGHT_SKIP_BROWSER_GC=1 pnpm --filter @press-watch/web exec playwright install chromium
pnpm test:web
```

`test:web`は現在のソースで本番ビルド済みであることを前提とします。
Web側の`pnpm test`も同じ専用ブラウザー保存先を使い、取得時は共有キャッシュの旧版を削除する処理を無効にします。
公開に関係するテストだけを実行する場合は、本番ビルド後に `pnpm test:web --project=public-access --project=public-rate-limit --project=public-rate-limit-no-credentials` を実行します。

Playwright設定で起動元の `PRESSWATCH_WEB_ACCESS_MODE`、`PRESSWATCH_BASIC_AUTH_USER`、`PRESSWATCH_BASIC_AUTH_PASSWORD` を除外し、各サーバーに必要な検証値だけを渡します。
全サーバーは `127.0.0.1` で起動します。

| ポート | 用途 | 起動判定 |
| --- | --- | --- |
| 3105・3107 | 開発Web・応答制御サーバー | 順に `/third-party-notices.txt`・`/__ready` |
| 3106・3111 | 公開設定未指定の通常操作・`basic` の要求数制限 | `/health` |
| 3112・3117 | `public` で認証設定なし・不正な設定を保持した閲覧 | ポート待受 |
| 3114・3118 | `public` の要求数制限（順に有効な認証設定あり・設定なし） | ポート待受 |
| 3110・3116 | 未指定で空のパスワード・`basic` で認証設定なし | ポート待受 |
| 3113・3115 | 有効なダミー認証情報と、末尾に空白のある公開設定・空文字の公開設定 | ポート待受 |

公開時や設定不備の `/health` はテスト内で検査し、503でもテストを開始できるようにします。
ポート占有時は既存サーバーを再利用せず失敗させ、終了後は上記のポートに待受プロセスが残っていないことを確認します。

CIでは`test.only`・`test.describe.only`を`forbidOnly`で拒否します。
traceは`retain-on-failure`、スクリーンショットは`only-on-failure`とし、出力先はルートの`tmp/playwright/test-results`です。
MockはAPIを呼びません。
製品テストでは`tests/support/api-server.mjs`がNext.jsサーバーからの通信を記録し、片側失敗・0件・不正応答・ヘッダー／本文停止・遅延応答・応答前の接続切断を制御します。
通常操作と要求数制限の本番テストサーバーは`tests/support/server-clock.cjs`を読み込みます。
日跨ぎの履歴復元テスト中はNext.jsとブラウザーの日時を合わせて変更します。
Next.jsの時刻は`tmp/playwright/server-clock.json`が存在する間だけ変更し、通信期限に使う時間は進め続け、テスト終了時にファイルを削除します。
制限の補充に使う時計は日時と別に扱い、通常操作では各テスト前に満杯分だけ進めて、その後は実時間で進めます。
要求数制限の検証では満杯分だけ進めて時刻を固定し、枠を使い切った後、999ミリ秒で拒否、1秒で復帰することを確認します。
`pnpm test:web`は実サービスの資格情報やDBを使用せず、実API・DBとの結合確認とは別の検証です。
ブラウザーのリクエスト差し替えだけでServer側の通信を制御できたとは扱いません。

### 製品一覧の接続先と実API画面テスト

一覧はNext.jsサーバー専用の`PRESSWATCH_API_BASE_URL`を起動時に設定します。
未設定・不正な値は取得失敗になり、Mockへ置き換えません。
`NEXT_PUBLIC_`の設定は作らず、DB資格情報もWebへ渡しません。
API接続先のクエリ・fragment・userinfoとリダイレクトは許可しません。
ビルドはAPIへ接続せず、正常な条件の1回の取得で一覧と選択肢を最大2要求、`cache: "no-store"`、本文読み取りまで各10秒で取得します。

通常の検証は上記の秘密ファイルを含まない一時Webコピーで実行します。
起動環境も`env -i`等で必要なPATH・既存HOME・TMPDIR・localeとプロセス固有の設定だけに限定します。
npmのユーザー／global設定とpnpmのユーザー認証設定を`/dev/null`へ、pnpmのグローバル設定・cache・stateを一時ディレクトリへ指定します。
具体的な設定は[Phase 7の隔離検証手順](#phase-7のnodejsセキュリティ更新)を参照し、既存のホーム配下の認証設定を自動読込みさせません。
この環境でVoltaのpnpm shimが起動できない場合は、承認版のpnpm 12.8.1本体とNode.js 24.24.0をそのプロセスのPATHへ指定します。
プロジェクト・グローバルのツール設定は変更しません。

実APIの画面確認は[専用PostgreSQL 17の手順](#phase-6の接続検証用postgresql-17)で保存済みDBを再利用します。
専用DB・APIの起動と読取り専用利用の承認、専用設定ファイルだけを非表示で読む別承認を受け、metadataを照合してから起動します。
既存コンソールの`compose('up', '--detach', '--wait', '--wait-timeout', '60', 'db')`を用い、identity・revision・schema・CSV定義・fixture原本と全所属を読取り専用で照合した後、`start_api()`を実行します。
保存済みデータの再利用だけを承認した場合、初回準備・migration・seed・保存・再分類を再実行しません。
不整合があれば停止し、復旧の書込みは別途確認します。

秘密ファイルを含まない検証環境で本番ビルド後、専用APIが`127.0.0.1:8001`で起動している間だけ次を手動実行します。
ブラウザー保存先は上記の導入手順と揃えます。

```bash
PLAYWRIGHT_BROWSERS_PATH="$PWD/tmp/playwright/browsers" pnpm --filter @press-watch/web exec playwright test --config playwright.real.config.ts
```

このconfigはWebだけを`127.0.0.1:3108`で起動・終了し、API接続先を8001番に固定します。
Webには通常画面テストと同じダミー資格情報を設定します。
成果物のtraceには実サービスの認証情報を含めません。
一覧の画面上で1→2→1ページを移動し、50／12／50件の各表示をAPIの順序・タイトル・リンク・日付・全所属と照合します。
通常の検索ボタンから日本語検索・公開日指定・リセットを行い、カテゴリ付き検索とページ送りの結果も実APIと照合します。
カテゴリボタンから個別選択・解除・全選択・全解除を操作し、ORの件数・検索と日付とのAND・全所属・未分類・未定義slugとページ位置を照合します。
通常の`pnpm test:web`やCIから実APIテストを自動実行しません。
Web URLの期待値は`categories`・`from`・`to`、比較用API照会は従来の`fixed_category`・`published_from`・`published_to`をそれぞれ指定します。
通常画面テストでもAPI要求の期待値と日付422の`loc`を含むAPI応答fixtureを従来形式に保ち、Web URLと一括置換しません。
検証前後に業務4テーブルの全列・所属が不変であることを非表示で比較し、利用後は`stop()`・`db.dispose()`と3108・8001・55433番の待受け解放を確認します。
資格情報・永続ボリュームを保持し、fixtureのリンク先へHTTP要求を行いません。

### 専用実APIで本人の画面操作を確認する

自動画面テストと本人による操作性の確認は別々に記録します。
専用DB・API・手動確認用Webの起動と読取り利用、専用秘密ファイルの非表示読取りは、今回の作業範囲に対する承認を受けます。
上記の秘密ファイルを含まない一時Webコピーで本番ビルドし、専用DBの照合後に業務4テーブルの全列・全所属を非表示で保持します。
専用APIを8001番で起動したPythonコンソールは、本人の確認が終わるまで維持します。

実APIテスト終了後、3108番のテスト用Webが終了し、待受けがないことを確認します。
一時Webコピーのルートで、別のターミナルから次を実行します。
Node.jsの実行パスは[一時環境の実行方法](#製品一覧の接続先と実api画面テスト)に従い、導入済みのNext.jsを直接起動します。

```bash
env -i PATH="$PATH" HOME="$HOME" TMPDIR="${TMPDIR:-/tmp}" LANG="${LANG:-en_US.UTF-8}" \
  NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 \
  PRESSWATCH_API_BASE_URL=http://127.0.0.1:8001 \
  PRESSWATCH_BASIC_AUTH_USER=presswatch-test PRESSWATCH_BASIC_AUTH_PASSWORD=local-test-only \
  node apps/web/node_modules/next/dist/bin/next start apps/web --hostname 127.0.0.1 --port 3108
```

実行環境のプロセス管理機能を使う場合も、同じ環境と引数で起動し、今回のWeb・APIのPID・プロセスグループ、専用Compose projectを記録します。
3108番を自動テストと同時に使わず、既存プロセスを停止したり別ポートへ自動で切り替えたりしません。
Webの起動と専用API由来の合成一覧を確認してから、`http://127.0.0.1:3108`を案内します。
ブラウザーの認証ダイアログには、上の起動例のダミー資格情報を入力します。
一覧内の検索・公開日・カテゴリ・ページ送り・下書き・履歴・各解除、文字サイズ・テーマ・狭い画面・キーボードを確認し、記事の外部リンクは開きません。

案内後は「手動確認待ち」とし、本人の終了・中断・省略の指示までサービスを維持します。
終了・中断後は、利用前後の全列・全所属を比較し、今回のWebを終了してから`stop()`・`db.dispose()`でAPI・専用DBを終了します。
Webをターミナルで起動した場合はその前面の処理を終了し、プロセス管理機能を使った場合は記録した所有プロセスグループだけを回収します。
前後比較が失敗した場合も、終了処理で今回のWeb・API・専用DBの停止を試み、不一致は未解決として報告します。
3108・8001・55433番の解放を確認し、資格情報と永続ボリュームは保持します。
例外・中断時の回収は[専用環境の停止手順](#停止再起動と確認実績)に従い、終了を確認できない場合は完了扱いにしません。

### UI基盤の確認

開発サーバーをループバックに限定して起動し、`http://127.0.0.1:3000/ui-foundation`を開く。
このページはdevelopment限定で、productionの通常ソースでは404になる。
基本部品・テーマの採用版、出典と更新手順は[UI基盤](frontend-ui.md)を参照する。

- 日本語の文言・入力とラベルの関連付け、Button・Input・Checkbox・Native Selectの無効状態を確認する。
- Tabの移動とフォーカス表示、CheckboxのSpace操作、Native Selectの選択を確認する。
- ライト・ダーク・システム追従を切り替え、再読込後も選択が保持されることを確認する。
  システム追従時は現在のOS設定と表示を照合する。
- Paginationは表示だけの見本で、クリックしてもURLや現在ページが変わらないことを確認する。
- ブラウザ・サーバーのエラーとhydration警告、`/third-party-notices.txt`の表示を確認する。

通常ソースのproduction確認は、型生成・型チェック・ビルドの後に次を実行する。

```bash
PRESSWATCH_BASIC_AUTH_USER=presswatch-test PRESSWATCH_BASIC_AUTH_PASSWORD=local-test-only \
  pnpm --filter @press-watch/web start --hostname 127.0.0.1
```

productionで7部品を確認する時は、秘密ファイル・既存依存・生成物を含まない一時コピーを作る。
そのコピーだけで確認ページのdevelopment判定と`notFound()`呼び出しを外し、frozen install・型生成・型チェック・build/startを行う。
納品ソースにはこの変更を取り込まず、通常ソースのproductionで404になることも別に確認する。
DockerではWeb Dockerfileの`development`ターゲット（`build --target development`）とCorepack経路を使い、新規コンテナ内で検証した後、同じコンテナ内の本番ビルドを上と同じダミー資格情報で`start --hostname 0.0.0.0`により起動する。
ホスト側は`127.0.0.1`へ限定して公開し、確認後に今回作成したリソースだけを片付ける。
Dockerの開発画面は`http://localhost:<公開ポート>/ui-foundation`で開く。
コンテナ内を`0.0.0.0`で起動した場合、閲覧先の`127.0.0.1`はNext.jsの開発リソースのorigin制限に拒否されるため、ループバック公開を維持して`localhost`を使う。

### CursorでのTypeScript 7の型支援

Cursor 3.23.12（VS Code基盤1.128.0）で、Microsoft公式の[TypeScript 7拡張](https://marketplace.visualstudio.com/items?itemName=TypeScriptTeam.native-preview)1.0.1を確認しました。
拡張機能IDは`TypeScriptTeam.native-preview`で、必要なVS Code基盤は1.126.0以上です。
通常の型支援には拡張機能と言語サーバーが必要であり、CLIの更新だけでは切り替わりません。

PressWatchをルートとして開き、拡張の導入前に既存の`.vscode/settings.json`へ次を追加します。
既存のcSpell・Markdown設定は維持し、ユーザー全体の設定へ追加しません。
`.vscode/`はGit管理外のため、他の開発環境ではこの手順を実施します。

```json
{
  "js/ts.experimental.useTsgo": true,
  "js/ts.tsdk.path": "./apps/web/node_modules/typescript"
}
```

拡張を初めて導入する際は、ほかのCursorウィンドウをすべて閉じ、設定済みのPressWatchで導入・初回起動を完了してから開き直します。
設定のない別のワークスペースで先に初回起動すると、ユーザー全体の`js/ts.experimental.useTsgo`が自動で有効になる場合があります。
信頼済みのPressWatchワークスペースでTS・TSXを開き、プロジェクト版を使用する通知が出たら`Allow`を選択します。
通知が出ない場合や選択し直す場合は、コマンド`TypeScript: Select TypeScript Version...`で`Use Workspace Version`からPressWatchのプロジェクト版を選択します。
言語の状態から7.0.2と`apps/web/tsconfig.json`を確認し、Outputの`TypeScript 7`で`Resolved to`がプロジェクト内の`node_modules/.pnpm/@typescript+typescript-<platform>@7.0.2/`配下を指すことも確認します。
拡張同梱版も7.0.2のため、表示された版だけではプロジェクト版を使用している証拠になりません。

2026年10月2日に、macOS arm64のプロジェクト版を使い、TypeScript・TSXで文字列メソッドの補完、型の不一致の診断（TS2322）、定義への移動を確認しました。
一時的な検証ファイルは削除し、診断が解消したことと、ユーザー全体のTypeScript設定を変更していないことも確認しました。
拡張1.0.1とコンパイラー7.0.2の組み合わせでは、Outputに`custom/setContentMapperContributions`の`InvalidRequest`警告が出ましたが、上記の型支援は動作しました。
この警告だけを理由にコンパイラーや拡張の版を変更せず、将来の拡張更新時に連携機能を再確認します。

TypeScript 7では従来の言語サービスプラグインが動作せず、`tsconfig.json`のNext.jsプラグインによる固有の診断・補完は利用できません。
Next.jsビルドのCLI経路でも、Next.js独自の診断表示は利用できません。
通常のTypeScript・Reactの型チェックは維持し、型エラーを無視する設定は追加しません。

## Phase 6の接続検証用PostgreSQL 17

Webの実API確認では、開発DBと分離した`infra/compose.validation.yml`のDBを再利用します。
このDBは合成データ専用であり、一時的なDB統合テストのrunnerを向けません。
以下のDB準備手順はAPIの製品コード、migration、同梱CSVを変更しません。

| 対象 | 設定 |
| --- | --- |
| Docker context・endpoint | 確認済みのローカルcontext・Unix socket |
| Compose project | `press-watch-api-validation` |
| PostgreSQL | `postgres:17`、ホストの`127.0.0.1:55433` |
| DB名・ユーザー | `presswatch_api_validation` |
| 永続ボリューム | `press-watch-api-validation_postgres17_data` |
| ホストAPI | `127.0.0.1:8001` |
| 資格情報 | Git管理外の外部の検証専用ファイル、所有者本人・権限600 |

リポジトリルートで[ローカルDocker接続先](local-development.md#ローカルdocker接続先)を照合します。
同じシェルから検証用の環境変数を渡します。
`PW_VALIDATION_ENV_FILE` はリポジトリと開発コンテナのマウント範囲の外にある、所有者だけがアクセスできるディレクトリ内の設定ファイルを指定します。
再利用時は専用ボリュームに対応する既存ファイルを指定します。

```bash
export PW_VALIDATION_REPO="$(pwd -P)"
export PW_DOCKER_CONTEXT PW_DOCKER_ENDPOINT
export PW_VALIDATION_ENV_FILE="/absolute/private/presswatch-api-validation.env"
```

既存の`.env`、Supabase、開発DBの資格情報は使用しません。

### 初回の専用資格情報

専用project・ボリューム・ポートが未使用であることを、ローカルDockerのmetadataと`lsof`で確認します。
既存開発DBの`press-watch_postgres17_data`と旧`press-watch_postgres_data`は保持します。
資格情報を新規作成する場合だけ、次のコードを実行します。
既存ファイルは上書きせず、既存ボリュームがあるのにファイルがない場合も停止します。

```bash
python3 - <<'PY'
from pathlib import Path
import os
import secrets
import subprocess

repo = Path(os.environ['PW_VALIDATION_REPO']).resolve(strict=True)
configured_env_file = Path(os.environ['PW_VALIDATION_ENV_FILE'])
env_file = configured_env_file.parent.resolve(strict=True) / configured_env_file.name
if not configured_env_file.is_absolute() or env_file.is_relative_to(repo):
    raise SystemExit('設定ファイルはリポジトリ外の絶対パスを指定してください')
docker_context = os.environ['PW_DOCKER_CONTEXT']
expected_endpoint = os.environ['PW_DOCKER_ENDPOINT']
env = {k: os.environ[k] for k in ('PATH', 'HOME', 'TMPDIR') if k in os.environ}
docker = ['docker', '--context', docker_context]
endpoint = subprocess.run([*docker, 'context', 'inspect', docker_context, '--format', '{{.Endpoints.docker.Host}}'], env=env, check=True, capture_output=True, text=True).stdout.strip()
if not expected_endpoint.startswith('unix:///') or endpoint != expected_endpoint:
    raise SystemExit('Docker endpointが対象と一致しません')
volume = subprocess.run([*docker, 'volume', 'ls', '--filter', 'name=^press-watch-api-validation_postgres17_data$', '--format', '{{.Name}}'], env=env, check=True, capture_output=True, text=True).stdout.strip()
if volume:
    raise SystemExit('既存ボリュームの資格情報を再生成しません')
fd = os.open(env_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
with os.fdopen(fd, 'w', encoding='ascii') as output:
    output.write('PRESSWATCH_VALIDATION_POSTGRES_PASSWORD=' + secrets.token_urlsafe(32) + '\n')
print('専用資格情報を権限600で作成しました。値は表示しません。')
PY
```

設定ファイルはリポジトリ外に保管します。
パスワードや接続URLをシェルへ貼り付けたり、`source`・`eval`で秘密ファイルを実行したりしません。

### 専用環境で既存コマンドを実行する

APIとscraperの依存をlockfileから導入します。
リポジトリルートで以下を実行し、両方成功したことを確認します。

```bash
(cd apps/api && uv sync --locked)
(cd packages/scraper && uv sync --locked)
```
下のPythonコードブロック全体を、ローカルの作業用ディレクトリへ `validation-console.py` として保存します。
`PW_VALIDATION_SETUP` にそのファイルの絶対パスを指定します。
次のコマンドで、親の `DATABASE_URL`・`PG*`・Docker／Compose／uv設定・`PYTHONPATH` を引き継がないPythonコンソールを開きます。

```bash
PW_VALIDATION_SETUP="/absolute/path/to/validation-console.py"
(
cd "${PW_VALIDATION_REPO:?}/apps/api" || exit 1
env -i PATH="$PATH" HOME="$HOME" TMPDIR="${TMPDIR:-/tmp}" LANG="${LANG:-en_US.UTF-8}" \
  PW_VALIDATION_REPO="$PW_VALIDATION_REPO" PW_VALIDATION_ENV_FILE="$PW_VALIDATION_ENV_FILE" \
  PW_DOCKER_CONTEXT="$PW_DOCKER_CONTEXT" PW_DOCKER_ENDPOINT="$PW_DOCKER_ENDPOINT" \
  PYTHONPATH="$PWD/src" .venv/bin/python -i "${PW_VALIDATION_SETUP:?}"
)
```

準備完了のメッセージを確認してから、コンソールで後続のコマンドを実行します。
エラーが表示された場合は、コンソールを終了して準備を確認します。
接続URLはメモリ内で構成し、子プロセスの環境へ渡します。
実行結果は固定の診断・revision・件数だけを表示し、例外全文・SQL parameters・展開済みCompose設定は表示しません。
コンソールの通常終了とSIGTERM・SIGHUPによる終了では、今回起動したAPIと専用DBの停止を試みます。

```python
import atexit
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import signal
import socket
import stat
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, build_opener
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL

repo = Path(os.environ['PW_VALIDATION_REPO']).resolve(strict=True)
configured_env_file = Path(os.environ['PW_VALIDATION_ENV_FILE'])
env_file = configured_env_file.parent.resolve(strict=True) / configured_env_file.name
if not configured_env_file.is_absolute() or env_file.is_relative_to(repo):
    raise SystemExit('設定ファイルはリポジトリ外の絶対パスを指定してください')
docker_context = os.environ['PW_DOCKER_CONTEXT']
expected_endpoint = os.environ['PW_DOCKER_ENDPOINT']
api_dir = repo / 'apps/api'
base_env = {k: os.environ[k] for k in ('PATH', 'HOME', 'TMPDIR', 'LANG', 'LC_ALL', 'SSL_CERT_FILE', 'SSL_CERT_DIR', 'XDG_CACHE_HOME') if k in os.environ}
base_env['COMPOSE_DISABLE_ENV_FILE'] = '1'
docker = ['docker', '--context', docker_context]
compose_args = [*docker, 'compose', '--project-name', 'press-watch-api-validation', '--file', str(repo / 'infra/compose.validation.yml'), '--env-file', str(env_file)]
api_process = None
db_started = False
cleanup_depth = 0
pending_exit = None

@contextmanager
def defer_exit(*, raise_exit=True):
    """停止処理中の終了要求を保持し、最外の処理完了後に終了

    Args:
        raise_exit: Python終了処理内ではFalseとし、重ねて終了例外を発生させない
    """
    global cleanup_depth
    cleanup_depth += 1
    try:
        yield
    finally:
        cleanup_depth -= 1
        if cleanup_depth == 0 and pending_exit is not None and raise_exit:
            raise SystemExit(pending_exit)

def raw_run(args, cwd=repo, env=base_env):
    """固定環境で実行し、出力を表示せずメモリへ保持する。"""
    process = subprocess.Popen(args, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        output, _ = process.communicate(timeout=120)
    except BaseException as error:
        terminate_owned(process)
        if isinstance(error, SystemExit):
            raise
        raise RuntimeError('コマンド中断。詳細は非表示。DB変更状態を照合してください。') from None
    if process.returncode:
        raise RuntimeError('コマンド失敗。詳細は非表示。DB変更状態を照合してください。')
    return output

def terminate_owned(process):
    """今回作成したプロセスグループを終了し、親プロセスを回収する。"""
    with defer_exit():
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait(timeout=5)

def check_context():
    """操作前にローカルDocker endpointを照合する。"""
    value = raw_run([*docker, 'context', 'inspect', docker_context, '--format', '{{.Endpoints.docker.Host}}']).strip()
    if not expected_endpoint.startswith('unix:///') or value != expected_endpoint:
        raise RuntimeError('Docker endpointが対象と一致しません')

def compose(*args):
    """専用projectだけを操作し、起動を記録する。"""
    global db_started
    check_context()
    if args[0] == 'up':
        db_started = True
    raw_run([*compose_args, *args])
    print('Compose:', args[0], '成功')

def stop():
    """今回のAPIグループを終了し、専用DBを停止する。ボリュームは保持する。"""
    global api_process, db_started
    with defer_exit():
        try:
            if api_process is not None:
                terminate_owned(api_process)
            api_process = None
        finally:
            if db_started:
                check_context()
                raw_run([*compose_args, 'stop', '--timeout', '10', 'db'])
                db_started = False

def cleanup(*, exiting=False):
    """停止と接続終了を試み、失敗の詳細を表示せず未確認状態を通知

    Args:
        exiting: atexitからの呼出しではTrueとし、終了例外を重ねず処理を完了する
    """
    with defer_exit(raise_exit=not exiting):
        try:
            stop()
        except BaseException:
            print('APIまたは専用DBの停止を確認できません。対象の状態を確認してください。')
        try:
            if 'db' in globals():
                db.dispose()
        except BaseException:
            print('DB接続の終了を確認できません。')

def safe_exception(error_type, error, traceback):
    """例外詳細を表示せず、停止を試みて未確認状態を明示する。"""
    print('処理を中断しました。詳細は非表示です。DB変更状態を照合してください。')
    cleanup()

def handle_signal(signum, frame):
    """停止中の終了要求を保持し、停止中以外は通常の中断へ接続"""
    global pending_exit
    if signum == signal.SIGINT and cleanup_depth == 0 and pending_exit is None:
        raise KeyboardInterrupt
    if pending_exit is None:
        pending_exit = 128 + signum
    if cleanup_depth == 0:
        raise SystemExit(pending_exit)

sys.excepthook = safe_exception
atexit.register(cleanup, exiting=True)
for value in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
    signal.signal(value, handle_signal)
fd = os.open(env_file, os.O_RDONLY | os.O_NOFOLLOW)
with os.fdopen(fd, 'r', encoding='ascii') as source:
    info = os.fstat(source.fileno())
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
        raise RuntimeError('専用資格情報の所有者・形式・権限が不正です')
    match = re.fullmatch(r'PRESSWATCH_VALIDATION_POSTGRES_PASSWORD=([A-Za-z0-9_-]{43})\n', source.read(200))
    if match is None:
        raise RuntimeError('専用資格情報の形式が不正です')
    password = match.group(1)

db_url = URL.create('postgresql+psycopg', username='presswatch_api_validation', password=password, host='127.0.0.1', port=55433, database='presswatch_api_validation', query={'hostaddr': '127.0.0.1', 'options': '-c search_path=public', 'connect_timeout': '5'})
api_env = {**base_env, 'DATABASE_URL': db_url.render_as_string(hide_password=False), 'PYTHONPATH': str(api_dir / 'src')}
db = create_engine(db_url, pool_pre_ping=True, hide_parameters=True)

def cli(*args):
    """既存APIコマンドを実行し、既知の件数項目だけを表示する。"""
    output = raw_run(['uv', 'run', '--locked', '--no-env-file', *args], cwd=api_dir, env=api_env)
    if args[0] == 'alembic':
        print('Alembic:', 'a51eab6808f3 (head)' if 'a51eab6808f3 (head)' in output else '実行成功')
    else:
        payload = json.loads(output)
        print({k: payload[k] for k in ('categories_added', 'keywords_added', 'fetched_count', 'saved_count', 'skipped_count') if k in payload})

def get(path, params=()):
    """ローカルAPIの応答をメモリへ取得する。呼出し結果は変数へ保存する。"""
    url = 'http://127.0.0.1:8001' + path
    if params:
        url += '?' + urlencode(params, doseq=True)
    try:
        with build_opener(ProxyHandler({})).open(url, timeout=5) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        return error.code, json.load(error)

def start_api():
    """専用設定でAPIを起動し、所有するプロセスと取得期限を管理する。"""
    global api_process
    if api_process is not None:
        raise RuntimeError('今回のAPIは既に起動しています')
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(('127.0.0.1', 8001))
        probe.listen(1)
    api_process = subprocess.Popen(['uv', 'run', '--locked', '--no-env-file', 'python', '-m', 'uvicorn', 'press_watch_api.main:app', '--host', '127.0.0.1', '--port', '8001'], cwd=api_dir, env=api_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if api_process.poll() is not None:
            raise RuntimeError('API起動失敗。詳細は非表示です。')
        try:
            status, response = get('/health')
            if status == 200:
                return
        except (OSError, URLError):
            pass
        time.sleep(0.2)
    raise RuntimeError('API起動確認が期限を超過しました')

print('検証コンソールの準備ができました')
```

資格情報、`db_url`、`api_env`、`raw_run`の戻り値をコンソールへ直接表示しません。
例外や中断が発生したら追加投入を止め、`stop()`と`db.dispose()`を実行してコンソールを終了します。
停止に失敗した場合は対象の状態を確認し、完了として扱いません。

### 初回準備・実API確認・再利用

起動前に、専用projectのコンテナ・マウント・ポートとボリュームをDocker metadataで照合します。
`8001`や`55433`が別の処理に使われている場合は、その処理を終了させず停止します。
Composeのproject・file・env-fileは上の固定指定を全操作へ使用します。

```python
compose('config', '--quiet')
compose('up', '--detach', '--wait', '--wait-timeout', '60', 'db')
```

書込み前に、DB名・ユーザー・PostgreSQL 17・public schemaを確認します。
照会時の例外詳細を表示しないよう、次の形で確認します。

```python
try:
    with db.connect() as connection:
        identity = connection.execute(text("SELECT current_database(), current_user, current_schema(), current_setting('server_version_num')::integer")).one()
    assert identity[:3] == ('presswatch_api_validation', 'presswatch_api_validation', 'public')
    assert 170000 <= identity[3] < 180000
    tables = set(inspect(db).get_table_names(schema='public'))
    assert tables in (set(), {'alembic_version', 'press_releases', 'fixed_categories', 'fixed_category_keywords', 'press_release_fixed_categories'})
    print('専用DBのidentityと許可テーブルを確認しました')
except Exception:
    stop()
    raise RuntimeError('DB状態の照合失敗。詳細は非表示です。') from None
```

既存テーブルがある場合はrevision・制約・索引・保存内容も照合し、想定外の状態ならmigration・投入を行いません。
初回の空DBは次の順に進めます。

```python
cli('alembic', 'upgrade', 'head')
cli('alembic', 'current')
start_api()
status, categories = get('/fixed-categories')
assert status == 200 and categories == {'items': []}
status, releases = get('/press-releases')
assert status == 200 and releases == {'items': [], 'pagination': {'page': 1, 'page_size': 50, 'total_items': 0, 'total_pages': 0}}
cli('python', '-m', 'press_watch_api.commands.seed_fixed_categories')
cli('python', '-m', 'press_watch_api.commands.fetch_and_save_env_press', '--from-file', str(repo / 'infra/fixtures/api-validation-press.html'))
```

migration後はhead`a51eab6808f3`、業務4テーブル・`alembic_version`、各列・主キー・一意制約・外部キー削除規則・索引を確認します。
初回seedは10カテゴリ・57キーワード、初回記事投入は保存62件・skip 0件です。
同じAPIで投入後の応答を確認し、`/health`の200だけではDB準備完了としません。

各処理は順次実行し、別の保存・seed・再分類を同時に実行しません。
再利用時は、上の書込み前の接続先確認に加え、revision・制約・索引、保存済み定義と同梱CSV、原本のURL・タイトル・公開日・取得元カテゴリ、所属とfixtureの一致を確認します。
画面で試すだけなら、照合後は `start_api()` でAPIを起動します。
既存保存処理は同一URLをskipし、欠損・誤分類を修復しません。
不整合があれば停止し、全件再分類や初期化で合わせません。
seedと保存の再実行を検証する場合は、整合の確認後に同じコマンドを実行し、追加0カテゴリ・0キーワード、保存0件・skip62件と原本・所属の不変を確認します。
seed済みで記事未投入の中断状態なら、定義一致と記事0件を確認したうえで、seed追加0件、記事保存62件・skip0件として再開できます。
終了コード1でもcommit後の出力・close失敗なら保存済みの場合があります。
commit未確認も未変更とは断定せず、DB状態を照合してから再実行します。

### 合成データと期待値

fixtureは実在の記事を移送せず、すべて`[接続検証]`で始まる62タイトルと`https://example.test/press/api-validation-v1/`配下の絶対URLを含みます。
環境省や詳細URLへのHTTP要求、月別巡回は行いません。
日付別の内容は次のとおりです。

| 公開日 | 内容 | 件数 |
| --- | --- | ---: |
| 2026-01-01 | 案内（取得元カテゴリは大気、固定カテゴリは所属なし） | 1 |
| 2026-01-02 | 土壌、水道水 | 2 |
| 2026-01-03 | 大気ページ001〜051、公共用水域、排水基準、大気と土壌 | 54 |
| 2026-01-04 | 臭気、騒音、振動 | 3 |
| 2026-01-05 | 環境測定、温泉成分 | 2 |

取得元カテゴリを持つのは「案内」だけで、その他はDB・APIとも`null`です。
所属なし1記事・複数所属1記事を含み、所属は合計62組です。
選択肢APIは同梱CSVと一致する10件を表示順で返し、記事APIは保存済み全所属を表示順で返します。
絞り込み条件に一致しない所属も省略しません。

| `/press-releases`の条件 | 総件数 |
| --- | ---: |
| 未指定 | 62 |
| 1月2日〜4日 | 59 |
| 1月2日以降／1月4日以前 | 61／60 |
| 1月3日だけ | 54 |
| `fixed_category=air&fixed_category=soil` | 53 |
| `q=土壌&fixed_category=air` | 1（全所属はair・soil） |
| `q=土壌`、airまたはsoil、1月2日〜4日 | 2 |
| `q=ページ&fixed_category=air` | 51 |

応答を変数へ保存してから、件数・ページなど必要な項目だけを表示します。
例として次のように確認できます。

```python
status, result = get('/press-releases', [('q', '土壌'), ('fixed_category', 'air')])
assert status == 200 and result['pagination']['total_items'] == 1
assert [item['slug'] for item in result['items'][0]['fixed_categories']] == ['air', 'soil']
print(result['pagination'])
```

ページ用51記事は既定50件で50／1／0件、`page_size=10`では10件ずつ5ページ・1件・範囲外0件となります。
ページ間のURL重複・欠落がなく、`published_at DESC, id DESC`と一致することをDBの実IDで照合します。
固定の連番IDは前提にしません。
検索0件、未定義カテゴリ、日付範囲外は200・空結果で、要求ページを保持します。
不正日付・逆順は422です。

### 停止・再起動と確認実績

通常終了・例外・コマンド実行中のCtrl+C・SIGTERM・SIGHUPによる中断では、今回のコマンドとAPIを終了してから専用DBの停止を試みます。
プロセス回収・DB停止・接続終了の途中に届いたCtrl+C・SIGTERM・SIGHUPは終了要求として保持し、停止処理を終えてから終了します。
繰り返しの終了要求も停止処理へ割り込ませず、Pythonが既に終了中の場合はatexitの処理を完了して終了します。
Ctrl+C後にコンソールが継続している場合も、終了時は`stop()`・`db.dispose()`を実行してからコンソールを閉じます。
SIGKILL・OSやDockerの強制停止など、Pythonが終了処理を実行できない場合は自動停止を保証できません。
この場合は、次回の操作前に専用project・コンテナ・今回起動したプロセス・ポートを照合し、残留した専用処理を停止してから保存状態を確認します。
停止を確認できない状態を完了として扱わず、ボリューム削除や初期化で解消しません。

```python
stop()
db.dispose()
```

再起動確認は同じコンソールの`compose('up', '--detach', '--wait', '--wait-timeout', '60', 'db')`と`start_api()`で行います。
revision・定義・業務4テーブルの全列・API応答が停止前と一致することを確認してから、再度`stop()`・`db.dispose()`を実行します。
後続Web作業でAPIを利用する場合もこの専用設定で起動し、利用後は停止します。

停止後は`lsof -nP -iTCP:55433 -iTCP:8001 -sTCP:LISTEN`で待受けがなく、専用コンテナが`exited`であることをmetadataで確認します。
専用資格情報・永続ボリュームは保持します。
`stop`はデータ削除ではありません。
`down -v`・`docker volume rm`・DROP・TRUNCATE・復元・置換は別承認の破壊操作であり、この手順には含めません。

この構成で、head`a51eab6808f3`・4テーブルのschema、初回空API、10カテゴリ・57キーワード・62記事・62所属、検索・全所属・ページ・422を実際のホストAPIと専用PostgreSQL 17で確認しました。
seed再実行の追加0件・記事再投入の保存0件／skip62件、DBとAPIの停止・再起動後の業務4テーブル全列と応答の保持も確認しています。
SIGTERM・SIGHUPによる手順用Pythonの終了でも、専用API・DBの停止と55433・8001番の解放を実環境で確認しました。
専用DB・APIは停止し、55433・8001番を解放済みです。
既存開発DBコンテナと既存・旧ボリュームは変更していません。
開発DB・Supabaseへの固定カテゴリ適用、実データ再分類、Webからの接続はこの確認に含めません。
既存の一時統合テストの実績と、今回の永続DBの確認実績は別の保証範囲です。

## Phase 7の本番用Docker

本番用イメージの構成と隔離した合成DB検証の手順は[本番用Docker](production-docker.md)を参照してください。

## 定期取得管理コマンドを検証する

定期取得管理コマンド（`press_watch_api.commands.run_fetch_job`）は、記事取得・保存コマンド（`press_watch_api.commands.fetch_and_save_env_press`）を子プロセスで起動する。
月別巡回を指定して0ページだった場合は保存前に失敗し、正常な新着0件とファイル入力は許容する。

各コード例はリポジトリルートから開始する。
準備成功のテストは `packages/scraper/.venv/bin/python` の存在を確認するため、先にscraperの依存を同期する。
以下は通常の開発環境向けで、依存の同期やテストに失敗した時点で停止する。
オフラインで実行する場合は、診断テストが起動する子のuvにも、依存とPythonのダウンロードを禁止する設定が必要になる。

```bash
(
set -e
(cd packages/scraper && uv sync --locked)
cd apps/api
PYTHONPATH=src uv run --locked --no-env-file python -m unittest discover -s tests -p 'test_run_fetch_job.py'
PYTHONPATH=src uv run --locked --no-env-file python -m unittest discover -s tests -p 'test_cli_diagnostics.py'
PYTHONPATH=src uv run --locked --no-env-file python -m unittest discover -s tests -p 'test_job_tls.py'
PYTHONPATH=src uv run --locked --no-env-file python -m press_watch_api.commands.run_fetch_job --prepare-only --archive-month-limit 6
)
```

`--prepare-only` はDB接続や記事取得を開始せず、uvとscraper用Pythonの配置、DBドライバーの存在、記事取得・保存コマンドの読み込みを確認する。
保存用DTOに必要なPydanticが見つからない場合は、標準エラー出力に `job reason=dependencies_missing exit_code=1` だけを出して終了コード1を返す。

[接続設定の単体テスト](../apps/api/tests/test_job_tls.py)では、[定期取得の接続設定](../apps/api/src/press_watch_api/commands/_job_connection.py)がDirect接続用URLとCAを検証し、親のlibpq設定とロック用FDを除いて接続・SQL待ち時間を設定することを確認する。
[一時CAの配置処理](../apps/api/src/press_watch_api/db_tls.py)については、正常終了時と例外時のファイル削除と環境変数の復元を確認する。

[定期取得の単体テスト](../apps/api/tests/test_run_fetch_job.py)では、[ロック保持処理](../apps/api/src/press_watch_api/commands/_job_lock.py)のDB接続と通信路を模擬する。
接続主体が異なる場合にロックを取らないこと、取得SQLの引数が旧版の固定値 `0x5052455353574154` と一致すること、同じ接続での死活確認、競合・失敗の通知と終了時の解放を確認する。
OS共通の `SupervisorContractTest` では、通常取得とDB診断の両方でロック保持プロセスの起動引数全体を照合する。
[プロセス管理処理](../apps/api/src/press_watch_api/commands/_job_supervisor.py) の `supervise_processes()` は、取得とロック解放の成否を反映した終了理由と終了コードを返す。
[定期取得管理コマンド](../apps/api/src/press_watch_api/commands/run_fetch_job.py) の `supervise()` を直接呼ぶ場合は、解放処理の後に一度だけ結果を報告し、終了コードを返すことを確認する。
通常の `main()` では、`supervise_processes()` が成功を返しても、一時CA証明書の後始末が終わるまで報告しないことを確認する。
後始末に成功した場合は成功報告1件と終了コード0、失敗した場合は失敗報告1件と終了コード1を確認する。
ロック保持プロセスを模擬し、競合見送り、時間切れ、応答停止、SIGTERM時の終了順序、出力詰まりも確認する。
実際のPostgreSQL advisory lock、TLS handshake、保存ロールの実効権限、RailwayのSIGTERM・Cronは別の統合・実環境確認が必要となる。
APIでは、CA証明書を省略できること、空の値を拒否すること、処理後に元の設定へ戻ることを確認する。
Docker・隔離DB・必要イメージやツールの取得は承認範囲を確認してから行う。
実環境の接続・起動・停止再開の条件は[定期取得ジョブの運用](scheduled-fetch.md)を参照する。

定期取得管理コマンドが取得プロセスとその子プロセスを停止するテストはLinux専用とし、macOSのテスト一覧ではskipする。
LinuxではSIGTERMを無視する孫プロセスも含めて強制終了・回収を確認する。
検証済みの依存を備えたLinuxコンテナ上で`test_run_fetch_job.SupervisorTest`を実行する。

CLI診断の回帰テストでは架空の入力値を使います。
HTTP応答を模擬し、scraperが失敗理由を区別して報告し、入力値や元の例外の詳細を表示しないことを確認します。
robots.txtの確認に失敗した場合は、対象ページを取得しないことも確認します。
定期取得管理コマンドの警告と記事取得・保存コマンドのエラーメッセージが届くことを確認します。
記事取得・保存コマンドが標準エラー出力に直接書いた内容は表示されないことも確認します。
ロック保持プロセスの動作を模擬し、標準入出力をすべて閉じた定期取得管理コマンドでもロックの取得と解放が成功することを確認します。
取得プロセスが引き継いだ標準エラー出力のパイプを満杯にし、期限になると定期取得管理コマンドが取得プロセスを停止して回収することを確認します。
定期取得管理コマンドのstdoutがない場合は、保存完了のメッセージがstderrに届き、結果JSONが混ざらないことを確認します。
定期取得管理コマンドの引数エラーでは、満杯のブロッキングパイプをstderrに指定しても終了コード`1`で終了することを確認します。
記事取得・保存コマンドからscraperを起動するケースでは、同じ満杯のパイプに進捗を転送できない場合に、結果JSONを出さず終了コード`1`で終了することを確認します。

TLS・ロック・最小保存権限・期限のローカル統合検証は、承認後に次を使用する。
既存の`postgres:17`イメージと、次のコマンドでビルドするローカル検証用jobイメージを使い、ランダム名の一時コンテナとlocalhostの一時ポートを作る。
テスト用証明書・鍵とパスワードを生成し、実環境の接続情報を使わず、終了時にコンテナと一時ファイルを削除する。
取得ジョブに `--from-file` でテスト用のHTMLを渡し、記事を保存できることと、再実行しても重複しないことを確認する。
UPDATE・DELETE・TRUNCATE・schema CREATEの拒否、パスワード期限切れと復帰も確認する。
[保存中の中断テスト](../apps/api/integration_tests/run_fetch_job_tls.py) では、先に起動したジョブをコミットの直前または直後で待機させる。
後から起動したDB接続確認用のジョブがロック競合で処理を見送り、終了コード3を返すことを確認する。
次に、先に起動したジョブにSIGTERMを送り、終了コード143で中断することを確認する。
どちらも正常終了には数えない。
中断前にコミットした場合だけ新規記事が残り、既存の原本と所属はどちらの場合も保たれることを確認する。
同じ入力で再実行を繰り返しても、対象のURLが1件だけ保存されていることを確認する。
検証runnerは親の`PG*`を最初の接続から除去し、Docker Desktopの既知Unix socket（Linuxでは`/var/run/docker.sock`）と固定CLI・一時設定ディレクトリだけを使う。
対応するsocketがなければ起動前に止まり、親のremote contextへフォールバックしない。
DB schemaはモデルから作成するため、migrationの検証は既存のPostgreSQL integrationで別に行う。

ビルド前に[本番用Dockerの隔離手順](production-docker.md)で`production_validation_cli`と最新ソースをコピーした`validation_root`を準備する。
Dockerビルドはその固定CLI・既知ローカルsocketを通し、通常のDocker contextへ依存させない。
以下は準備した同じシェルで実行し、ビルドやディレクトリ移動に失敗した場合は後続の検証を停止する。

```bash
(
set -e
(cd "${validation_root:?}"
production_validation_cli build --target job -f infra/docker/python.Dockerfile -t presswatch-original-job-validation:local .
production_validation_cli build --target scheduled-job -f infra/docker/python.Dockerfile -t presswatch-scheduled-job-validation:local .)
(cd apps/api
PYTHONPATH=src uv run --locked --no-env-file python -m integration_tests.run_fetch_job_tls)
)
```

## Phase 8の入力値上限とリクエスト数制限

2026年12月21日、公開候補 `d2e9db0` をmacOS（arm64）で検証しました。
[一覧API](requirements.md#req-012-一覧取得apiを提供すること)と[検索・絞り込み](requirements.md#req-013-検索絞り込みに対応したapiを提供すること)の入力上限、[Webと内部APIそれぞれの制限](deployment.md#一般公開前の過剰要求対策)が仕様と一致しました。
内部APIはDB処理をMockにしてFastAPIに直接要求し、Webは本番ビルドを模擬APIに接続しました。
[前回のDocker検証](production-docker.md#公開候補の匿名閲覧の検証)からの変更は文書のみで、今回はDocker・実DB・Railwayを使用していません。

### 既存テストでの確認

[隔離手順](#隔離検証の準備と実行経路)に従い、秘密ファイル・既存の認証設定や依存を含めず、設定とキャッシュを一時領域に分けます。
APIは `apps/api` のマニフェスト、lockfile、`src`、`request_rate_limit_test_support.py`、`tests` 内の対象テスト2ファイルと `api_test_constants.py` を使用します。
空の環境から一時領域内の `HOME` と `UV_CACHE_DIR` を指定し、`UV_NO_CONFIG=1`、`UV_KEYRING_PROVIDER=disabled`、`NETRC=/dev/null` を設定します。
今回の検証では、インストール済みのPython 3.14.3の実行ファイルを `UV_PYTHON` に絶対パスで指定し、`UV_PYTHON_DOWNLOADS=never` でPythonの自動取得を無効にしました。
`apps/api` で `uv sync --locked` を実行し、同じ環境設定でコピーのルートから次のコマンドを実行します。
uv 0.11.2で入力境界9件と要求数制限2件がすべて成功しました。

```bash
(
  set -e
  cd apps/api
  export PYTHONPATH=src:tests
  suite=test_press_releases_api.PressReleaseListApiTest
  uv run --locked --no-env-file python -m unittest -v \
    "$suite.test_list_accepts_minimum_pagination_parameters" \
    "$suite.test_list_accepts_maximum_pagination_parameters" \
    "$suite.test_list_passes_maximum_page_size_to_repository" \
    "$suite.test_list_rejects_out_of_range_pagination_parameters" \
    "$suite.test_list_returns_empty_response_without_query_after_last_page" \
    "$suite.test_list_accepts_maximum_title_query_length" \
    "$suite.test_list_rejects_title_query_over_maximum_length" \
    "$suite.test_fixed_category_normalization_preserves_search_and_pagination" \
    "$suite.test_fixed_category_rejects_invalid_input_before_repository"
  uv run --locked --no-env-file python -m unittest -v test_request_rate_limit
)
```

入力境界の9件は要求数制限を常に許可する処理に差し替えます。
[実時間の検証](#実時間での入力境界と復帰)と同じ5項目の上限に加え、ページ条件の下限・下限未満、空白除去前の文字数、空要素・重複除去前のカテゴリ指定数を確認しました。
最終ページを超えても許容範囲内ならHTTP 200と空の `items`、`page=10001` なら422でした。

WebはNode.js 24.24.0、pnpm 12.8.1で[本番ビルドとChromiumの準備](#webの画面テスト)を済ませ、隔離コピーのルートで次を実行します。
Playwright 1.63.0で `public` のWebに匿名でアクセスし、Basic認証情報を設定しない場合とテスト用の値を残した場合の2件とも成功しました。

```bash
pnpm test:web --project=public-rate-limit-no-credentials --project=public-rate-limit
```

要求数制限のテストは時計を固定して枠を使い切り、次の結果を確認しました。
どちらも枯渇時はHTTP 429と `Retry-After: 1` を返し、`/health` は200でした。

| 対象 | 共有枠と拒否位置 | 時計を進めた結果 |
| --- | --- | --- |
| 内部API | 記事一覧とカテゴリ一覧の同時22要求で200が20件、429が2件。拒否時はDBセッション生成なし | 499ミリ秒で429、500ミリ秒で200。開始から120秒後は20件が200、次の1件が429 |
| Web | 初回HTML・先読み・通常要求で10件。以降の検索を含む拒否時は模擬APIへの要求なし | 999ミリ秒で429、1,000ミリ秒で再読み込みが200。検索条件を維持して記事を表示 |

初回復帰時に通る件数の実測はしていません。
経過時間に応じて[内部API](../apps/api/src/press_watch_api/request_rate_limit.py)は毎秒2件、[Web](../apps/web/proxy.ts)は毎秒1件を容量まで補充する計算を実装で確認しました。

### 実時間での入力境界と復帰

一時的な確認処理で、時計を差し替えず、他の要求が枠を消費しない新規プロセスを使いました。
内部APIは[既存テスト](../apps/api/tests/test_request_rate_limit.py)と同じ `ASGITransport` とDB処理のMockを使い、アプリの制限処理と共有枠をそのまま使用します。
最初の10要求で、他の条件を有効に保ち、次の各行の2通りを順に `GET /press-releases` へ送ります。
全5項目で期待どおり上限は200、超過は422となり、エラーの対象項目も一致しました。

| 入力 | HTTP 200 | HTTP 422 |
| --- | --- | --- |
| `page` | 10,000 | 10,001 |
| `page_size` | 100 | 101 |
| `q` | 「水」100文字 | 末尾に空白を1文字追加 |
| `fixed_category` の指定数 | 同名で `air` を20回 | 空要素を1件追加 |
| `fixed_category` の各値 | `a` 100文字 | 末尾に空白を1文字追加 |

続けて同じ枠で `GET /fixed-categories` と `GET /press-releases` を交互に送ります。
422を含めて数え、復帰確認には記事一覧を使います。

WebはPlaywright終了後にポートの解放を確認し、隔離コピーの `apps/web` から次の2プロセスを別々に起動します。
Basic認証の2変数とテスト用時計の設定は渡さず、各サーバーの起動を確認してから次に進みます。

1. `node tests/support/api-server.mjs` を起動し、10秒以内に `http://127.0.0.1:3107/__ready` が200で `ready: true` を返すことを確認します。
2. 次のコマンドでWebを起動し、120秒以内に `http://127.0.0.1:3118/health` が200を返すことを確認します。

   ```bash
   NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 \
   PRESSWATCH_WEB_ACCESS_MODE=public \
   PRESSWATCH_API_BASE_URL=http://127.0.0.1:3107 \
   pnpm start --hostname 127.0.0.1 --port 3118
   ```

3. 認証ヘッダーなしで `http://127.0.0.1:3118/` を1件ずつ取得し、復帰前後の模擬APIの `/__requests` を比較します。

各経路の検証は起動後30秒以内とし、初回429が下表の範囲より早ければ停止し、上限までに出なければ追加要求せず判定を保留します。
範囲内で最初の429と `Retry-After: 1` を確認したら、再起動や枠のリセットをせず1.1秒待ち、1回だけ再要求します。
自然補充で初回429が遅れるため、復帰確認を含めて内部APIは最大25要求、Webは一覧に最大15要求としました。

| 対象 | 初回429の想定範囲 | 実測 | 待機後の実測 |
| --- | --- | --- | --- |
| 内部API | 21～24件目 | 開始から14ミリ秒、21件目のカテゴリ一覧で429 | 1,101ミリ秒待機後の22件目が200。同じ制限インスタンスで空の `items` と正しい `pagination` を確認 |
| Web | 11～14件目 | 開始から104ミリ秒、11件目で429 | 1,101ミリ秒待機後の12件目が200。同じ待受プロセスで合成記事のHTMLを確認し、記事一覧とカテゴリ一覧を再取得 |

起動失敗や検証中断の場合も、今回起動したプロセスだけを停止し、ポートの解放を確認して専用の一時領域を撤去します。
今回は検証用ポートに待受が残っていないことと、一時領域の削除を確認しました。

## Phase 8での定期取得の成否判定

2026年12月21日、公開候補 `88a560c` をmacOS（arm64）、Python 3.14.3、uv 0.11.2で検証しました。
取得とDB操作を模擬したところ、**新着を保存した正常終了と、commit後に保存用セッションを閉じたときの異常終了で、同じ結果JSONが出ました。**
[予定実行で記事を取得したことの確認](scheduled-fetch.md#予定実行で記事を取得したことの確認)や取得処理の異常調査では、[実行結果の判定](scheduled-fetch.md#実行結果の判定)に従います。
同じ実行のJSON、診断、定期取得管理コマンドの終了理由と終了コードを照合します。

### 既存テストの実行範囲

[API検証と同じ環境変数・認証設定の隔離](#既存テストでの確認)に加え、テストを起動する環境の `TMPDIR` に専用の一時領域を指定します。
定期取得管理コマンドのテストで `JOB_ENV` を使う子プロセスには `TMPDIR` が引き継がれず、テスト用の合成CAがOS既定の一時領域に作られることがあります。
このファイルは通常、定期取得管理コマンドの処理が終わると自動で削除されます。

`apps/api` と `packages/scraper` の必要なソース、`pyproject.toml`、`uv.lock` を元の相対パスでコピーし、両方で `uv sync --locked` を実行します。
準備確認用の `uv` を `PATH` に含め、`apps/api/tests` には下記5モジュールと `api_test_constants.py`、`fetch_cli_subprocess_support.py`、`fetch_job_subprocess_support.py`、`fetch_job_worker_subprocess_support.py`、`scraper_subprocess_support.py` を用意します。
実際のscraperを起動する進捗出力テストでは子のuvに隔離設定が引き継がれないため、診断テストはFD切り替え失敗時の後始末を含む5件に絞ります。
隔離コピーのルートから次のコマンドを実行します。

```bash
(
  set -e
  cd apps/api
  suite=test_cli_diagnostics.CliDiagnosticBoundaryTest
  UV_OFFLINE=1 PYTHONPATH=src:tests uv run --locked --no-env-file python -B -m unittest -v \
    test_run_fetch_job test_fetch_and_save_command test_fetch_and_save_transaction test_job_tls \
    "$suite.test_replace_with_devnull_closes_fd_when_dup2_fails" \
    "$suite.test_argument_diagnostics_do_not_repeat_input" \
    "$suite.test_missing_stderr_does_not_redirect_parser_diagnostics_to_stdout" \
    "$suite.test_unwritable_stdout_reports_committed_result_failure" \
    "$suite.test_unwritable_stdout_does_not_prevent_commit_when_stderr_is_full"
)
```

2026年12月21日の検証では、FD切り替え失敗のテストはトランザクションに含まれていました。
定期取得管理コマンド12件、記事取得・保存コマンド10件、トランザクション20件、TLS設定5件、診断4件の計51件が成功し、Linux専用の `SupervisorTest` 11件はスキップしました。
既知URLの読取り・保存・commitで同じ `StatementError` を発生させた3件は、いずれもJSONがなく、`database operation failed` と終了コード1を確認しました。
別のテストではcommit後にJSONも診断も出力できず、終了コード1になることを確認しました。
このときはテスト用の記録だけでcommitの呼び出しを確認できました。
準備とDB接続確認は、既存テストと実装から `prepared` と `database_checked` がどちらも取得を開始せずに終了コード0を返すことを確認しました。

### 模擬した月別巡回の実行結果

隔離コピーの `apps/api` で上記と同じ実行環境を使い、一時スクリプトから[模擬ロック付きの `run_supervisor`](../apps/api/tests/fetch_job_subprocess_support.py) に子プロセスの起動引数を渡します。
今回は `timeout=8`、`grace=1`（秒）を指定しました。
`run_supervisor` の戻り値をプロセスの終了コードにし、実行ごとにstdoutとstderrを分けて取得します。

1. 子プロセスで [CLIテストの補助コード](../apps/api/tests/fetch_cli_subprocess_support.py) と同様に、`db.get_session_factory` と `_scraper_process.run_scraper_process` を差し替えてから `runpy.run_module` で記事取得・保存コマンドを起動します。
   月別巡回には `--archive-month-limit 6 --known-release-months 3 --verbose` を指定し、子からの外部接続と追加プロセスの起動を禁止します。
2. scraperのstdoutには、起点の `source_url`、合成記事2件の `items`、月別URL（末尾 `202611.html`）1件の `fetched_page_urls`、`stop_reason` を含むJSONを返します。
   通常は `archive_month_links_exhausted` とし、最初の月が全件既知なら記事を空にして `duplicate_release_detected` を指定します。
   月別0ページのケースでは、scraperの終了コードを0とし、`items` と `fetched_page_urls` を空配列にします。
3. 読取り用と保存用に別のMockセッションを返します。
   読取り用の `scalar` は最新公開日、`scalars` は既知URLを1件返します。
   [重複スキップのテスト](../apps/api/tests/test_fetch_and_save_transaction.py) と同様に分類ルールを固定し、保存用の `scalars` から合成記事の先頭1件を返して保存処理に件数を計算させます。
   DB異常は保存用の `scalars` または `close` にそれぞれ `StatementError` を設定します。

5件とも期待どおりでした。
件数は取得・保存・スキップの順で、異常終了の3件では定期取得管理コマンドがすべて `acquisition_failed_save_state_unknown` を報告しました。

| 入力・障害箇所 | 記事取得・保存コマンドの結果JSON | 終了理由または子プロセスの診断 | 定期取得管理コマンドの終了コード |
| --- | --- | --- | --- |
| 新着あり | 月別1ページ、2・1・1、`archive_month_links_exhausted` | `completed` | 0 |
| 最初の月が全件既知 | 月別1ページ、0・0・0、`duplicate_release_detected` | `completed` | 0 |
| scraperが正常終了し、月別ページ一覧が空 | なし | `archive crawl returned no month pages` | 1 |
| 保存時に例外 | なし | `database operation failed` | 1 |
| commit後のcloseで例外 | 新着ありと同じ | `operation=close committed=true` | 1 |

Mockでは月別0ページで保存用セッションを作らず、保存時の例外でrollbackし、commit後のclose失敗ではrollbackしないことを確認しました。
これらは内部の呼び出し記録です。
実行結果だけで保存成否が分からない場合は、DB照合まで再実行を保留します。
検証プロセスが残っていないことを確認し、一時領域を削除しました。

### 過去の実績と今回の確認範囲

2026年11月9日の予定実行は10:30 JST枠が月別1ページで0・0・0、16:30 JST枠が月別2ページで4・4・0となり、両枠とも `completed`、終了コード0でした。
[12月7日の予定実行](scheduled-fetch.md#hobby移行と期限延長後の取得結果)でも保存件数とDB増加件数が一致しました。
予定枠の近くに手動・設定適用・由来不明の成功しかない場合は、予定実行の成功に数えません。
記録がないときは起動遅延や前回実行の残存を調べ、起動後の排他競合による終了3と区別します。

12月9日の検証対象 `1d6d289` と今回の検証対象 `88a560c` の間で、API・scraper・Python用Dockerfile・合成HTMLに差分はありませんでした。
そのため、[定期取得管理コマンドの検証](#定期取得管理コマンドを検証する)のうち進捗出力、Linuxでの時間切れ（124）とSIGTERM（143）、隔離PostgreSQLでの排他競合・commit前後の中断は過去の結果を利用しました。
SIGINT（130）は[定期取得管理コマンド](../apps/api/src/press_watch_api/commands/run_fetch_job.py)の実装で確認しました。
今回は実サイト、Docker、実DB、Railwayを使用していません。

## 過去のWeb検証

### Phase 6-7のローカル確認実績

取得失敗、片側失敗、取得中と空状態、手動再取得を応答制御サーバーで検証しました。実APIとの接続確認と、タイムアウトや要求数の合成テストは別です。
[当時の確認記録](https://github.com/64-HiroByte/press-watch/blob/9cb5dda/docs/local-development.md#phase-6-7のローカル確認実績)。

### Phase 6-8のローカル確認実績

一覧と件数、ページ送り、記事リンク、取得後の同一画面への復帰を確認しました。応答制御サーバーと専用DB・実APIを使った確認を分けています。
[当時の確認記録](https://github.com/64-HiroByte/press-watch/blob/9cb5dda/docs/local-development.md#phase-6-8のローカル確認実績)。

### Phase 6-9のローカル確認実績

日本語キーワード、片側・両側の公開日、検索・リセット、ページ位置、エラー時の入力を検証しました。実APIとの確認範囲とOS固有の日本語IMEの未確認事項を記録しています。
[当時の確認記録](https://github.com/64-HiroByte/press-watch/blob/9cb5dda/docs/local-development.md#phase-6-9のローカル確認実績)。

### Phase 6-10のローカル確認実績

カテゴリ単一・複数のOR、他条件とのAND、全選択・全解除、未分類と複数所属を検証しました。合成応答と専用DB・実APIでそれぞれ確認しています。
[当時の確認記録](https://github.com/64-HiroByte/press-watch/blob/9cb5dda/docs/local-development.md#phase-6-10のローカル確認実績)。

### Phase 6-11の結合確認と文書点検

専用DBの合成記事を使い、一覧・検索・絞り込み・ページ送りの結合動作と、表示・キーボード操作を確認しました。Supabaseや本番データでの検証とは分けています。
[当時の確認記録](https://github.com/64-HiroByte/press-watch/blob/9cb5dda/docs/local-development.md#phase-6-11の結合確認と文書点検)。

### Next.jsのセキュリティ更新

Next.jsと関連依存を更新し、ローカル・隔離Dockerで版と画面の動作を確認しました。
[当時の確認記録](https://github.com/64-HiroByte/press-watch/blob/9cb5dda/docs/local-development.md#nextjsのセキュリティ更新)。

### Phase 6-12のWeb URL整理の確認実績

Web URLの正規化、条件共有・復元、履歴と下書きの保持を確認しました。
[当時の確認記録](https://github.com/64-HiroByte/press-watch/blob/9cb5dda/docs/local-development.md#phase-6-12のweb-url整理の確認実績)。

### Phase 6のmain統合前点検

Phase 6統合前にWeb・scraper・API、DB統合、合成データを使う実API画面を確認しました。初回の実データスナップショット専用検証は別経路です。
[当時の確認記録](https://github.com/64-HiroByte/press-watch/blob/9cb5dda/docs/local-development.md#phase-6のmain統合前点検)。

### Phase 6のmain統合結果

Phase 6のmain統合とCIの結果を確認しました。テストが参照したコードとデータの範囲は当時の記録を参照してください。
[当時の確認記録](https://github.com/64-HiroByte/press-watch/blob/9cb5dda/docs/local-development.md#phase-6のmain統合結果)。
