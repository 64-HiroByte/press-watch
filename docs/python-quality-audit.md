# Pythonコードの点検結果

**Ruffはローカルで任意に利用する。**
未定義名や末尾空白は基本検査で確認し、行長とimportは補助検査で候補を探してから個別に判断する。
和文の幅や再公開する名前を機械的に直すと、読みやすさや既存の利用方法を損なうおそれがある。
CIへの追加は見送り、コードスタイルの仕上げ後に、残った指摘と運用負担を踏まえて再検討する。

## ローカルでの確認方法

製品の依存関係から分離したRuff 0.17.8を使える場合に、リポジトリ直下で実行する。
この方針による設定ファイルや依存関係の追加はなく、自動修正とフォーマッターは使わない。

基本検査では未定義名、importの位置、タブや末尾空白などを調べる。

```sh
git ls-files -z '*.py' | xargs -0 ruff check --isolated --no-cache --no-fix \
  --target-version py314 --select E4,E7,E9,F821,F822,F823,W191,W291,W292,W293
```

補助検査には [試行時のコマンド](#ruffの試行) を使う。
基本検査に4規則を加えたもので、指摘の有無を合否判定に使わない。
場所と理由を調べるときは `--statistics` を外し、変更行と照合する。
Ruffを使わない場合も、以下の文字数の確認と差分レビューを行う。

## 点検の前提

[品質向上計画の点検基準](python-quality.md#1-pep-8の点検と検査方法) に沿って、処理の順序や仕様を読み違えやすい箇所を選んだ。
[日本語表現の追加点検](#日本語表現の追加点検) を除き、行番号は `9d88f15` 時点を指す。
計画文書の統合後（`40dda59`）もPythonの差分はない。
表のテストは後続の変更で確認するもので、今回の点検はソースと構文木の照合、静的検査に限った。

## 対象と再確認の方法

リポジトリ直下で `git ls-files '*.py'` に含まれる実装56件、テストと補助コード69件、マイグレーション関連4件を対象にした。
Python 3.14.6で全129件を読み、[予備調査と同じ数え方](python-quality.md#調査の基準) で次の結果を再現した。

- 改行を除きインデントを含めて `len` で数えると、79文字超は939行、うち99文字超は92行だった。
  99文字超の内訳は実装6行、テストと補助コード86行だった。
  コメントだけの行とモジュール・クラス・関数のdocstringは72文字超が41行で、全行の集計と重なる。
- `ast.parse` で反復対象をたどると、文字列だけの列挙が62か所、複合的な列挙が58か所あった。
  別に `ast.Compare` の `In` と `NotIn` を演算子ごとに数えると88か所で、右辺がリスト・タプル・集合・辞書のリテラルだったのは28か所だった。
  比較には条件式以外も含めた。
- `tokenize` のブロック開始時の字下げはすべて4文字ずつ増え、行末のバックスラッシュによる継続はなかった。
  継続行は括弧と引数のまとまりを見比べる。
- 変更後は対象ファイルの増減も確認し、同じ基準で数え直す。
  80〜99文字の行は入力と期待値の対応や条件のまとまりを見て判断し、長いURLや出力文字列は値や改行を照合する。
  importの順序を変える前に再公開、登録処理、循環依存を確認する。

## 変更候補と維持する理由

### 例外処理と終了条件

| 場所 | 判断と理由 | 確認するテスト |
| --- | --- | --- |
| [プロセス管理処理](../apps/api/src/press_watch_api/commands/_job_supervisor.py) 48〜51、190〜227行 | 条件式で回収が進む理由を示し、PIDが0の場合と子がいない場合を区別する。取得側の回収後に解放を要求し、送信失敗時も終了を待つ。先に確定した失敗と待機上限を保ち、加算値の由来は推測しない | [定期取得](../apps/api/tests/test_run_fetch_job.py) の競合・強制回収・最終報告と、[解放要求失敗時の確認](python-quality.md#2-例外処理と終了条件) |
| [ロック保持](../apps/api/src/press_watch_api/commands/_job_lock.py) 68〜77行、[子プロセスの停止](../apps/api/src/press_watch_api/commands/_scraper_process.py) 165〜177行 | 通信相手へ失敗を返せない場合と、既にプロセスが存在しない場合の違いを明記する。失敗終了、通信路の解放、子の終了待ちを残す | 定期取得の通信切断、[起動失敗と割り込み](../apps/api/tests/test_scraper_process.py) |
| [APIの診断](../apps/api/src/press_watch_api/commands/_cli_diagnostics.py) 70〜124行、[定期取得の報告](../apps/api/src/press_watch_api/commands/run_fetch_job.py) 58〜68行、[scraperの出力](../packages/scraper/src/press_watch_scraper/_cli_diagnostics.py) 89〜95行 | 診断先の障害を無視できる範囲と、元の出力失敗を呼び出し側に伝える経路を区別する。両者を一律に握りつぶさない | [診断先の閉鎖・詰まり](../apps/api/tests/test_cli_diagnostics.py)、[CLI出力](../packages/scraper/tests/test_cli_output.py) |

### イテレーションとデータ定義

| 場所 | 判断と理由 | 確認するテスト |
| --- | --- | --- |
| [再分類の統合テスト](../apps/api/integration_tests/test_fixed_category_reclassification.py) 576行、[コマンドのテスト](../apps/api/tests/test_reclassify_fixed_categories_command.py) 192行 | 操作・対象・失敗条件を読む間にループ本体が見えにくい。まずケース一覧にローカル名を付け、位置の混同が残る場合だけ各項目にも名前を付ける | 同じテストで読取・削除は2回目、判定・中断は1,001回目を維持し、コマンド側は処理4通り、commit 2通りの取消・終了処理を確認 |
| [巡回状態の検査](../packages/scraper/src/press_watch_scraper/_crawl_state_manifest.py) 165〜171、308〜310、342、383〜392行 | 日時などの短い列挙と型検査は近くに残す。許可集合を囲む余分な括弧と、保存失敗だけを許す単一要素の集合は条件を直接読める形にする | [巡回状態](../packages/scraper/tests/test_crawl_state.py) の不正な型・状態・保存情報の組み合わせ |
| [CSVの重複判定](../apps/api/src/press_watch_api/services/fixed_category_csv.py) 136行、[読み取りスレッド](../apps/api/src/press_watch_api/commands/_scraper_process.py) 122行 | 判定と列名、関数とスレッド名が対で読めるためその場に残す。最初のエラーと起動順が変わる集合化を避ける | [CSV検査](../apps/api/tests/test_fixed_category_csv.py)、読み取り開始失敗時の回収 |
| [返却列](../apps/api/tests/test_press_release_repository.py) 219行、[必須キー](../apps/api/tests/test_real_snapshot_validation.py) 109行、[robots.txt](../packages/scraper/tests/test_robots_fetch.py) 352行、[応答検証](../packages/scraper/tests/test_snapshot_fetch.py) 153行 | 一覧と検査内容を対比できるよう、長い一覧はテスト内で役割を命名する。期待値を製品の定義から生成しない | 各テストで順に8列、トップレベル7キー、8組、9組の対応と順序を照合 |

### 診断理由・数値・テスト用URL

| 場所 | 判断と理由 | 確認するテスト |
| --- | --- | --- |
| [例外の送出](../packages/scraper/src/press_watch_scraper/_env_press_http.py) 536〜628行と[表示理由](../packages/scraper/src/press_watch_scraper/_failure_diagnostics.py) 93〜109行 | 同じ理由の片側だけが変わると分類が変わる。表記を共有しても公開可能な理由の限定、原因の型、応答不備4種類を同じ表示にする条件を保つ | robots.txtの応答別テストと[進捗出力の失敗](../packages/scraper/tests/test_cli_crawl_state.py) 342行。CLIと巡回記録を別々に確認 |
| [DBエラー](../apps/api/src/press_watch_api/http_errors.py) 29、44、79〜91行 | 500と503を名前付きのHTTPステータスで表し、OpenAPI・応答本文と分類の対応を明確にする | [HTTPエラー](../apps/api/tests/test_http_errors.py)、[回帰テスト](../apps/api/tests/test_http_error_regressions.py) |
| [保存用接続](../apps/api/src/press_watch_api/commands/_job_connection.py) 55〜56行、[ロック用接続](../apps/api/src/press_watch_api/commands/_job_lock.py) 42〜43行 | 秒とミリ秒を名前で区別する。接続待ちは保存側の文字列とロック側の整数を維持し、同じ値でも用途ごとに扱う | [保存側](../apps/api/tests/test_job_tls.py) 132〜133行、定期取得のロック側466〜467行 |
| [巡回](../packages/scraper/tests/test_env_press_crawl.py) 15〜20行、[取得](../packages/scraper/tests/test_env_press_fetch.py) 21行、[CLI](../packages/scraper/tests/test_cli.py) 31〜34行、[解析](../packages/scraper/tests/test_env_press.py) 14〜19行 | 一覧・月別・記事の同じ値を[テスト定数](../packages/scraper/tests/scraper_test_constants.py)にまとめる。異なる月やオリジン、相対パスと絶対URLの期待値を区別する | 各テストでURL解決、巡回順、重複停止、転送拒否、要求間隔、出力を比較 |
| HTTPエラー85行、回帰テスト143〜147行、返却列のテスト185行、[記事保存](../apps/api/tests/test_press_release_save.py) 291行 | 合成記事のURLと接頭辞を[APIテスト定数](../apps/api/tests/api_test_constants.py)に集約する。記事1と2、不正入力、非出力確認用の値を混ぜない | 同じテストでDTO・SQL・重複判定、0から始まる1,001件の順序と分割を比較 |

### コードスタイルの仕上げ

先に変更する箇所はその作業で整え、次の候補は残っているものだけを扱う。

| 場所 | 判断と理由 | 確認するテスト |
| --- | --- | --- |
| [分類ルール](../apps/api/src/press_watch_api/services/fixed_category_classification.py) 48、54〜55行、[初期投入](../apps/api/src/press_watch_api/commands/seed_fixed_categories.py) 51行、表示理由の7、93行 | 実装の99文字超6行。例外の引数、ジェネレーター式、CLI引数、importは括弧で区切る。理由の列挙は診断理由の整理で扱う | [分類](../apps/api/tests/test_fixed_category_classification.py)、[初期投入コマンド](../apps/api/tests/test_seed_fixed_categories_command.py)、robots.txtの表示理由 |
| 分類の単体テストと[統合テスト](../apps/api/integration_tests/test_fixed_category_classification.py)、[取得失敗の診断](../apps/api/tests/test_fetch_and_save_scraper.py) 97行 | 分類だけで99文字超が単体11行、統合23行ある。SQLの条件と更新値、長いassertionの実測値と期待値を分け、期待文字列自体は保つ | 同じテストで分類結果、不一致時の保存取消、診断の固定部分を比較 |
| [記事一覧API](../apps/api/tests/test_press_releases_api.py) 425、473〜474行など、[記事保存処理](../apps/api/src/press_watch_api/services/press_release_save.py) 112行 | 72文字超の説明41行のうち37行は記事一覧APIのテストに集中する。引数名の反復を短くし、差し替える対象や分類エラーの発生条件を残す | 記事一覧APIと記事保存のテストの引数、実際の呼び出し、検証する値を照合 |
| [TLSテスト](../apps/api/tests/test_job_tls.py) 3〜11行、[CLI出力](../packages/scraper/tests/test_cli_output.py) 41、550行 | 標準ライブラリとSQLAlchemyの境界に空行を入れ、関数・メソッド前の余分な空行を整理する。単なる並べ替えは一括適用しない | 同じテストの読み込みと検出件数 |
| [例外名](../apps/api/src/press_watch_api/commands/_scraper_cli.py) 43行、[接続前の検査](../apps/api/tests/test_fetch_job_validation_safety.py) 38行 | 取得の失敗と検査の終了を表す既存の例外名を維持する。どちらも意味が明確で、接尾辞だけを理由に改名しない | 取得失敗の診断、接続前の停止 |
| [スナップショットの判定](../packages/scraper/src/press_watch_scraper/env_press.py) 166〜169行 | 未指定と空集合で厳格な解析の要否が異なるため真偽値判定に短縮しない | 巡回テスト337行は非空の集合を使う。条件に触れる場合は下記の境界を追加で確認 |

月別表のない一覧を模擬した場合、`snapshot_urls=None` では通常解析を行い、空集合を渡すと [厳格な解析](../packages/scraper/src/press_watch_scraper/_env_press_html.py) で `InvalidArchiveMonthUrlError` になることを確かめる。
正常な一覧では、渡した空集合そのものに月別URLが追加されることも確かめる。

## 日本語表現の追加点検

グループ2の統合後（`b53c406`）に、Git管理下のPythonファイルと `docs/` のMarkdownで「監督」を検索した。
この節の行番号と件数はこの時点のもので、修正件数の目標にはしない。

| 対象 | ファイル数 | 該当行数 | 出現数 |
| --- | ---: | ---: | ---: |
| APIの実装とテスト | 4 | 10 | 10 |
| 計画・進捗・設計・検証の文書 | 6 | 25 | 26 |

[進捗表](tasks.md) の562行目は、リンクの表示名とアンカーの両方に同じ語がある。
この時点では「監督」以外の表現は関連箇所から例を選ぶにとどめ、コメント・Docstring・技術文書の横断点検は行っていなかった。
[日本語の基準](python-quality.md#日本語で処理を説明するときの基準) に従い、6bと6cで実装と照合した結果を[コメントとDocstringの再点検](#コメントとdocstringの再点検) と [技術文書の再点検](#技術文書の再点検) にまとめた。

| 場所 | 読み取りにくい点 | 修正の候補と確認する内容 |
| --- | --- | --- |
| [ロック保持処理](../apps/api/src/press_watch_api/commands/_job_lock.py) 1、73行、[プロセス管理処理](../apps/api/src/press_watch_api/commands/_job_supervisor.py) 47、52行 | 「監督側」では通知先や子を回収する主体が曖昧になる | 通知先は「親プロセス」とする。`waitpid` の説明では、終了を待つ対象の子プロセスがいない場合と、子プロセスが残っていて今すぐ回収できない場合を区別する |
| [定期取得管理コマンド](../apps/api/src/press_watch_api/commands/run_fetch_job.py) 1、101、132行 | 「監督の起動」「後始末後」では処理の内容や順序が分かりにくい | 起動から回収までの役割は「プロセス管理」とする。`main()` が一時CA証明書の後始末を終えてから結果を報告することを明記する |
| [定期取得のテスト](../apps/api/tests/test_run_fetch_job.py) 119行 | 「一度だけ監督する」では何を数えるのか分からない | 引数の順序を保ち、取得モードで `supervise_processes()` を一度だけ呼ぶことを検証していると書く |
| [robots.txtの取得](../packages/scraper/src/press_watch_scraper/_env_press_http.py) 510行 | 「redirectを送信前に拒否するhandler」では送信する対象が曖昧になる | 転送先にリクエストを送る前にリダイレクトを拒否することを説明する |
| [責務分割の計画](python-refactoring.md) 230、236、238行 | 「プロセス監督」「監督結果」が表す範囲を区別しにくい | 見出しは「プロセス管理」、戻り値は「終了理由と終了コード」と書き分ける。見出しを変える場合は進捗表などからのリンクを確認する |
| [検証手順](testing.md) 1409行 | 「新実行の競合見送り後に旧実行を中断する順序を合成」では起動順と終了コードの対応を追いにくい | 後から起動したジョブが競合で終了した後、先に起動したジョブをSIGTERMで中断する順に書く。終了コードがそれぞれ3と143であることを確認する |

## Ruffの試行

[PyPIのRuff 0.17.8](https://pypi.org/project/ruff/0.17.8/) のmacOS arm64用wheelを一時領域に取得し、配布情報とSHA-256が一致することを確かめた。
以下はリポジトリ直下で同じ版の実行ファイルを `ruff` として使う場合の試行条件である。
プロジェクトの依存や設定は変更せず、自動修正・整形は行わない。

```sh
git ls-files -z '*.py' | xargs -0 ruff check --isolated --no-cache --no-fix \
  --target-version py314 --line-length 99 \
  --config 'lint.pycodestyle.max-doc-length=72' \
  --config 'src=["apps/api/src","packages/scraper/src","apps/api/tests","apps/api/integration_tests","packages/scraper/tests"]' \
  --select E4,E7,E9,F821,F822,F823,W191,W291,W292,W293,F401,I001,E501,W505 \
  --statistics
```

検出件数は変更が必要な箇所の数とは異なる。
この組み合わせで102ファイルに399件あり、同じ行に2種類の指摘がある場合も含む。
上のコマンドは指摘があると終了コードが非ゼロになる。

| 規則 | 件数 | 読み方 |
| --- | ---: | --- |
| `E4,E7,E9,F821,F822,F823,W191,W291,W292,W293` | 0 | importの位置や文の書き方、未定義名、タブ・行末空白など。これらだけの実行でも指摘なし |
| [F401](https://docs.astral.sh/ruff/rules/unused-import/) | 16 | ファイル内で使っていない名前。外部からの参照と登録処理を要確認 |
| [I001](https://docs.astral.sh/ruff/rules/unsorted-imports/) | 91 | 実装33、テストと補助コード55、マイグレーション関連3。区分に加え並び順や書式も対象 |
| [E501](https://docs.astral.sh/ruff/rules/line-too-long/) | 100 | 99文字超の92行と共通89行。文字数だけで検出した3行、Ruffだけで検出した11行 |
| [W505](https://docs.astral.sh/ruff/rules/doc-line-too-long/) | 192 | 72文字超の説明41行と共通39行。文字数だけで検出した2行、Ruffだけで検出した153行 |

追加で命名規則 `N` を調べると例外名の末尾に関する `N818` が2件、プレビューの `E1,E2,E3` では空行の `E303` が2件だった。
この4件は上表に含めていない。
表の先頭の規則だけを選んだ場合も、標準入力の確認用コードに含めた未定義名と末尾空白はそれぞれ `F821` と `W291` で検出できた。

### 自動修正を避ける理由

- F401の14件は [env_press.py](../packages/scraper/src/press_watch_scraper/env_press.py) 8〜31行で分割前の参照先を保つために公開している名前である。
  削除せず、変更時は従来のモジュールから各名前を読み込めるか個別に確認する。
  [CLIテスト補助](../packages/scraper/tests/cli_test_support.py) 16行の1件も、[基本](../packages/scraper/tests/test_cli.py)・[月別](../packages/scraper/tests/test_cli_archive.py)・[巡回状態](../packages/scraper/tests/test_cli_crawl_state.py) から読み込まれている。
  残る[モデルのテスト](../apps/api/tests/test_fixed_category_models.py) 11行は、直後の `Base` の読み込みでも[パッケージの初期化](../apps/api/src/press_watch_api/models/__init__.py)が起きるため、明示的なimportが必須とは限らない。
  単独実行でテーブル登録を確認するまでは残す。
- プロセス管理処理の149行目の和文コメントはインデント込み59文字でもRuffでは幅100と判定され、E501とW505の両方に該当した。
  一方、TLSテスト71〜72行と定期取得テスト224行の接続URLを含む行は99文字を超えても検出されなかった。
  W505でも空白で分かれない一続きの説明が検出されない場合がある。
  URL、和文、テストの期待文字列は元の値と読みやすさを人が確認する。

### 選択肢

| 方法 | 得られる効果 | 負担と制約 |
| --- | --- | --- |
| 見送り | 文字数の再集計と差分レビューを継続できる | 未定義名や空白の見落としを人が補う |
| ローカルで任意に利用 | 指摘0件の規則を日常の確認に使い、残り4規則は必要時に候補を探せる | 実行は開発者に委ねる。版・対象・手順の保守が必要 |
| CIに追加 | 対象PRに同じ規則を適用できる | 全規則の適用では既存の指摘で失敗する。限定した規則でも取得・版管理、実行条件と省略条件の検証が必要 |

## コードスタイルの再点検

テスト用URLの整理後（`dd2e794`）と書式の修正後に、[同じ方法](#対象と再確認の方法) でPythonファイル129件を集計した。

| 対象 | 修正前 | 修正後 |
| --- | ---: | ---: |
| 79文字超の全行 | 932 | 883 |
| うち99文字超 | 91 | 38 |
| うち実装で99文字超 | 5 | 0 |
| 72文字超のコメント・Docstring | 41 | 41 |

- 固定カテゴリの分類と初期投入では、例外の理由や引数、SQLの条件と更新値を分けた。
  テストでは実測値と期待値を別の行に置き、取得失敗の診断は空白と改行を含めて同じ値を保った。
- 80〜99文字でも入力と期待値を一緒に読める行や、分割すると参照先が追いにくくなる名前は残した。
  99文字を超える残りはテストと補助コードにある。
  URLや子プロセス用の埋め込みコード、テスト名は意味の区切りや識別子を保ち、点検対象外のテストデータや呼び出しは一律に折り返さなかった。
  説明文の長さは日本語の点検時にも確認する。
- TLSテストでは標準ライブラリとSQLAlchemyの間に空行を入れ、CLI出力テストの余分な空行を削除した。
  importの順序や公開名、失敗と検査終了を区別する例外名、未指定と空集合を区別する条件は維持した。
- 変更した9ファイルは位置情報を除いて構文木が一致した。
  手元で分類・保存・初期投入・TLS・取得失敗・一覧API・CLI出力の関連テストを比較し、検出したテスト名と順序も一致した。

## コメントとDocstringの再点検

書式を整えた後（`34c3fb9`）に、APIとscraperの実装56件、テストと補助コード69件から、構文木とトークンを使って説明を抽出した。
マイグレーション関連4件は変更対象から除いた。
[日本語の基準](python-quality.md#日本語で処理を説明するときの基準) に沿い、長い説明、処理の主体や対象が曖昧な表現、異常時の順序、英語と日本語が混在する箇所を優先して実装と照合した。

| 対象 | 判断と理由 |
| --- | --- |
| 定期取得と関連テスト | ロックの通知先は親プロセス、起動から回収までの役割はプロセス管理とした。待つ子がいない場合と、まだ回収できない場合を区別し、一時CA証明書の後始末と報告の順序を明記した。ロック保持処理は既に通知先が明確だったため維持した |
| 保存・再分類とDB統合テスト | トランザクションを取り消す主体と対象、重複で見送る記事、コミット前の件数を明確にした。実際のメソッドの呼び出しを検証する場合はメソッド名を残した |
| 一覧APIとエラー応答のテスト | ルーターで差し替える関数の説明をクラスにまとめ、各テストには入力条件と検証結果を残した。セッションを閉じる処理の呼び出しと、その成否を区別した |
| CLIと検証用の補助コード | 診断の送り手と出力先、競合と中断の対象、原本の照合値を指定する条件を明示した。コマンド名や診断の固定文言は維持した |
| HTTP取得・月別巡回と関連テスト | 要求の間隔を共有する範囲と、禁止された転送先には要求を送らないことを明記した。robots.txtの転送拒否は既に送信前の動作を説明していたため維持した |

18ファイルの変更前後で、Docstringの本文と位置情報を除いた構文木が一致した。
OpenAPIと、定期取得・記事取得と保存・固定カテゴリの初期投入と再分類・scraperの各CLIのヘルプも一致した。
129ファイルを再集計すると、79文字超は863行、うち99文字超は38行で、72文字を超えるコメントだけの行とDocstringはなかった。

## 技術文書の再点検

[コメントとDocstringの再点検](#コメントとdocstringの再点検) 後に、Pythonの実装とテストに関係する次の文書を照合した。

- [責務分割の計画](python-refactoring.md#13a-プロセス管理)、[品質向上計画](python-quality.md#2-例外処理と終了条件)、[進捗表](tasks.md)、[技術構成](tech-stack.md) では、プロセス管理の範囲と報告する関数を区別した。
  見出しと進捗表のリンクをそろえ、本書の過去の検索語・件数や当時の表現の引用は比較のために残した。
- [検証手順](testing.md#定期取得管理コマンドを検証する) と [定期取得の運用](scheduled-fetch.md#db権限と実行保護) は、ロック競合と中断の順序、終了コード、一時CA証明書の後始末と報告の関係を明確にした。
  [要件](requirements.md#25-定期取得) は自動実行と失敗の確認方法を定めており、処理の詳細は運用文書に委ねた。
- [分類設計](fixed-categories.md#分類方法) と [再分類の手順](data-operations.md#既存報道発表を固定カテゴリで再分類する) では、重複を見送る新規保存と全件を処理する再分類を区別し、ロールバックの対象と、コミットの成否を確認できない場合の注意点を明記した。
- [取得仕様](scraping-env-go-jp.md) では、要求の開始間隔を共有する範囲とrobots.txtの転送を拒否する条件を明記した。
  過去の取得で測定した時間や件数は当時の結果として維持した。

## Pythonの書き方とテストの独立性の横断確認

`9d88f15` からの変更と、API・scraperの実装、呼び出し元、テスト、補助コードを照合した。
処理順や副作用が重要な箇所では、明示的なループと標準ライブラリの使い分けが適切だった。
一方、実行結果や製品の定数を使って期待値を作るテストには、製品の誤変更に追従する箇所が残っていた。

| 判断 | 対象と理由 |
| --- | --- |
| 修正する | [全月保存](../packages/scraper/tests/test_snapshot_fetch.py) と [巡回](../packages/scraper/tests/test_env_press_crawl.py) では、テスト専用の一覧・月別URLを使った。取得の順序、戻り値の順序、許可するURLの集合をそれぞれ確認できる |
| 修正する | [HTTP要求](../packages/scraper/tests/test_env_press_fetch.py) と [CLI出力](../packages/scraper/tests/test_cli_output.py) では、User-Agent、転送拒否の理由、待機時間、ファイルの文字コードを製品の定義から独立させた |
| 修正する | [通常取得](../packages/scraper/tests/test_robots_fetch.py) と [巡回記録を残す取得](../packages/scraper/tests/test_cli_crawl_state.py) で、robots.txtの失敗時に標準エラー出力全体を照合する。詳細表示なしで余分な行やURLが出た場合も検出できる |
| 現状を維持する | [記事保存](../apps/api/src/press_watch_api/services/press_release_save.py) は全入力を検証した後、辞書の `setdefault` で最初の記事を残し、`batched` で分割する。検証を遅らせると後続の入力不備が判明する前に保存を始めてしまう |
| 現状を維持する | [月別巡回](../packages/scraper/src/press_watch_scraper/env_press.py) は空の月と既知の記事だけの月を区別する。`all` は空の入力でも真になるため、記事の有無を先に確認する |
| 現状を維持する | [プロセス管理](../apps/api/src/press_watch_api/commands/_job_supervisor.py) は子孫の回収、ロック解放要求、終了待ちの順序を明示する。[診断](../packages/scraper/src/press_watch_scraper/_failure_diagnostics.py) は原因の型と表示を許可する理由を順に確認し、例外の本文をそのまま出さない |
| 別途対応する | 月別リンクの重複除去は停止判定と巡回対象の選択で二度行う。一覧の再利用は選択関数の前提を変えるため、初出優先、同年月の順序、上限と停止理由を併せて検証する変更に分ける |
| 別途対応する | プロセス管理でシグナル設定後に `socketpair()` が失敗すると、同じPythonプロセスで後続処理を続けた場合にSIGINT・SIGTERMのハンドラーが元に戻っていない。初期化失敗時の復元は既存の動作を変えるため、別に扱う |

テストの修正後、Python 129ファイルで79文字を超える行は860行、99文字を超える行はテストと補助コードの38行だった。
72文字を超えるコメントだけの行とDocstringの行はなかった。
行長の例外や再公開する名前は個別に判断する必要があるため、Ruffは引き続き手元で任意に利用し、CIには追加しない。
開発手順と検証対象は変わらないためREADMEは維持し、[検証手順](testing.md#ciの実行範囲と必須チェック) で手元とCIのオプションの違いを明記した。
