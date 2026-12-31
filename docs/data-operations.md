# 取得・保存とデータの確認

手動取得、カテゴリ定義と再分類、保存済みデータの照合を扱います。
ローカル環境の起動は[ローカル開発手順](local-development.md)、定期取得と本番復旧は[運用文書](deployment.md#db運用と復旧)を参照してください。

## 一覧APIで固定カテゴリを絞り込む

APIが起動し、対象DBに既存の固定カテゴリmigrationが適用されていることを前提とします。
絞り込み結果を得るにはカテゴリ定義と分類結果が必要です。
カテゴリ未指定でも記事の所属を返すため、固定カテゴリの関連テーブルが必要です。
API要求は自動でmigration・seed・再分類を実行しません。
開発DB・Supabaseへの適用と実データの再分類は、この機能の実装検証には含めていません。

次の例は、大気または土壌に分類され、タイトルに「調査」を含む報道発表の1ページ目を取得します。

```bash
curl --get 'http://127.0.0.1:8000/press-releases' \
  --data-urlencode 'fixed_category=air' \
  --data-urlencode 'fixed_category=soil' \
  --data-urlencode 'q=調査' \
  --data-urlencode 'page=1' \
  --data-urlencode 'page_size=10'
```

`fixed_category`はslugで指定し、複数の場合は同名クエリを繰り返します。
カンマ区切りは受け付けません。
20指定まで、各値は100文字までで、上限は前後空白・空要素・重複の除去前に適用します。
前後空白を除去した空要素と重複は除外し、全要素が空ならカテゴリ絞り込みを行いません。
不正形式や上限超過は422、形式が正しい未定義slugは一致なしとして扱います。
詳しい入力契約は[REQ-013](requirements.md#req-013-検索絞り込みに対応したapiを提供すること)を参照してください。

カテゴリ未指定なら未分類も対象になります。
複数カテゴリに一致する報道発表も1件として数え、`pagination`は絞り込み後の総件数と総ページ数を返します。
カテゴリ定義が未投入なら指定ありの結果は0件ですが、テーブル未適用などのDB障害は既存の500・503応答になります。

各記事の`fixed_categories`は、保存済みの全所属を`display_order`昇順で返します。
検索で指定したカテゴリ以外の所属も含み、所属なしは`[]`です。
要素は`slug`・`name`だけで、数値ID・`display_order`・分類キーワードは公開しません。
既存の`title`・`source_url`・`published_at`・`source_categories`を維持し、取得元カテゴリが`null`の場合もそのまま返します。

次は、同梱の分類ルールを適用した場合に、応答の`items`に入る記事1件の例です。

```json
{"title":"大気・土壌の調査結果の公表","source_url":"https://example.test/press/1","published_at":"2026-01-01","source_categories":null,"fixed_categories":[{"slug":"air","name":"大気"},{"slug":"soil","name":"土壌"}]}
```

定義・所属が未登録でも、カテゴリ未指定の一覧とタイトル検索は利用でき、記事の所属は`[]`になります。
DB障害を空配列へ置き換えず、所属取得にも既存の500・503、Session終了・例外優先順位・秘匿診断を適用します。
API要求はCSV読込み・タイトル分類・DB更新を行いません。
この所属情報とN+1防止の確認は、合成データを使う[テスト専用PostgreSQL 17](testing.md#postgresql-17-db統合テストを実行する)で行っています。

## 一覧APIで公開日を絞り込む

APIが起動し、対象DBに既存migrationが適用されていることを前提とします。
次の例は、公開日が2026年1月2日から4日までの報道発表を、タイトルと固定カテゴリの条件と組み合わせて取得します。

```bash
curl --get 'http://127.0.0.1:8000/press-releases' \
  --data-urlencode 'published_from=2026-01-02' \
  --data-urlencode 'published_to=2026-01-04' \
  --data-urlencode 'q=調査' \
  --data-urlencode 'fixed_category=air' \
  --data-urlencode 'fixed_category=soil' \
  --data-urlencode 'page_size=10'
```

`published_from`・`published_to`は任意のクエリで、ASCIIの`YYYY-MM-DD`に完全一致する実在日を指定します。
保存済み原本の`published_at`へ照合し、両端の当日を含みます。
同じ日を両側へ指定するとその当日だけを対象にします。
下限だけならその日以降、上限だけならその日以前、両方未指定なら公開日を制限しません。
空文字列・前後空白・時刻付き・桁不足・実在しない日付は422です。
下限が上限より新しい場合も422となり、エラー位置は`["query", "published_to"]`です。
APIでは日付の入れ替えや今日・最古日の補完を行いません。
Webでは通常検索・URL復元・不正条件の修正時に日付を正規化します。
実装済みの期間選択と日付入力の仕様は[公開日の入力補助](frontend-ui.md#公開日の入力補助)を参照してください。

日付・タイトル・カテゴリの条件はANDで組み合わせ、カテゴリ間はORです。
件数と一覧へ同じ条件を適用し、絞り込み後に公開日・IDの降順でページを分割します。
0件・超過ページは200と空の`items`を返し、要求ページを保持します。
各記事の公開項目・全所属・表示順、照会上限とDB非更新、既存のエラー処理・Session管理を維持します。
詳しい契約は[公開日範囲検索](requirements.md#phase-6の公開日範囲検索)を参照してください。
日付境界の実DB確認は、合成データを使う[テスト専用PostgreSQL 17](testing.md#postgresql-17-db統合テストを実行する)で行っています。
開発DB・Supabase・実データ・常設の接続検証DBは、この検証には含めていません。

## 固定カテゴリの選択肢を取得する

APIが起動し、対象DBに既存の固定カテゴリmigrationが適用されていることを前提とします。
`GET /fixed-categories`は保存済み定義だけを取得し、分類キーワードや記事・分類結果は不要です。
API要求はCSV読込み・migration・seed・再分類・データ更新を行いません。

```bash
curl 'http://127.0.0.1:8000/fixed-categories'
```

応答は次の形式で、`items`を保存済みの`display_order`昇順で返します。
数値IDや分類キーワードは公開しません。

```json
{"items":[{"slug":"air","name":"大気","display_order":1}]}
```

定義が未登録ならHTTP 200と`{"items":[]}`を返し、CSVで補完しません。
テーブル未適用・権限不足・接続障害は正常0件へ置き換えず、既存の500・503応答を返します。
共通処理によるSession終了・例外優先順位・固定アプリ診断を使用し、想定外例外やDTO検証失敗は既定の500と`text/plain`を維持します。
詳しい契約は[REQ-014](requirements.md#req-014-固定カテゴリの選択肢を取得できること)と[共通エラー方針](requirements.md#一覧検索apiのエラー応答)を参照してください。

表示順・正常0件・1 SELECT・DB非更新の実DB確認は、合成データを使う[テスト専用PostgreSQL 17](testing.md#postgresql-17-db統合テストを実行する)で行っています。
開発DBへの固定カテゴリ適用・実データ再分類と画面確認は、[永続開発DBでの確認](#永続開発dbで実データを確認する)で完了しています。
Supabaseの適用状態は環境ごとに確認し、必要な変更は[DBの実行方針](db-migrations.md#実行方針)と[Supabaseへ進む条件](#supabaseへ進む条件)に従ってください。
定義0件でも既存APIの未絞り込み一覧・タイトル検索は利用できます。
Webは成功した一覧と条件を保持して「カテゴリ選択肢が未登録」と表示し、条件変更を止めて再取得を可能にします。

## 固定カテゴリの初期データを取り込む

[通常の開発環境](local-development.md#docker-compose-で全体を起動する)の `pw_compose` を使います。
開発DBに固定カテゴリ用migration `a51eab6808f3` が適用済みであることを確認します。
Supabaseへの適用は[専用の投入手順](supabase-data-import.md)を参照してください。

```bash
pw_compose exec api env PYTHONPATH=src uv run --locked --no-env-file python -m press_watch_api.commands.seed_fixed_categories
```

APIパッケージに同梱したカテゴリ定義CSVとキーワードCSVだけを使い、入力ファイルを指定する引数はありません。
`--help`はDBへ接続せずに表示できます。
CSV検証規約は`docs/fixed-categories.md`を参照してください。

初回投入では、stdoutへ次のJSONを出力します。

```json
{"categories_added": 10, "keywords_added": 57}
```

同一状態の再実行は両件数が0で成功し、同一定義の不足がある場合は不足分だけを追加します。
CSVにないカテゴリ・キーワードや、同一slugの表示名・表示順の相違がある場合は失敗し、既存データを上書き・削除しません。
報道発表の原本データと分類結果も変更しません。

終了コードは成功・ヘルプ表示が0、CSV・DB・入出力の実行失敗が1、引数不正が2です。
失敗時はstderrへ`operation`、`commit_succeeded`、固定の理由を出し、CSVの規約違反では固定ファイル名・行番号・列名も補足します。
引数不正も`operation=arguments`の固定形式で診断し、引数の値、CSVの入力値、DB例外の詳細、SQL、接続文字列は診断に含めません。
ヘルプの出力や引数エラーの診断で入出力に失敗した場合も、終了コード1を返します。

`commit_succeeded=true`で出力やSession終了処理が失敗した場合、DBへのcommitは済んでいます。
`commit_succeeded=false`はcommit成功を確認できていないという意味であり、commit中の通信失敗などでDBが未変更と断定するものではありません。
出力先や接続障害を解消した後に再実行して、同一状態または不足分の追加として確認できます。

不整合の診断が出た場合は、対象DBと同梱CSVの組合せを確認してください。
意図した分類ルールの変更はseedの再実行で上書きせず、CSV変更・DB更新・再分類を扱う別の保守作業とします。
seedは単独で実行し、同時実行による制約エラーでは先行処理の完了後に再実行してください。

## 既存報道発表を固定カテゴリで再分類する

[通常の開発環境](local-development.md#docker-compose-で全体を起動する)の `pw_compose` を使います。
開発DBに固定カテゴリ用migrationが適用済みで、カテゴリ・キーワードが同梱CSVと完全に一致することを確認します。
対象DBへの新規保存・別の再分類・原本や定義を変更する処理を止めます。
CLIはそれらの処理との競合を検出しないため、運用側で実行時間を分けます。
Supabaseへの適用は[専用の投入手順](supabase-data-import.md)を参照してください。

```bash
pw_compose exec api env PYTHONPATH=src uv run --locked --no-env-file python -m press_watch_api.commands.reclassify_fixed_categories
```

引数なしで、未分類を含む保存済み報道発表の全件を再分類します。
対象を限定する引数はなく、`-h`・`--help`だけを提供します。
ヘルプ・引数不正ではCSV読込やDB初期化を行いません。
CLIは`.env`読込、migration適用、自動seed、原本の再取得を行いません。

既存のタイトル分類を再利用し、原本を保持したまま分類結果だけを削除・再作成します。
対象0件でもルール検証を行い、定義が正しければすべての件数が0で成功します。
1,000件ずつ処理しますが、全件を一つのトランザクションにまとめ、最後に一度だけコミットします。
通常の新規保存で重複のため保存を見送った記事は再分類せず、既存の行を保ちます。

成功時はcommit後にstdoutへJSONを出力します。
次の例は、3件を判定し、2件が1カテゴリ以上に一致して、合計3組の分類結果になった場合です。

```json
{"processed_count": 3, "matched_count": 2, "classification_count": 3}
```

`processed_count`は判定した報道発表数、`matched_count`は1カテゴリ以上に一致した報道発表数、`classification_count`は置換後の報道発表・カテゴリの組数です。
いずれも変更前との比較件数ではなく、未一致の報道発表数は`processed_count - matched_count`です。

終了コードは成功・ヘルプが0、実行失敗・捕捉した中断が1、引数不正が2です。
ヘルプや引数診断の出力失敗も1になります。
stderrには`operation`、`commit_succeeded`、固定の理由を出し、引数値・原本・例外本文・SQL・パラメーター・接続文字列は含めません。

| 主な診断 | 対応 |
| --- | --- |
| `operation=arguments` | 引数を確認する。対象指定は提供しない |
| `operation=configure` | 対象DBの環境変数設定を確認する |
| `fixed category rules could not be loaded or verified` | 同梱CSVと対象DBの定義・seed状況を確認する。CLIは不足や相違を修正しない |
| `operation=reclassify` | DB接続・利用可能なスキーマなどを確認し、原因解消後に再実行する |
| `reason=operation interrupted` | 中断された処理段階とcommit成功の確認状況を確認する |
| `operation=output`・`operation=close` | 出力先・接続の問題を確認する。`commit_succeeded=true`なら変更は確定済み |

CLIは取得・判定・削除・INSERTの失敗や通常実行中の `KeyboardInterrupt` を捕捉し、決められた形式でエラーを報告します。
セッションを作成済みで、コミットの成功を確認できていない場合は、先に処理した分も含めて全体のロールバックを試みます。
ロールバックの成否にかかわらず、作成したセッションを閉じようとします。
終了処理にも失敗した場合は、元のエラーと併せて報告します。
OSによる強制終了など、CLIが捕捉できない場合はロールバックを呼び出せるとは限りません。

`commit_succeeded=true` はコミットの成功を確認したことを示します。
その後に結果の出力やセッションの終了に失敗してもロールバックしません。
`commit_succeeded=false` はコミットの成功を確認できていないことを示します。
コミット中に通信が途切れたり処理が中断されたりした場合は、DBに変更が反映されている可能性があります。
原因を解消して再実行すると、途中位置から再開せず、全件を最初から処理します。
同じ原本・ルールなら結果の集合と件数は同じになりますが、DELETE・INSERTは毎回行います。

## scraper を単体で起動する

依存を取得する前に[ホストのuv](local-development.md#ホストでの依存取得と実サイトへの接続)を確認します。
実サイトに接続する場合は同じ手順でscraperのPythonが信頼する認証局も確認します。

実HTTP取得では、対象originの`/robots.txt`を同じUser-Agentで先に取得し、通常取得・月別巡回・再開・ページのredirect先それぞれの禁止を送信前に確認します。
robots要求も既存の3秒以上の要求間隔制御を通し、同じ実行内ではオリジンと検査条件が一致する場合に解析結果を再利用します。
単一の`User-agent: *`グループと通常の`Disallow`によるパス前方一致に対応します。
空行・コメント・空の`Disallow`はほかの禁止ルールを取り消さず、正常な空本文・コメントのみの本文は制限なしとします。
`Sitemap`は判定に使用しません。
既定の公式一覧で`--all-archive-months`と`--crawl-state-dir`を併用すると、`Crawl-delay`・`Request-rate`があれば停止し、同一オリジンの転送も拒否します。
この全月保存では、robots.txtの部分応答や本文長の矛盾などを検出した場合も一覧を要求しません。
切断と区別するため、空のrobots.txtは`Content-Length`で0バイトと明示されている場合だけ受け付けます。
定期取得を含むほかのモードでは従来どおり`Crawl-delay`・`Request-rate`を判定に使用せず、要求間隔は3秒以上を維持します。
`Allow`、複数グループ、ワイルドカード・終端記号、不正な行、その他の未対応形式は確認不能として停止します。
取得対象のパスが`//`で始まる場合も、判定の対応範囲外として送信前に停止します。
robots応答はHTTP 200・`text/plain`・UTF-8（先頭BOM可）・512 KiB以下を受理し、本文不足が判明した場合も停止します。
404を含むHTTPエラー、通信失敗、robots自体のredirectも停止条件です。
失敗時は対象ページを取得せず、成功JSONを出力せず、stderrの`RobotsCheckError`と終了コード1で確認します。
保存済み巡回HTMLの再利用と`--from-file`ではrobotsを含め通信せず、再開後に実HTTP取得が必要になった時点で新しいrobotsを取得します。
記事取得・保存コマンドもscraperの失敗を伝達し、保存処理へ進みません。

scraper の単体動作を確認します。保存済みHTMLを使うと、実HTTP取得をせずにJSON出力を確認できます。

```bash
(
  set -e
  cd packages/scraper
  uv sync --locked
  PYTHONPATH=src uv run --locked --no-env-file python -m press_watch_scraper --from-file tests/fixtures/env_press_index_sample.html
)
```

JSONをファイルに残す場合は、実行ごとに所有者専用の一時ディレクトリを作成します。
サンプルを解析し、そのディレクトリへ保存します。

```bash
(
  set -e
  umask 077
  pw_sample_dir=$(mktemp -d "${TMPDIR:-/tmp}/presswatch-sample.XXXXXX")
  cd packages/scraper
  PYTHONPATH=src uv run --locked --no-env-file python -m press_watch_scraper \
    --from-file tests/fixtures/env_press_index_sample.html \
    --output "$pw_sample_dir/env_press_sample.json"
  printf 'JSONの保存先 %s\n' "$pw_sample_dir/env_press_sample.json"
)
```

### 全月取得と再開

新規取得・再開のどちらも、[実サイトへの接続条件](local-development.md#ホストでの依存取得と実サイトへの接続)を満たす環境で実行します。
実HTTPで全月別アーカイブを巡回する前に、[環境省の利用条件とrobots.txt](scraping-env-go-jp.md#対象)、参照先の規約と[送信先の制限](scraping-env-go-jp.md#巡回対象ページ)を確認します。
取得可否が不明な場合や、アクセス制限・取得失敗が発生した場合は停止し、自動で再試行しません。
要求間隔の制御はプロセスごとに独立しています。
月別363ページならrobots.txtと一覧を含む365要求で、最終要求開始まで最短でも18分12秒かかります。
[本番の予定](scheduled-fetch.md#現在の構成)と他の手動取得を確認し、起動の遅れや応答時間を見込んでも重なるおそれのない時間帯を選びます。
秘密ファイルや既存の認証設定を読まないよう、必要なソースとロックファイルで環境を分け、専用のホームとキャッシュを使います。
以下の例は依存関係を事前に準備し、必要な環境変数だけを引き継いだシェルで実行します。
直接接続できることを確認し、`no_proxy='*'`と`NETRC=/dev/null`を設定してプロキシや既存の認証情報を使わないようにします。
`--crawl-state-dir` はローカルで行う初回全件取得の途中保存と手動再開専用です。
本番環境へ配置せず、定期差分取得、実行履歴、再試行管理には使用しません。
保存期間に合う、リポジトリと開発コンテナのマウント範囲外の非公開ディレクトリを用意し、その中に実行ごとの作業領域を作ります。
途中保存のstateと最終JSONは同じ作業領域の別項目に置きます。

```bash
PW_CRAWL_PARENT="/absolute/private/presswatch-snapshots"
PW_CRAWL_DIR=$(umask 077; mktemp -d "${PW_CRAWL_PARENT:?}/env-press.XXXXXX") &&
  printf '取得・再開用の作業領域 %s\n' "$PW_CRAWL_DIR"
```

作成が成功してから取得を始めます。
開始・再開のたびに日時と実行条件をstate外に記録し、コマンドの終了コードも控えます。
再開・削除では表示された同じ作業領域を使い、シェルを開き直した場合は `PW_CRAWL_DIR` にその絶対パスを設定します。
最終JSONが既にある場合は内容と処理結果を確認し、ファイルを保全してから再実行の要否を判断します。

```bash
(
  set -e
  umask 077
  cd packages/scraper
  test ! -e "${PW_CRAWL_DIR:?}/env_press_all.json" && test ! -L "$PW_CRAWL_DIR/env_press_all.json" || exit 1
  PYTHONPATH=src \
  uv run --locked --no-env-file python -m press_watch_scraper \
    --all-archive-months \
    --crawl-state-dir "${PW_CRAWL_DIR:?}/state" \
    --verbose \
    --no-stdout-json \
    --output "${PW_CRAWL_DIR:?}/env_press_all.json"
  uv run --locked --no-env-file python -m json.tool "${PW_CRAWL_DIR:?}/env_press_all.json" >/dev/null
)
```

中断・解析失敗・出力失敗時はstateと既存の出力を保全します。
原因と取得条件、保存済みページの鮮度を確認し、再利用できる場合だけ同じ巡回条件とstateディレクトリを指定して再開します。
取得失敗ページは再取得し、解析失敗ページは保存済みHTMLから再解析します。
保存済みHTMLからは元の通信の完了を再検査できないため、転送の中断が疑われるページはそのまま再利用せず、取得条件と追加のアクセスを確認します。
全月保存の取得失敗時は、[診断理由](scraping-env-go-jp.md#全月保存時の取得失敗理由)を標準エラー出力とmanifestの`failure.reason`で確認します。
アクセス制限が原因の場合は、制限の解除と取得可否を確認できるまで再開しません。
完了済みのstateでも`--resume`はmanifestの`completed_at`を更新します。
再開・削除の前に元の値をstate外に控え、初回完了時とページ再取得時はそれぞれの取得期間と完了日時を残します。
保存HTMLだけでJSONを再生成した場合は、元の取得完了日時を維持し、再生成日時を別に記録します。
日時はタイムゾーン付きISO 8601で記録し、再開ごとに未使用の出力名を選びます。

```bash
(
  set -e
  umask 077
  cd packages/scraper
  output="${PW_CRAWL_DIR:?}/env_press_resumed.json"
  test ! -e "$output" && test ! -L "$output" || exit 1
  PYTHONPATH=src \
  uv run --locked --no-env-file python -m press_watch_scraper \
    --all-archive-months \
    --crawl-state-dir "${PW_CRAWL_DIR:?}/state" \
    --resume \
    --verbose \
    --no-stdout-json \
    --output "$output"
)
```

保存HTMLの欠損、サイズ不一致、SHA-256不一致、保存途中の状態は、通常の再開では拒否します。
対象ページを実HTTPで取得し直すことを確認した場合だけ、`--refetch-invalid-pages`を`--resume`と併用します。

```bash
(
  set -e
  umask 077
  cd packages/scraper
  output="${PW_CRAWL_DIR:?}/env_press_refetched.json"
  test ! -e "$output" && test ! -L "$output" || exit 1
  PYTHONPATH=src \
  uv run --locked --no-env-file python -m press_watch_scraper \
    --all-archive-months \
    --crawl-state-dir "${PW_CRAWL_DIR:?}/state" \
    --resume \
    --refetch-invalid-pages \
    --verbose \
    --no-stdout-json \
    --output "$output"
)
```

### 全月取得後の照合

取得コマンドの正常終了を確認し、保存済みHTML・manifest・最終JSONを読み直します。
照合のためのHTTP要求は送りません。

1. 各HTMLのサイズとSHA-256をmanifestと照合します。
   一覧の「月別一覧」「過去の月別一覧」の各見出しから、リンク用クラスや`aria-label`を使わず、すべてのリンクを拾います。
   行の年と表示月を確認し、元URLで解決した年月とURLの組を重複も含めて`archive_month_links`と照合します。
   リンクのない月は数えず、形式の異なるリンクや途中の抜けを調べます。
2. URLの重複を除いた月が1件以上あり、manifestの月別対象と`fetched_page_urls`に過不足・重複がなく、一覧を含む全ページが`parsed`であることを確認します。
   manifestが`complete`で、manifestとJSON双方の`stop_reason`が`archive_month_links_exhausted`であることを確認します。
3. 全月のHTMLを元の月別URLで再解析し、重複除外前の件数・公開年月・URLを月ごとに調べます。
   別途、Python標準の`html.parser`で一覧本文の全リンクを拾い、表題とリンク先から確認した月別表や付属機関の案内を除きます。
   日付の形式や記事リンク用クラスを候補の条件にせず、各月の元URLで解決したURLの出現回数、見出しの日付、タイトルを通常の抽出結果と照合します。
   1日分の見出し変更や重複に隠れた1件の欠落も調べられるよう、0件、年月違い、重複、リンクや日付の不備は元のHTMLに戻って判断します。
4. 月別候補数と記事件数が各配列の長さに一致し、記事が1件以上あり、全月のURL集合が重複のない`items`のURL集合と一致することを確認します。
   対象月・公開日・件数を過去の実績と比較します。
   取得完了日時、再生成の有無と日時、保存先、件数とSHA-256を原本とともに非公開で後続検証まで保全します。

欠落がある場合、差を説明できない場合や取得完了日時を特定できない場合は、stateを残して完了を保留します。
照合と日時の記録を終え、後続検証でHTMLを再利用しないことを確認してから、完了stateを削除します。
cleanupは、有効な`complete` manifestと管理対象ファイルだけを持つstateに限定し、未完了、破損、symlink、管理外ファイルを検出した場合は何も削除しません。

```bash
(
  set -e
  cd packages/scraper
  PYTHONPATH=src \
  uv run --locked --no-env-file python -m press_watch_scraper \
    --cleanup-crawl-state "${PW_CRAWL_DIR:?}/state"
)
```

巡回中は解析成功ページを含むHTMLを`pages/`に保持し、manifestへ月別対象の確定状態、取得、保存、解析の状態とUTC日時を記録します。
HTMLとmanifestは原子的に置換し、stateディレクトリを`0700`、ファイルを`0600`で作成します。
stateには取得した公開ページ本文とURLが含まれるため、Git管理外のローカル一時データとして扱います。
SHA-256は偶発的な破損検出に使い、改ざんを証明する電子署名としては扱いません。

### 進捗と件数指定の確認

取得中の要求番号、開始からの経過秒、待機の残り秒数、月別ページの年月・ページ番号・対象件数、巡回状態に記録したページIDをターミナルで確認したい場合は、`--verbose` を指定します。
進捗は実行中に stderr へ出力し、stdout のJSONとは分けて扱います。
JSONをstdoutへ出さず、進捗を見ながら保存する場合は、`--no-stdout-json` と `--output` を併用します。
件数を限定して実HTTPで確認する場合も、実行ごとに新しい出力先を作ります。

```bash
(
  set -e
  umask 077
  pw_sample_dir=$(mktemp -d "${TMPDIR:-/tmp}/presswatch-sample.XXXXXX")
  cd packages/scraper
  PYTHONPATH=src uv run --locked --no-env-file python -m press_watch_scraper \
    --archive-month-limit 2 --verbose --no-stdout-json \
    --output "$pw_sample_dir/env_press_sample.json"
  printf 'JSONの保存先 %s\n' "$pw_sample_dir/env_press_sample.json"
)
```

`--output` は開発・検証用の補助機能として扱い、差分保存や履歴管理は行いません。
取得件数、重複URLの有無、カテゴリ、`stop_reason` などを後から確認するためのスナップショット用途に限定します。
親ディレクトリは自動作成しないため、任意の保存先を使う場合は先に `mkdir -p /path/to/dir` でディレクトリを作成してください。
存在しないディレクトリを指定した場合は、取得前にエラーとして終了します。
取得またはJSON生成に失敗した場合はファイルを書き出さず、既存ファイルも変更しません。
ファイルは出力先へ直接書き込むため、ファイル書き込み中の失敗に対する原子的な更新は保証しません。
ファイル書き込み後にstdoutへの出力だけが失敗した場合は、完成したスナップショットを残したまま、stderrと終了コード `1` でstdoutの出力失敗を伝えます。

実HTTPで環境省の報道発表一覧を取得する場合は、`--from-file` を外します。月別ページを巡回する場合は、意図しない大量取得を避けるため `--archive-month-limit N` または `--all-archive-months` を明示します。

Docker Compose の通常起動には scraper はまだ含めていません。

## 永続開発DBで実データを確認する

合成データ専用DB`presswatch_api_validation`とは分けて、保存済みの実データを通常の永続開発DBで確認します。
開発DBが空でも、ローカルに保存したスナップショットがないとは限りません。
実サイトからの再取得は、この準備・分類・表示確認に必要ありません。

### 対象と元データ

| 項目 | 確認した対象 |
| --- | --- |
| 対象コード | `8ec3a23c0e97877ed49a3023fbcc37e8732d13a5` |
| 開発DB | `127.0.0.1:5432`、DB・ユーザー`presswatch`、schema`public` |
| Docker | context`desktop-linux`、project`press-watch`、service`db`、コンテナ`press-watch-db-1` |
| PostgreSQL | 17.10 |
| 永続化先 | `press-watch_postgres17_data`を`/var/lib/postgresql/data`へマウント |
| 保存済みJSON | 初回取得の `env_press_all.json`（Git管理外） |
| JSON SHA-256 | `742ec50a03c4b69e8fc88fccd8a95856a94a18d895717c9a6834bcae144d3939` |
| 件数・公開日 | 34,421件、URL重複なし、1996-11-01〜2026-08-28 |
| 共通の取得日時 | `2026-08-29T13:45:27.408274Z` |

このJSONは原本として変更せず、同じ元データを使うSupabaseの準備にも用います。
取得元カテゴリが空の2,678件は既存DTOの契約に従ってNULLへ変換し、固定カテゴリとは別に保持します。
環境間では`source_url`をキーに、タイトル・公開日・取得元カテゴリ・取得日時を照合します。
ID・作成日時・更新日時は環境間で一致を要求せず、各DBへの投入後は全8列を基準として分類前後の保持を確認します。

### 投入・適用の手順と実施結果

1. 必要な資格情報だけを非表示で読み込み、接続先・Docker contextの接続先・コンテナID・永続ボリュームを照合します。
   開発DBは旧revision`9f2c7a4e1d63`・原本0件・カテゴリ3テーブルなしであることを確認しました。
   自動取得・保存処理を起動せず、他のトランザクションと書込みロックがないことを確認して対象を固定します。
   現況が異なれば、投入や再分類を実行せず計画を見直します。
2. PostgreSQL 17の`pg_dump --format=custom`で、投入前のDB全体をバックアップします。
   ファイルを新規作成し、既存バックアップを上書きしません。
   TOC、原本テーブル・連番の収録、`pg_restore --exit-on-error --file=/dev/null`による全体読取りを確認します。
3. 既存の`load_validated_snapshot`で件数・ハッシュ・URL・必須項目を検証し、`to_press_release_creates`でDTOへ変換します。
   旧schemaではカテゴリを必要とする通常の保存serviceを使わず、既存の原本用`create_press_releases` repositoryへ最大1,000件ずつ渡します。
   全34,421件を一つのトランザクションと対象テーブルのロック内で投入し、保存件数・全原本項目の一致を確認してからcommitします。
   既存URLの置換、削除、連番のリセットは行いません。
   実績は保存34,421件・skip0件で、commit後に別の読み取り専用接続でも照合しました。
4. 投入後の原本全8列と連番状態を基準として保存し、カテゴリ適用前のDB全体をもう一度バックアップします。
   一時統合テスト用の`run_real_snapshot`は、tmpfs専用DBを使うため、この永続開発DBの投入には実行しません。
5. 同じ接続先を再確認して、既存のAlembicを`a51eab6808f3`まで適用し、既存の`seed_fixed_categories`、`reclassify_fixed_categories`の順に実行します。
   起動方法とコマンドの契約は、[固定カテゴリの初期データを取り込む](#固定カテゴリの初期データを取り込む)と[既存報道発表を固定カテゴリで再分類する](#既存報道発表を固定カテゴリで再分類する)を参照してください。
   migration後と再分類後に、原本全8列が投入直後の基準から変わっていないことを確認しました。
6. APIをDBセッションの既定が読み取り専用となる設定で`127.0.0.1:8002`へ起動し、秘密ファイルを含めない一時Webを`127.0.0.1:3109`へ起動します。
   WebにはローカルAPIのURLを設定し、DB資格情報は渡しません。
   再実行時の本番Webには、[手動確認手順](testing.md#専用実apiで本人の画面操作を確認する)と同じダミー資格情報を設定します。
   通常のWeb起動で既存の秘密設定を意図せず読み込まないよう、今回の確認には必要なソースと固定lockfileだけを複製した環境を使いました。
7. 今回起動したAPI・Webだけを停止した後、同じコンテナ・同じ永続ボリュームのDBを再起動します。
   再起動後にrevision・業務4テーブルの全列・全所属・連番状態を比較し、API・Webを再開して確認します。
   `docker restart`での保持を確認済みであり、DB再作成・ボリューム削除による確認は行っていません。

当時の一時実行手順と照合結果は、非公開の実施記録に保存しました。
この実行手順は今回の状態に固定した一回限りのもので、通常運用の汎用importコマンドではありません。
再投入前には、対象の現況・承認範囲・元データ・バックアップを改めて確認してください。
途中の一時手順で結果のJSON化に失敗した際は、原本のINSERT全体がrollbackされて0件であることを確認しました。
連番の消費はrollbackされないためIDには欠番がありますが、連番を戻さず、URLと全列の一致で検証しています。

### 原本・分類・表示の確認結果

カテゴリ3テーブルの列・主キー・一意制約・CHECK制約・外部キーの削除規則と索引、および原本URLの一意制約・公開日索引は既存migrationと一致しました。
固定カテゴリ10件・キーワード57件は既存CSVと完全一致しました。
全34,421タイトルについてNFKC正規化・casefold・部分一致で所属を別計算し、DBの全所属と一致することを確認しました。

| 集計 | 件数 |
| --- | ---: |
| 原本 | 34,421 |
| 分類あり | 5,480 |
| 未分類 | 28,941 |
| 複数カテゴリ所属 | 529 |
| 所属の総数 | 6,184 |
| 大気 | 1,004 |
| 土壌 | 823 |
| 水道 | 27 |
| 環境水 | 575 |
| 排水 | 207 |
| 臭気 | 95 |
| 騒音 | 332 |
| 振動 | 201 |
| 共通 | 383 |
| その他 | 2,537 |

未分類はタイトルと57キーワードが一致しない記事であり、件数が多いことだけを根拠に分類ルールを変更しません。
例えば「中央環境審議会第25回大気・騒音振動部会及び第20回水環境・土壌農薬部会の合同開催について」は、大気・土壌・騒音・振動の複数所属であることを画面でも確認しました。
原本全8列の正規化JSONのSHA-256は`7f693291d4f00cbb51febd4147aa66f609fe34383284a9dd56fc61b88198d531`で、カテゴリ適用・画面確認・DB再起動後も一致しました。

APIでは再起動前後にそれぞれ29項目を確認しました。
一覧の先頭・2ページ目・最終689ページ目の21件・範囲外0件、キーワード、`%`・`_`の文字検索、検索0件、10カテゴリ個別・複数選択のOR、未定義カテゴリ、日付の上下限・同日・組合せ、不正日付と逆順の422を照合しました。
返却記事の全項目・全カテゴリと並び順をDBの基準データから計算した期待値に照合しています。

実Web画面では、全34,421件・未分類表示、タイトル・公開日・リンク先・複数所属ラベル、大気1,004件、airまたはsoilの1,801件、`土壌`検索823件を確認しました。
`土壌`検索・airまたはsoil・2020-01-01〜2026-08-28の組合せは215件で、全カテゴリ選択は分類ありの5,480件、カテゴリ全解除は34,421件です。
検索条件のリセット、ページ切替、最終ページ、検索0件と全条件解除、DB再起動後の再読込みと絞り込みも確認しました。
自動操作とは別に、利用者による画面操作の確認も完了し、問題なしとの確認を得ました。
既存の実API画面テスト3件は合成データ専用DBを前提とする後続のmain統合タスクに残し、今回の実データ確認と混同しません。
一時Webは固定lockfileで依存を再現し、production buildとTypeScript検査が成功しました。
Docs全差分のセルフレビュー、参照先・コードフェンス・入力失敗時の非表示処理・既存チェック項目の保持と後続タスクの追加、`git diff --check`を確認し、重大な問題は見当たりません。
製品コード・テスト・CSV・依存定義は変更していないため、製品全テストを形式的に追加実行していません。

### バックアップ・復旧・終了

投入前の`00-before-import.dump`と、投入済み・カテゴリ未適用の`01-originals-before-categories.dump`を当時の非公開の作業領域に保存しました。
保存場所は非公開の実施記録で確認します。
それぞれの件数・revision・SHA-256・サイズ・全体読取り結果は隣接する`.dump.json`と基準JSONで確認できます。
実行ディレクトリは所有者のみがアクセスでき、DBバックアップと基準JSONは所有者のみが読み書きできる権限で保存しています。
バックアップは全体読取りを確認済みですが、実DBへの復元テストは行っていません。
同じディスク上のローカルバックアップであり、ディスク自体の故障への備えとは区別します。

失敗時は後続の書込みを止め、読み取り専用で実際のcommit状態・原本全8列・revision・所属を確認します。
投入中のrollbackで原本が0件なら、連番を戻さず原因を直して再計画します。
投入がcommit済みなら自動で再投入せず、その状態とカテゴリ適用前バックアップを保持します。
migration・seed・再分類の各CLIはそれぞれ別のトランザクションであり、途中まで成功していればDB全体が自動で投入前へ戻るとは扱いません。
復旧が必要な場合は今回起動したAPI・Webを止め、復旧先とバックアップを指定して、別承認後に隔離した復元先で原本・revision・連番を確認し、元DBへの切替方法を決めます。
`down -v`、ボリューム削除、DB再作成、DROP・TRUNCATE、全体復元、downgrade、所属削除、連番リセットは自動実行しません。
確認時点より後のデータがあるDBを、古いバックアップで上書きしません。

利用者の画面確認終了後、今回所有するAPI・Webだけを停止し、8002・3109番の待受けがないことを確認しました。
開発DBはhealthyで起動したまま、実データ・バックアップ・永続ボリュームを保持しています。
停止後の読み取り専用照合でも、原本34,421件・定義・全所属・連番状態が基準と一致しました。
このローカル検証の完了を、Supabaseへの実データ投入・分類の完了とは扱いません。

### Supabaseへ進む条件

Supabaseへの保存済み実データの投入・分類は、記事0件とカテゴリ定義を使う限定配置とは別タスクで扱います。
永続開発DBでの検証や限定配置の疎通確認だけでは、Supabaseでの実データ検証を完了としません。
保存済み原本の準備・診断・バックアップ・隔離復元・投入・検証・停止と段階別承認は、[Supabaseへの保存済み実データ投入](supabase-data-import.md)に従います。
実行前に対象DBのバージョンと使用するPostgreSQLクライアントの互換性を確認します。
利用可能なツールを確認し、追加取得・ビルド・配置が必要な場合だけ、配布物・依存先・既存環境への影響を確認して準備します。
バックアップ取得後の変更有無と復旧範囲を確認し、既存バックアップを再利用できるか、新たな取得が必要かを判断します。
この文書を実行承認として扱いません。

投入する原本はローカルで検証した保存済み集合を使い、Supabaseを初回の実データ検証先にはしません。

限定配置は記事0件とカテゴリ定義で先に検証します。
このためのmigration・seed・API専用ロールの作成も、現況確認と直前バックアップの後、別承認で行います。
変更対象のロール属性・所属・設定・権限の前後と承認SQLを秘密情報なしで記録します。
通常の`pg_dump`にはロール定義・所属が含まれないため、復旧方法はこの記録とバックアップを基に決めます。
実データ適用時は、すでに適用したrevision・カテゴリ定義・権限・記事集合・連番を確認し、その時点の状態に合わせて手順を計画します。

- ツールの取得・ビルド・配置、一時手順の作成、読み取り専用の現況確認とバックアップ取得・検査を準備段階として具体化し、必要な承認を得ます。
  準備結果と制約を報告してから、DB更新と必要なAPI・Web利用の適用段階へ進みます。
  診断・バックアップ・適用・API検証は必要な接続情報だけを明示し、接続前に親の`DATABASE_URL`・`PG*`を除去した環境で実行します。
- ローカルの原本保持・分類・API・画面・再起動後の保持と利用者の確認がすべて成功してから、Supabaseへのデータ投入・migration・seed・再分類・必要な環境利用を具体化し、別承認を得ます。
- 承認後も、書込み処理を止めた直後かつ適用直前に接続先・revision・原本集合・所属・権限を再確認し、Supabase側のバックアップを先に取得・検査します。
- 対象原本がローカルで検証した集合と違う場合は、未検証のままSupabaseへ適用せず、ローカルへの準備・再検証の計画と必要な承認へ戻ります。
  件数だけでなく、URLをキーにタイトル・公開日・取得元カテゴリ・取得日時を比較します。
  過去の0件は投入前の状態であり、既存行が増えた場合に同じ空DB投入手順を流用しません。
- SupabaseのData APIはDirect connectionによるDB接続とは別の設定です。
  Data APIの無効化、`anon`・`authenticated`の原本SELECT権限がないこと、他の書込み権限・デフォルト権限・RLSの状態を確認します。
  所有者接続と`service_role`もRLSを回避できるため、RLSだけを安全性の根拠にしません。
  Data API・権限・RLSに変更が必要な場合は、対象と影響を示して別承認を得ます。

## Supabase PostgreSQL へ接続する

Supabase では、継続稼働する FastAPI と Alembic migration に使用できる Direct connection を採用します。
Direct connection は IPv6 を使用するため、接続元の環境が IPv6 で通信できることを事前に確認します。
接続方式の詳細は、[Supabase 公式の接続方法](https://supabase.com/docs/guides/database/connecting-to-postgres)を参照してください。

接続には Supabase ダッシュボードの Direct connection URI と DB パスワードを使用します。
実際の URI、パスワード、プロジェクト識別子は、この文書、コマンド履歴、ログへ記録しません。
URI とパスワードは非表示入力で現在のシェルだけへ読み込み、既存の `DATABASE_URL` へ変換します。
対象プロジェクトのダッシュボードからCAを取得し、絶対パスを`PGSSLROOTCERT`で指定して`sslmode=verify-full`で接続します。
証明書・ホスト名の検証に失敗した場合は原因を確認して停止します。
[SupabaseのSSL接続](https://supabase.com/docs/guides/platform/ssl-enforcement)を参照してください。

```zsh
cd apps/api
set +x
unset DATABASE_URL PGSSLROOTCERT

prepare_supabase_url() {
    local SUPABASE_CA_FILE SUPABASE_DIRECT_URI SUPABASE_DB_PASSWORD url_build_status
    read -r "SUPABASE_CA_FILE?対象プロジェクトのCAファイルの絶対パス: " || return 1
    [[ "$SUPABASE_CA_FILE" == /* && -f "$SUPABASE_CA_FILE" && -r "$SUPABASE_CA_FILE" ]] || return 1
    read -r -s "SUPABASE_DIRECT_URI?Direct connection URIを貼り付けてEnter: " || return 1
    echo
    read -r -s "SUPABASE_DB_PASSWORD?DBパスワードを貼り付けてEnter: " || return 1
    echo

    DATABASE_URL="$(
        SUPABASE_DIRECT_URI="$SUPABASE_DIRECT_URI" \
        SUPABASE_DB_PASSWORD="$SUPABASE_DB_PASSWORD" \
        .venv/bin/python -I -B - <<'PY'
import os
import re
import sys

try:
    from sqlalchemy.engine import URL, make_url

    direct_url = make_url(os.environ["SUPABASE_DIRECT_URI"].strip())
    password = os.environ["SUPABASE_DB_PASSWORD"]
    if not (
        direct_url.drivername in {"postgres", "postgresql"}
        and direct_url.username == "postgres"
        and re.fullmatch(r"db\.[a-z0-9-]+\.supabase\.co", direct_url.host or "")
        and direct_url.port == 5432
        and direct_url.database == "postgres"
        and dict(direct_url.query) in ({}, {"sslmode": "require"}, {"sslmode": "verify-full"})
        and password
    ):
        raise ValueError("invalid direct URI")
    database_url = URL.create(
        "postgresql+psycopg", username="postgres", password=password,
        host=direct_url.host, port=5432, database="postgres",
        query={"sslmode": "verify-full"},
    )
    print(database_url.render_as_string(hide_password=False))
except (Exception, KeyboardInterrupt):
    sys.exit(1)
PY
    )"
    url_build_status=$?
    if [ "$url_build_status" -ne 0 ] || [ -z "$DATABASE_URL" ]; then
        unset DATABASE_URL
        return 1
    fi
    export DATABASE_URL PGSSLROOTCERT="$SUPABASE_CA_FILE"
}

if prepare_supabase_url; then
    echo "DATABASE_URL_READY=true"
else
    unset DATABASE_URL PGSSLROOTCERT
    echo "DATABASE_URL_READY=false"
fi
unfunction prepare_supabase_url
```

この例はzsh用で、シェルのコマンド追跡表示を無効にしてから入力します。
事前にAPIの開発環境セットアップを済ませ、既存の`.venv`を直接使います。
この接続手順では依存の同期や`.env`ファイルの読取りを行いません。
入力を中断した場合やURI形式が不正な場合は、古い`DATABASE_URL`も残さず、接続を試しません。
URIの追加パラメータは単一の`sslmode=require`または`sslmode=verify-full`だけを受理し、どちらも出力は`verify-full`に固定します。
追加の接続先・CA・資格情報をURIのパラメータから引き継ぎません。
`DATABASE_URL_READY=true`を確認し、対象環境への読み取り専用接続が承認された範囲で次の確認を行います。

```bash
.venv/bin/python -I -B - <<'PY'
import os

engine = None
try:
    database_url = os.environ["DATABASE_URL"]
    ca_file = os.environ["PGSSLROOTCERT"]
    runtime_environment = {
        key: os.environ[key] for key in ("HOME", "PATH") if key in os.environ
    }
    os.environ.clear()
    os.environ.update(runtime_environment)

    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    readonly_url = make_url(database_url).update_query_dict({
        "sslmode": "verify-full",
        "sslrootcert": ca_file,
        "connect_timeout": "5",
        "options": "-c search_path=public -c default_transaction_read_only=on -c statement_timeout=15000 -c lock_timeout=2000",
    })
    engine = create_engine(readonly_url, hide_parameters=True)
    with engine.connect() as connection:
        result = connection.execute(text("""
            SELECT current_database() = 'postgres'
               AND current_user = 'postgres'
               AND current_schema() = 'public'
               AND current_setting('transaction_read_only') = 'on'
               AND (SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid())
        """)).scalar_one()
        connection.rollback()
    print("DATABASE_CONNECTION_OK=" + str(result is True).lower())
except (Exception, KeyboardInterrupt):
    print("DATABASE_CONNECTION_OK=false; details_hidden=true")
finally:
    if engine is not None:
        engine.dispose()
PY
```

`DATABASE_CONNECTION_OK=true`は、証明書とホスト名を検証した読み取り専用のTLS接続とDB・ユーザー・schemaの確認を表します。
診断では入力済みURLと明示したCAパスを保持した後、接続前に環境変数を`HOME`・`PATH`だけに絞り、CAパスは接続オプションで渡します。
親の`PGHOSTADDR`・`PGSERVICE`などによる接続先の変更や、別の`DATABASE_URL`の引継ぎを防ぎます。
プロジェクトの識別は、非表示入力したURIの接続先をダッシュボードの対象と別途照合します。
この確認で、元の`DATABASE_URL`をDB更新へ使う承認が得られるわけではありません。
エラー時は詳細な例外を出力せず、URI形式、パスワード、IPv6到達性を秘密情報なしで切り分けます。
Supabaseへのmigration適用は、[永続開発DBで実データを確認する](#永続開発dbで実データを確認する)の条件と別承認に従います。
バックアップ・Alembicも、接続先を再照合し、他の`PG*`を除去した環境に承認済みの接続情報とCAパスだけを渡します。
`pg_dump`には`PGSSLMODE=verify-full`と`PGSSLROOTCERT`を明示し、パスワードは非表示入力にします。
利用後は`unset DATABASE_URL PGSSLROOTCERT`で現在のシェルから接続情報を除きます。

## 手動で取得してDBへ保存する

手動で記事を取得して保存するときは、API 側の記事取得・保存コマンドを使います。
scraper CLI は DB 保存前の取得確認と JSON スナップショット出力の入口として維持し、記事取得・保存コマンドはその JSON 結果を API 側の保存 service へ渡します。

リポジトリルートで[通常の開発環境](local-development.md#docker-compose-で全体を起動する)を使います。
開発DBのコンテナ・永続ボリューム・migrationの適用状況を確認し、同じDBで[固定カテゴリのseed](#固定カテゴリの初期データを取り込む)を済ませます。
保存コマンドは、新規記事を保存する場合に、DBのカテゴリ定義・キーワードが同梱CSVと完全に一致することを確認します。

記事取得・保存コマンドはAPIとscraperの両方を使うため、ホスト側で実行します。
[ホストのuv](local-development.md#ホストでの依存取得と実サイトへの接続)を確認してから、各プロジェクトの依存をlockfileから準備します。

```bash
(cd apps/api && uv sync --locked)
(cd packages/scraper && uv sync --locked)
```

次の関数は、確認済みのComposeが公開する `127.0.0.1:5432` の開発DBに接続します。
`pw_fetch_local`は呼び出し元の`SSL_CERT_FILE`と`SSL_CERT_DIR`を引き継ぎません。
実サイトから取得する場合は、この2変数を外した状態でscraperのPythonが[接続条件](local-development.md#ホストでの依存取得と実サイトへの接続)を満たすことを確認します。
書込み前に、[保存済みデータの確認](#保存済みデータを確認する)に従いrevisionと既存記事を確認します。
入力するのは[ローカル開発手順](local-development.md#用意するファイル)で準備した開発DB用パスワードです。
接続URLは実行プロセス内で組み立て、ホストの `DATABASE_URL`、libpqの `PG*`、uvの環境ファイル指定は引き継ぎません。

```bash
pw_fetch_local() (
  target=$(pw_compose port db 5432) || exit 1
  if [ "$target" != '127.0.0.1:5432' ]; then
    printf '開発DBの公開先が一致しません。\n' >&2
    exit 1
  fi
  cd apps/api || exit 1
  env -i PATH="$PATH" HOME="$HOME" TMPDIR="${TMPDIR:-/tmp}" PYTHONPATH=src \
    /bin/bash --noprofile --norc -c '
      if [ ! -t 0 ]; then
        printf "対話ターミナルから実行してください。\n" >&2
        exit 1
      fi
      printf "ローカル開発DBのパスワード " >&2
      IFS= read -rs password || exit 1
      printf "\n" >&2
      case "$password" in
        ""|*[!a-zA-Z0-9._~-]*) printf "開発用パスワードの形式を確認してください。\n" >&2; exit 1 ;;
      esac
      export DATABASE_URL="postgresql+psycopg://presswatch:${password}@127.0.0.1:5432/presswatch?hostaddr=127.0.0.1"
      unset password
      exec .venv/bin/python -m press_watch_api.commands.fetch_and_save_env_press "$@"
    ' pw_fetch_local "$@"
)
```

合成記事で保存と画面の動作を確かめるときは[専用検証DB](testing.md#phase-6の接続検証用postgresql-17)を使用します。
3件のサンプルHTMLは[scraper単体の解析](#scraper-を単体で起動する)に使用します。

新規行だけをタイトルで分類し、原本と分類結果を同じトランザクションで保存します。
重複skipした既存行と分類結果は変更しません。
キーワードに一致しない新規行は固定カテゴリなしで保存します。
空入力・全件skipでは分類ルールを読み込まないため、ルールが未投入・不整合でも従来どおり成功します。

新規行がある場合のルール検証失敗は`exception=FixedCategoryClassificationError`で診断し、原本の追加も含めてrollbackを試みます。
`reason`の固定文言と対応は次のとおりです。

| reason | 確認する内容 |
| --- | --- |
| `fixed category definitions are not ready` | カテゴリまたはキーワードが未投入。対象DBのseed実行を確認する |
| `fixed category definitions do not match bundled CSV` | 定義の不足・余分・相違・参照不整合。DBと同梱CSVの組合せを確認する |
| `fixed category CSV could not be loaded` | 同梱CSVの読込・検証失敗。配布ファイルの配置と内容を確認する |

分類結果のINSERT失敗は、既存のDBエラー診断と同じ`reason=database operation failed`で出力します。
CSVの入力値・読込パス・元例外の詳細・SQL・接続文字列をこれらの診断に含めません。

DB設定を読み込めない場合は、scraperやDB Sessionを開始せず、`target=DATABASE_URL`、`exception=RuntimeError`、`reason=database configuration could not be loaded` としてstderrへ出力します。
元の設定エラーの詳細はstderrへ出力しません。
取得に失敗した場合は保存用DB Sessionを作成しません。
保存用DB Sessionを作成した後、commit前またはcommit中に例外が発生した場合はrollbackを試みます。
いずれも stderr に `error: target=... exception=... reason=...` の形式で出力し、終了コード `1` を返します。
DBへのcommit後に結果JSONの出力だけが失敗した場合は rollback できないため、DB保存済みであることをstderrに明示します。

報道発表URLや月別アーカイブURLが安全なHTTP(S) URLとして扱えない場合は、その項目だけを黙って除外せず、実行全体を失敗させます。
この場合は成功時のJSONを出力せず、DB保存も行いません。
CLIは、発表URLと月別リンクのどちらで失敗したかを固定の分類と理由で知らせます。
URL、タイトル、リンク属性、検証例外の本文はCLIの診断と巡回manifestの失敗記録に含めません。

scraper内部での主なURL検証理由は次のとおりです。

- `unsupported_scheme`: HTTPまたはHTTPS以外
- `credentials_not_allowed`: ユーザー名・パスワード部分（userinfo）を含むURL
- `non_ascii_character`: percent encodeされていない日本語などの非ASCII文字
- `unsafe_character`: 空白、制御文字、URLへ直接置けない記号
- `invalid_percent_escape`: `%ZZ` などの不正なpercent escape
- `invalid_host_or_port`: hostまたはportとして解釈できない形式
- `cross_origin`: 月別アーカイブが起点ページと異なるオリジン

実HTTPで直近の月別アーカイブを少数だけ取得して保存する場合は、意図しない大量取得を避けるため `--archive-month-limit N` を指定します。
robots.txtはscraperが実HTTP取得前に自動確認します。
利用条件は実行前に確認します。
1回のscraper CLI実行内では、起点、月別ページ、同一オリジンのredirect先を含むHTTP要求開始の間隔を3秒以上に制御します。

```bash
pw_fetch_local \
  --archive-month-limit 2 \
  --verbose
```

保存済み報道発表がないDBへの初回全件取得として、環境省の一覧ページから見つかるすべての月別アーカイブを取得して保存する場合は `--all-archive-months` を指定します。
実HTTPで多数のページを取得し、DBへ保存するため、事前に現在のrobots.txtと利用条件、DB接続先、migration適用状態を確認します。
API側の記事取得・保存コマンドは、scraper CLIのローカル巡回stateを使用せず、途中保存や再開には対応しません。
途中保存が必要な実データ早期検証では、先にscraper CLIの`--crawl-state-dir`を使用して最終JSONを作成し、このコマンドを直接実行しません。

```bash
pw_fetch_local \
  --all-archive-months \
  --verbose
```

`--all-archive-months` は月別アーカイブを巡回する実HTTP取得用の指定です。保存済みHTMLの単一ページ解析で使う `--from-file` や、取得する月別ページ数を制限する `--archive-month-limit` とは併用しません。保存済み報道発表がある場合は、後述する既知URLだけの月に到達すると全月を取得する前に停止します。

初回全件取得と再実行の結果は stdout のJSONで確認できます。
再実行時は、同じ `source_url` の報道発表がDBに重複登録されていないことを確認します。
取得・保存件数と停止理由の読み方は、次の差分取得例と共通です。

差分取得を想定して、保存済みデータがあるDBに対して月別アーカイブを少数だけ取得して保存する場合も、同じ記事取得・保存コマンドを使います。
このコマンドは、月別アーカイブ巡回時に、DB内の最新公開月を含む直近3か月の既存 `source_url` を取得済みURLとして scraper 側へ渡します。
基準はコマンド実行日ではなく、DBに保存された最新の `published_at` です。

```bash
pw_fetch_local \
  --archive-month-limit 6 \
  --verbose
```

既知URLとして取得する月数を変更する場合は、`--known-release-months` に1以上の整数を指定します。例えば、DB内の最新公開月を含む直近6か月を対象にする場合は次のように実行します。

```bash
pw_fetch_local \
  --archive-month-limit 12 \
  --known-release-months 6 \
  --verbose
```

月別ページから報道発表を1件以上取得し、全件の `source_url` が scraper に渡した既知URLに含まれる場合、その月で巡回を停止します。
この場合、stdout の実行結果 JSON では `stop_reason` が `duplicate_release_detected` になります。

```json
{
  "source_url": "https://www.env.go.jp/press/index.html",
  "fetched_count": 0,
  "saved_count": 0,
  "skipped_count": 0,
  "fetched_page_urls": [
    "https://www.env.go.jp/press/202605.html"
  ],
  "stop_reason": "duplicate_release_detected"
}
```

確認観点:

- `fetched_count`: scraper から API 側の保存処理へ渡された記事の件数
- `saved_count`: DB に新規保存した件数
- `skipped_count`: API 側保存 service で既存 `source_url` と重複して保存しなかった件数
- `fetched_page_urls`: 実際に巡回した月別ページURL。既知URLだけの月で止まった場合、その月のURLも含まれます
- `stop_reason`: `duplicate_release_detected` の場合は、上記の既知URLによる停止条件を満たしたことを示します

通常の差分取得では `source_url` の重複だけを確認し、保存済みレコードのタイトル、公開日、取得元カテゴリは更新しません。
過去データの内容変更を確認するメンテナンス用フルスキャンは、このコマンドの通常取得とは分け、MVP後の改善候補として扱います。

scraper が既知URLとして除外した記事は保存処理に届かないため、`skipped_count` に含まれません。
最初に巡回した月が既知URLだけなら、上の例のように `saved_count` と `skipped_count` はともに0件になります。

### 実行結果・進捗・永続ログの扱い

Phase 4 では、記事取得・保存コマンドの出力を次の3種類に分けて扱います。

- 実行結果: scraper CLI は、記事取得の正常終了時に、`--no-stdout-json` を指定した場合を除き、取得結果を機械可読なJSONとしてstdoutへ出力します。
  このJSONは取得結果のスナップショットであると同時に、API 側の記事取得・保存コマンドへ結果を渡すプロセス間インターフェースでもあるため、進捗やエラーメッセージを混ぜません。
  API 側の記事取得・保存コマンドは、DBへのcommit後に実行結果JSONをstdoutへ出力します。
- 進捗とエラーはstderrに出します。
  進捗は `--verbose` の指定時だけ、記事取得・保存コマンドと定期取得管理コマンドを経由する場合も実行中に表示します。
  CLIが組み立てる診断には固定の操作名・失敗理由・例外分類と、確認済みの年月・ページID・件数・HTTPステータスを使います。
  詳しい失敗理由は[スクレイパーの診断](scraping-env-go-jp.md#異常終了時の基本方針)を参照してください。
  scraperは専用のパイプで進捗とエラーを記事取得・保存コマンドに渡します。
  scraperが標準エラー出力に直接書いた内容は転送しません。
  記事取得・保存コマンドは起動時の標準エラー出力を診断用に確保し、それ以外の標準エラー出力を破棄します。
  定期取得管理コマンドは、DBのロックを保持する子プロセスの標準エラー出力も破棄します。
  定期取得管理コマンド自身の警告は継承したstderrへ出し、書込みは出力先の動作に従います。
  ライブラリが内部で処理した異常は、診断メッセージや終了コードに現れない場合があります。
  取得結果JSONとローカルの巡回データには、取得元や巡回に必要なURL・パスが含まれます。
  失敗時のmanifestには固定の例外分類と理由を記録し、旧形式の失敗メッセージは巡回再開時の再保存前に置き換えます。
- 永続的な実行ログ: Phase 4 では実装しません。
  Phase 7 では既存の `stdout`・`stderr` とデプロイ先のジョブ結果・ログを使って成功と失敗を確認します。
  実行ログテーブル、実行ごとの自動ログファイル、本格的な logging 設定はMVP後に必要性を判断します。

scraper CLI の `--output` は、成功時の取得結果を後から確認するための検証用JSONスナップショットです。追記、実行履歴、失敗記録を行わないため、永続的な実行ログとしては扱いません。

API 側の記事取得・保存コマンドは、処理の終了状態を次のように区別します。

- DBへのcommit、stdoutへの結果JSON出力、保存用Sessionのcloseがすべて成功した場合は、終了コード `0` を返します。
- DB設定の読み込み、取得、保存、またはcommitに失敗した場合は、成功時のJSONをstdoutへ出さず、stderrと終了コード `1` で失敗を伝えます。
  保存用Sessionを作成済みで、commitが完了していない場合は rollback を試みます。
- DBへのcommit後にstdoutへの結果JSON出力が失敗した場合は、DBへ保存済みであることを `database commit succeeded but result output failed` としてstderrへ出し、終了コード `1` を返します。
  この場合は rollback できず、再実行すると保存済みデータが重複としてskipされる可能性があります。
- 保存用Sessionのrollbackまたはcloseに失敗した場合は、元のエラーがあればその診断を残し、終了処理の失敗とcommit呼び出しの完了有無をstderrへ出して、終了コード `1` を返します。
  commitとJSON出力の成功後にcloseだけが失敗した場合も、DBへ保存済みでJSONは出力されていますが、終了コードは `1` です。
- API側の引数解析で誤りを検出した場合は、取得処理やDB処理を開始せず、stderrで案内して終了コード `2` を返します。
  負の `--archive-month-limit` や `--from-file` と正の `--archive-month-limit` の併用は、記事取得・保存コマンドを直接起動した場合は、子プロセスとして動くscraperが拒否します。
  定期取得管理コマンドは、これらの指定を子プロセスの起動前に拒否します。
- 起動後のscraperが非0で終了した場合は、API側では取得失敗として扱い、scraperの終了コードと受け取ったエラーメッセージを示して終了コード `1` を返します。
- ヘルプや引数エラーの出力に失敗した場合は `1` を返します。
  記事取得・保存コマンドと定期取得管理コマンドは、診断を非ブロッキングで書き込もうとします。
  複数のCLIが同じstderrを継承して並行に診断を出すと、書込みが待機したり、親プロセスのstderrが非ブロッキングのままになったりする場合があります。
  並行実行時は、stderrを実行ごとに別のパイプまたはファイルへ向けると、この競合を避けられます。
- 記事取得・保存コマンドがscraperの出力を読み取れない場合や進捗を転送できない場合は、保存へ進まず `1` を返します。
  診断を書き込める場合は、失敗した操作に応じて次の理由を表示します。
  - `scraper stdout read failed` は、取得結果を読み取れなかったことを示します。
  - `scraper diagnostic read failed` は、診断用パイプからメッセージを読み取れなかったことを示します。
  - `scraper progress output failed` は、受け取った進捗を出力先へ転送できなかったことを示します。

保存完了のメッセージが届かず、保存に成功したかどうかを判断できない場合は、再実行前にDBの保存状態を照合します。

保存用Sessionを作成した場合は、処理の成否やrollbackの失敗にかかわらずcloseを試みます。

実行ID、開始・終了時刻、所要時間、成功・失敗状態、失敗段階、履歴検索、保持期間は、MVP後に永続的な実行ログを検討する際に必要性を判断します。

定期実行は[定期取得ジョブ](scheduled-fetch.md)を参照してください。

## 保存済みデータを確認する

`press_releases` に保存された報道発表データは、Docker Compose の `db` サービスへ `psql` で接続して確認します。
[通常Composeの手順](local-development.md#docker-compose-で全体を起動する)で定義した `pw_compose` を使います。
`db` が起動済みであり、対象DBにAlembic migrationが適用済みであることを確認します。
この手順は保存済みデータの確認専用であり、データの追加・更新・削除は行いません。

```bash
pw_compose exec db psql -U presswatch -d presswatch
```

Alembic migrationが適用済みであることを確認します。
リポジトリの現在headは、固定カテゴリ3テーブルを追加する`a51eab6808f3`です。
永続開発DBには`a51eab6808f3`を適用済みであり、原本34,421件と固定カテゴリの検証を完了しています。
Supabaseの適用状態は、このSQLを対象DBへの読み取り専用接続で実行して確認します。
すでに適用済みのmigrationを再実行せず、変更が必要な場合は[Supabaseへ進む条件と別承認](#supabaseへ進む条件)に従います。
`version_num`が`9f2c7a4e1d63`の場合は固定カテゴリ3テーブルが未適用で、初版migrationの`31765401e166`の場合は公開日インデックスも未適用です。

```sql
select version_num
from alembic_version;
```

psql のメタコマンドで、テーブル定義、NULL 許容、制約を確認します。

```sql
\d+ press_releases
```

確認観点:

- `source_url` に `uq_press_releases_source_url` の一意制約があること
- `published_at` に `ix_press_releases_published_at` のインデックスがあること
- `source_categories` が `text[]` で、NULL 許容であること
- `fetched_at` / `created_at` / `updated_at` が `timestamp with time zone` であること

保存件数を確認します。

```sql
select count(*) as total_count
from press_releases;
```

`total_count` が `0` の場合は、まだ保存済みデータがない状態です。
その場合、以降の集計 SQL はすべて `0` 件を返し、直近保存データの確認 SQL は行を返しません。
手動取得・保存、初回全件取得、差分取得の基本手順は上記のコマンド例で確認できます。
定期実行は[定期取得ジョブ](scheduled-fetch.md)を参照してください。

`source_url` の重複がないことを確認します。`duplicated_source_url_count` が `0` であれば、保存済みデータ上の URL 重複はありません。

```sql
select count(*) as duplicated_source_url_count
from (
    select source_url
    from press_releases
    group by source_url
    having count(*) > 1
) duplicated;
```

`source_categories` の保存状況を確認します。過去ページではカテゴリが欠損する場合があるため、NULL 件数があること自体は異常ではありません。

```sql
select
    count(*) filter (where source_categories is null) as null_source_categories_count,
    count(*) filter (where source_categories is not null) as non_null_source_categories_count,
    count(*) filter (where source_categories = array[]::text[]) as empty_source_categories_count
from press_releases;
```

確認観点:

- `null_source_categories_count`: カテゴリ欠損として NULL 保存された件数
- `non_null_source_categories_count`: 取得元カテゴリが保存された件数
- `empty_source_categories_count`: 通常は `0` を期待する件数

保存時刻の入っていない行がないことと、保存・取得時刻の範囲を確認します。

```sql
select
    count(*) filter (where fetched_at is null) as null_fetched_at_count,
    count(*) filter (where created_at is null) as null_created_at_count,
    count(*) filter (where updated_at is null) as null_updated_at_count,
    min(fetched_at) as oldest_fetched_at,
    max(fetched_at) as newest_fetched_at,
    min(created_at) as oldest_created_at,
    max(created_at) as newest_created_at,
    min(updated_at) as oldest_updated_at,
    max(updated_at) as newest_updated_at
from press_releases;
```

確認観点:

- `null_fetched_at_count` / `null_created_at_count` / `null_updated_at_count` がすべて `0` であること
- `fetched_at` は環境省ページから取得した日時として入っていること
- `created_at` / `updated_at` は PressWatch 側で保存した日時として入っていること
- Phase 3 初期では既存行の自動更新を扱わないため、通常の初回保存行では `created_at` と `updated_at` が近い値になること

直近で保存されたデータのタイトル、公開日、URL、カテゴリ、時刻を確認します。

```sql
select
    id,
    title,
    published_at,
    source_url,
    source_categories,
    fetched_at,
    created_at,
    updated_at
from press_releases
order by created_at desc, id desc
limit 10;
```

確認観点:

- `title` が空ではなく、環境省の報道発表タイトルとして読めること
- `published_at` が報道発表の公開日として妥当であること
- `source_url` が環境省の詳細ページ URL であること
- `source_categories` は取得できた場合に配列、取得できなかった場合に NULL であること
- `fetched_at` / `created_at` / `updated_at` の時刻が保存タイミングと大きく矛盾しないこと

確認を終えたら `psql` を終了します。

```sql
\q
```
