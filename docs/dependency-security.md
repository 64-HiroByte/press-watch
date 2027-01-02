# 依存ライブラリのセキュリティ更新と監査手順の改善

## 目的と範囲

閲覧・検索、記事の取得・保存、開発・ビルドへの影響を調べ、対応が必要な脆弱性を解消する。
[公開前の判断](deployment.md#2026年12月25日の公開候補の判断) と [隔離環境での検証](testing.md#phase-8のセキュリティ更新の検証) では、主要な依存と更新候補を中心に確認した。
2026年12月27日の追加確認では12月24日以降にGitHub Advisory Databaseで更新されたnpm・pipの勧告を照合したが、過去の勧告を含めて全依存を照合した記録は残っていない。
古い勧告、開発用の間接依存、環境ごとの版の違いも継続して検出できるようにする。

[進捗表](tasks.md#phase-12-依存ライブラリのセキュリティ更新と監査手順の改善) では、計画準備、各グループ、統合、本番反映後の確認を区別する。
機能追加、一律の最新版への移行、DBスキーマの変更、公開範囲の拡大は対象外とする。

### 初回調査の基準

2027年1月1日（日本時間）の [main 1973480](https://github.com/64-HiroByte/press-watch/commit/19734809c3a6a06ffc5737fb963212ed52344993) を基準とする。
[付録の65件](#初回の勧告一覧) は別名と複数版の重複を除いた照合対象であり、本番で悪用できる件数や更新が必要なパッケージ数は別に判断する。

| 対象 | 初回に確認した勧告 | 集計方法 |
| --- | ---: | --- |
| Python | 9パッケージ26件 | OSVの25件と開発元で確認したFastAPIの1件 |
| pnpm管理下 | 17パッケージ39件 | pnpm本体1件、通常依存からたどれる2件、開発専用36件 |

本番の利用状況は配置記録とロックファイルから推定した部分があり、稼働中のコンテナ内の全パッケージは確認していない。
手元のNext.jsとcertifiの版のずれ2項目、ホストの証明書の信頼状態は65件と分けて追跡する。

### 一括承認での進め方

計画の基点は上記の `main` とし、専用ブランチ `phase-12/dependency-security` から計画用の `docs/dependency-security-plan` を分岐する。
以降も各作業ブランチは最新の専用ブランチから分岐し、作業PRは同じ専用ブランチへ向ける。
専用ブランチの初回pushは空ツリーとの差分が対象になるため、文書だけのPRとは [CIの実行範囲](testing.md#ciの実行範囲と必須チェック) が異なる。

グループごとに、対象と順序、外部照会・取得、変更、検証環境、レビュー、Git操作、記録の範囲を提示し、承認を得る。
[一括承認の手順](../.codex/skills/presswatch-autonomous-workflow-ja/SKILL.md) に沿い、そのチャットで明示された範囲では結果を報告しながら自律的に進める。
作業PRの統合・同期・整理まで含める場合は、CIの実行と省略、統合対象の先端、統合後の検証、削除対象と条件も先に示す。
計画の文書化と各グループの実行は別に承認を得る。
commit・push・作業PRの作成は、明示的な一括承認に含まれない限り、検証と全差分の再監査結果を報告してから改めて承認を得る。
`main` 向けPRの作成、`main` への統合、本番反映、Issue変更もそれぞれ別途承認を得る。

各作業PRでは意図した変更と実際の差分を照合し、新規ファイルを含む全差分をセルフレビューする。
[レビュー手順](../.codex/skills/presswatch-review-ja/SKILL.md) に沿い、独立レビューと敵対的レビューは作成・修正に関与せず会話履歴を引き継がない別々の担当が行う。
指摘対応、再検証、再レビュー、全差分の再監査、結果報告までを一連の作業とする。
想定外の参照変更、競合、未解決の指摘、検証不足を承認範囲内で解消できない場合は該当作業と依存する作業を止め、理由と再開条件を報告する。
製品の振る舞いを変える必要があれば別途承認を得て、[TDD手順](../.codex/skills/presswatch-tdd-ja/SKILL.md) に従う。

## 進め方と優先順位

着手時に最新の `main` と基準との差分を照合し、緊急性が変わったら順序を見直す。
外部から到達でき、重大な影響が見込まれる未対策の問題が見つかった場合は、通常の統合を待たず、緩和策と個別リリースを提案する。
下表の版は調査時点で修正を含む候補で、採用前に配布状況、新たな勧告、上位パッケージの制約を再確認する。

| 順序 | 優先度・期限 | 対象と作業 | 初回の勧告数 |
| --- | --- | --- | ---: |
| 1 | 最初に実施 | 全件の再監査、環境差の特定、継続監査の試行 | 全65件を照合 |
| 2 | 高・依存の再解決やローカル利用前 | pnpm 12.8.1 → 12.10.0以降、ローカル環境の同期と証明書の確認 | 1件＋環境差2項目 |
| 3 | 中・本番APIを優先 | FastAPI 0.136.0 → 0.163.2以降、関連依存の見直し | 1件 |
| 4 | 中・次の全月保存前 | Soup Sieve 2.8.3 → 4.0.0以降を単独で検証 | 8件 |
| 5 | 中〜低・Python保守 | 通信・入力処理・設定・マイグレーション関連の7パッケージ | 17件 |
| 6 | 中〜低・Web保守 | 通常依存からたどれる2件を先に確認し、開発専用の36件を分けて対応 | 38件 |
| 7 | 統合判断前 | 全件の再照合、全差分レビュー、回帰検証、残件の判断 | 新規勧告も含む |

グループ3の解決結果にグループ5の修正が含まれる場合は、その時点で検証・記録し、二重に更新しない。
全月保存を先に行う場合はグループ4を繰り上げる。
Webや内部APIの公開条件、ファイル受付、外部URLの指定などを変更する場合は、影響する勧告の再評価を先に行う。

グループ2〜6では、更新前後で依存全体を再照合し、新たに加わった依存と意図しない変更を確認する。
対象の各勧告について、下記の判断と根拠を記録し、各節の検証を終えてから作業を完了とする。
未確認の項目や説明できない動作差が残る場合は、該当する更新とそれに依存する作業を止める。

## 1 全件の再監査と継続手順

[2027年1月2日の再監査](dependency-security-audit.md)で初回65件を再確認し、開発元の勧告と通常リリースから94件を追加した。
以降の更新では、初回の版と件数を比較用に残し、再監査の結果を合わせて候補を選び直す。
特にSoup Sieveは4.1.6、AnyIOは4.17.0、urllib3は2.8.1、python-multipartは0.0.36までの修正も確認する。
FastAPIと一緒にStarletteとPydanticを確認し、残るPython依存にはSQLAlchemy、lxml、PyYAML、python-dotenv、websocketsを含める。
Webでは通常依存のBabelと開発用のexpress-rate-limitも追跡する。

### 対象の抽出と照合

グループ2で手元の環境を整える前に外部照会を行う場合も、接続先の証明書を正しく検証できる環境を使う。
監査のために依存を再解決したり、未確認の開発環境でサーバーを起動したりしない。

1. 監査日時、対象コミットと各ロックファイルの識別情報を記録する。
   `apps/api/uv.lock`、`packages/scraper/uv.lock`、`pnpm-lock.yaml`の全ドキュメントを読み、直接依存と間接依存の両方について、複数版、開発用、任意、OS別、pnpm本体を含めて一覧化する。
2. どの情報源でも公表日の下限を設けず、公開パッケージの名前・版・エコシステムだけを使って [OSV](https://osv.dev/) に照会する。
   [GitHub Advisory Database](https://github.com/advisories)、配布元、開発元の公式勧告とリリース情報も調べ、情報源間の差を記録する。
   非公開名、ローカルパス、認証情報、ロックファイル全文は外部に送らない。
3. Node.js・Python・uv・Corepack、Next.js同梱のRSC、Node.js同梱のライブラリ、DockerのベースイメージとOSパッケージ、証明書ストアを別枠で調べる。
   GitHub Actionsの使用版と、実際にCIが選択したツールの版も確認する。
   取得できない情報は未確認として対象・理由・代替根拠を残す。
4. 本番Web・API・取得ジョブ、ビルド、CI、ローカルで利用経路を区別する。
   本番については配置元、イメージ識別子、取得可能なパッケージ一覧を照合し、推定と実測を分ける。
5. GHSA・CVE・PYSECの別名を統合し、同じ勧告の複数版・複数経路は個別に追跡する。
   初回65件が再現しない場合は、依存の変更、勧告の改訂、別名、情報源の欠落など理由を特定する。
   通信失敗、解析失敗、照会漏れを「該当なし」と扱わない。

### 勧告ごとの判断と記録

グループ1で作成する記録先の候補を `docs/dependency-security-audit.md` とする。
付録は調査時点のまま残し、再監査の結果を勧告IDで対応付ける。
初回分と追加分を分け、照会先ごとの対象数、応答を確認できた数、失敗・未照会の内訳を記録する。
パッケージ名と版の組数、勧告数、導入経路数は別々に数える。
同じ勧告の一部の版や経路だけを更新した場合は、残りを個別に追跡し、全経路を確認するまで解消扱いにしない。
各勧告には依存と版、導入元、勧告ID、重大度、影響条件、PressWatchでの到達性と根拠を記録する。
開発元の公表日と各データベースの登録日を分け、掲載の遅れや後日の改訂を追えるようにする。

| 判断 | 記録と再確認の条件 |
| --- | --- |
| 更新する | 影響を受ける経路、修正版、検証結果、反映環境を記録する。 |
| 現状を維持する | 影響条件を満たさない根拠や緩和策を示し、前提が変わるときに再評価する。 |
| 別途対応する | 切り分ける理由、対応内容と期限を決める。 |
| 未確認（判断待ち） | 不足している証拠、理由と次に確認する方法を記録し、維持や対象外とみなさない。 |

判断や対応を保留する場合は、理由、緩和策、担当、再確認日、判断を前倒しで見直す条件も残す。
照会失敗や対象漏れを解消し、初回との差異を説明できるまで全件照合を完了としない。

<a id="継続監査の手順案"></a>

### 継続監査の手順

PressWatchの依存更新担当が手動で照合し、[監査記録](dependency-security-audit.md)に日付別の結果を追記する。
次回確認日は2027年1月9日（日本時間）とし、実施のたびに担当と次回日を更新する。
週次実行の開始とCIへの導入には別途承認が必要である。

1. 対象コミットと比較元を固定し、3ファイルのSHA-256を記録する。
   両uv.lockのpackageのうち公開レジストリ由来のものと、pnpm-lock.yamlの全YAML文書のpackagesから名前と版を抽出する。
   各プロジェクトを起点にextra、マーカー、importers、snapshotsの通常・開発・任意の辺を追い、OSごとの分岐やピア依存による違いを保持する。
   一覧との差があれば理由を調べ、私有名やローカル参照を送信しない。
2. 証明書の信頼対象を確認し、[OSVの一括照会](https://api.osv.dev/v1/querybatch)にPyPIまたはnpmの名前・版・エコシステムだけを送る。
   要求順と応答数、各結果の形式、次ページの有無を確認し、返ったIDから詳細と別名を取得する。
   GitHubの公開勧告をpip・npmの名前と版で検索し、表記差、未審査分、取り下げと個別IDも確認する。
3. 配布元で固定版と開発元を確認し、開発元の公開勧告を最終ページまでたどる。
   DBで0件の版も対象とし、通常リリースも日付や直近の件数で打ち切らず、全ページのタイトルと本文から修正候補を抽出する。
   版の表記差、対象機能、修正系列を確認し、Next.jsの認可など個別の告知も照合する。
   パッケージ情報のない未審査の勧告は版指定検索から漏れるため、リリース中のCVEとGHSAでも共通DBを引く。
   同梱物やCIで選択された版を別に確認し、情報源ごとに対象数、応答数、失敗、未照会と理由を残す。
   正常な空応答、未掲載、通信・解析失敗、未照会を分け、失敗分は再取得する。
4. 勧告IDと別名を前回分に結び付け、版・経路ごとの増減と期限超過を確認する。
   経路別の根拠と対応、残件、次回日を記録し、未説明の差や照会漏れがあれば完了としない。
   緊急時は通常の統合を待たず個別の緩和策を提案する。

- 依存変更PRでは変更前後の全件を比較し、週1回はコード変更がなくても全件を照合する。
  `main` 統合前と本番反映直前に最新情報を再確認し、重大な新規告知や利用経路の変更時は定期日を待たない。
  限定運用への切り戻し前にも、復旧先の版と構成で再確認する。
  特にNext.jsのProxyの認可に関わる修正は、勧告に載らず通常の不具合として公表される場合があるため、通常のリリース情報も照合する。
- [読み取り専用の試行](dependency-security-audit.md#試行と再確認)では新たな有料サービスを使わなかった。
  開発元だけで確認した勧告が多く、表記差や掲載時差、取得失敗を手動で確認する必要があるため、現時点ではCIへの自動導入を見送る。
  再検討時は固定版の抽出・照会・差分・期限超過の通知を候補とし、外部送信項目、API利用上限、実行費用、保守担当、失敗時に未完了を通知できることを確認する。
- 手順の検収には、[pnpmの既存勧告](https://github.com/advisories/GHSA-jg5c-8mvg-5wph)、[FastAPIの開発元勧告](https://github.com/fastapi/fastapi/security/advisories/GHSA-f56c-v883-vx8r)、[js-yamlの掲載時差](https://github.com/advisories/GHSA-2xrw-5p2q-h55j)を使う。
  同じ固定版を再検査して過去の勧告を拾えること、開発元だけで確認した勧告を残せること、取得失敗と0件が区別できることを確認する。

グループ1は全件照合と手順の試行を終え、監査の担当・次回日・記録先と自動化の採否を決めて完了とする。
週次実行の開始やCIへの導入は、試行結果と運用案を基に別途承認を得る。

## 2 pnpmとローカル環境

- [pnpmの勧告](https://github.com/advisories/GHSA-jg5c-8mvg-5wph)は、グローバル仮想ストアを有効にして新たに依存を解決する場合が主な対象となる。
  有効設定を秘密情報の表示なしで確認し、検証済みの隔離環境で修正版を先に使用する。
  ルートの`packageManager`、ロックファイル、Web CIの指定、DockerのCorepack経由で実行される版を一致させる。
  固定インストールを繰り返して、意図しない依存変更がないことを確認する。
- 初回調査では手元のNext.jsは16.4.5（固定版16.5.2）、certifiは2026.2.25（固定版2026.10.18）だった。
  次の開発サーバー起動や実サイトへの接続前に差を再確認し、最新の承認済みロックファイルに合わせる。
  実際に起動するバイナリ、Pythonの読み込み元と版を確認する。
- [依存取得と実サイト接続の前提](local-development.md#ホストでの依存取得と実サイトへの接続) に従い、依存取得前に実際に使うuvの版と証明書の信頼対象を確認する。
  uvが未修正の場合や、修正の有無または信頼対象の安全性を確認できない場合は、ホストでの取得を止め、修正版と信頼対象を確認した隔離環境を使う。
  scraperを実行するPythonについて、ホストとDockerそれぞれで有効なCAファイルと証明書ディレクトリをcertifiとは別に検証する。
  `emSign ECC Root CA - G3` を信頼している場合や、信頼対象から外れていることを確認できない場合は、その環境から実サイトに接続しない。
  ホスト全体の証明書設定は変更しない。

## 3 FastAPI

[パラメーター処理の問題](https://github.com/fastapi/fastapi/security/advisories/GHSA-f56c-v883-vx8r)に対し、APIの非公開とWebの転送上限24項目が維持されているか再確認する。
内部からの直接要求にはWebの上限が効かないため、今回の更新対象に含める。
まず現在の`fastapi[standard]`のまま依存差分を確認する。
前回候補で増えた16パッケージについては、現時点の増減と用途、追加される勧告を調べ、CLIの分離が必要なら独立した変更として判断する。
一覧・カテゴリ・検索・重複条件・不正日付、422・429、DB障害、OpenAPI、起動・終了、ログへの機密情報混入を確認する。

## 4 Soup Sieve

[深く入れ子になったHTMLの処理](https://github.com/advisories/GHSA-mmhr-3c5m-f64f)は、固定セレクターを使っていても全月保存時に影響し得る。
メジャー版をまたぐため、保存済みの同一HTMLを更新前後で比較する。
定期取得の直近6か月と全月保存を分け、記事数だけでなくURL、日付、見出し、カテゴリ、順序、記事のない月、リンク検査、アクセス制限検知を確認する。
隔離DBで同じ記事を再投入し、重複保存が起きないことを確認する。
差異が説明できなければ更新を止め、本番の全月再取得は行わない。

## 5 その他のPython依存

| 優先度 | パッケージと版の候補 | 検証する点 |
| --- | --- | --- |
| 中 | AnyIO 4.13.0 → 4.14.2、idna 3.11 → 3.15 | Starletteとの互換性、非同期処理の終了、TLSとホスト名の扱い |
| 中 | urllib3 2.6.3 → 2.8.0 | sentry-sdkとの互換性、送信失敗時の動作、標準urllibとの区別 |
| 中 | python-multipart 0.0.26 → 0.0.31、dnspython 2.8.0 → 2.9.2 | フォーム受付やメール検証の利用有無、入力検証と起動 |
| 低 | Mako 1.3.12 → 1.4.2、pydantic-settings 2.13.1 → 2.14.2 | 一時DBでのAlembic実行、CLIと合成設定での起動 |

修正を含む互換版を選び、上位依存の制約を逸脱する強制指定は避ける。
API・scraperの単体検証、一時PostgreSQLの統合検証、DBロック解放、タイムアウト、終了コード、秘密情報の保護を確認する。

## 6 Webの間接依存

- Next.jsからたどれるsource-map-js 1.2.1 → 1.2.2とsemver 6.3.1 → 6.3.2を優先する。
  開発側のsemver 7.8.5 → 7.8.6も同じ勧告で追跡し、一方の更新だけで解消としない。
  本番ビルド成果物への同梱と、利用者の入力が該当処理に届くかを確認する。
- shadcn経由の14パッケージ36件は、親パッケージと互換範囲内の更新を優先する。
  Hono、MCP SDK、undici、js-yaml、cross-spawnなどの開発時の利用条件と、Webで読み込むCSSへの影響を分けて検証する。
  修正版が別のメジャー系列にしかない場合は、互換性の確認が取れるまで強制上書きしない。
- 固定インストール、型生成、型検査、lint、整形確認、本番ビルド、Playwrightを実施する。
  匿名閲覧、検索、絞り込み、ページ送り、外部リンク、表示崩れ、エラー時の応答を確認する。

## 7 横断確認と統合判断

### 横断確認の完了条件

- [ ] 初回65件と追加検出分を突き合わせ、解消、根拠を確認して維持、期限付きの別途対応、未確認を分けて集計した。
  新しい依存の勧告を含め、未評価の項目と対応方針のない重大なリスクが残っていない。
- [ ] ローカルの版のずれ2項目を再確認し、CIとDockerの実行版、動作確認に使用した版、意図的な差とその理由を記録した。
- [ ] 更新前後の全件監査と必要なテストが完了し、省略されたCIジョブを成功件数に含めていない。
  監査の未完了や未説明の動作差があれば統合判断を保留する。
- [ ] 最新の `main` との全差分についてセルフレビュー、独立レビュー、敵対的レビューを行い、指摘対応・再確認・結果報告を終えた。
  両レビューで依存の取りこぼし、不要な更新、保留の妥当性、検証漏れ、既存動作、切り戻し方法を扱う。
- [ ] 継続手順を再実行し、過去の勧告と今回の残件が追跡できることを確認した。
- [ ] README、開発・検証・配置手順、技術構成を点検し、実際の運用やCIの変更を反映した。
- [ ] Web・API・取得ジョブごとに切り戻し方法を確認した。

### 統合と本番反映

- [ ] 承認後に統合PRを作成し、最新の `main` と専用ブランチを組み合わせたCIの成功を確認した。
- [ ] マージの承認後に `main` へ統合してCIを確認し、Web・API・取得ジョブ別に反映の要否、対象コミット、イメージ識別子、復旧先を記録した。
  開発専用の変更も本番成果物への影響を確認し、反映不要と判断した場合は根拠を残す。
- [ ] 反映が必要な場合は別途承認後に配置し、検証済みの候補との一致、匿名閲覧・検索、APIの非公開、エラー状況を確認した。
  取得ジョブは通常の予定実行で取得・保存または重複スキップ、正常終了、次回予定を確認する。
  一時的な時刻変更や手動実行は別途判断し、重複実行を避ける。
- [ ] 未反映や予定実行待ちを本番確認済みと区別し、残件、担当、次回日を報告した。
  本番への影響があるものは反映と確認を終えてから完了とする。

## 初回の勧告一覧

以下は再監査の比較用に残す2027年1月1日の記録である。
調査では両 `uv.lock` の外部パッケージ53組とuv、`pnpm-lock.yaml` の506組を名前と版で照会した。
各行に勧告の根拠と当時の修正版を示す。
修正版は勧告ごとの候補で、複数の勧告を解消する版は互換性と新規勧告を確認して選ぶ。
利用経路は当時の依存関係と実装から確認した範囲を示し、対象処理に利用者の入力が届くかは環境ごとに判断する。

### Python（26件）

| 依存と固定版 | 利用経路 | 影響 | 公表重大度 | 修正版候補 | 根拠 |
| --- | --- | --- | --- | --- | --- |
| anyio 4.13.0 | API → Starlette | プロセスプールの標準エラー処理で待機が続く | MODERATE | 4.14.2 | [GHSA-5p39-cfhj-2xmp](https://github.com/advisories/GHSA-5p39-cfhj-2xmp) · CVE-2026-64847 |
| anyio 4.13.0 | API → Starlette | 国際化ドメインの扱いによりTLSの接続先を誤認するおそれ | CRITICAL | 4.14.2 | [GHSA-82r6-8w77-94w6](https://github.com/advisories/GHSA-82r6-8w77-94w6) · CVE-2026-63374 |
| dnspython 2.8.0 | API → email-validator | DNS名の解析でCPUを過剰に消費する | HIGH | 2.9.0 | [GHSA-45c3-73f7-pv4m](https://github.com/advisories/GHSA-45c3-73f7-pv4m) · CVE-2026-114605 |
| dnspython 2.8.0 | API → email-validator | DNS応答の処理でメモリとCPUを過剰に消費する | HIGH | 2.9.2 | [GHSA-vvf4-9x63-8xvv](https://github.com/advisories/GHSA-vvf4-9x63-8xvv) · CVE-2026-128089 |
| fastapi 0.136.0 | APIの一覧要求 | 大量の要求パラメーターを処理すると他の要求も遅延する | HIGH | 0.163.2 | [GHSA-f56c-v883-vx8r](https://github.com/fastapi/fastapi/security/advisories/GHSA-f56c-v883-vx8r) · CVE-2026-155328 |
| idna 3.11 | API → AnyIO・email-validator・HTTPX | 国際化ドメインの変換で処理負荷が増大する | MODERATE | 3.15 | [GHSA-65pc-fj4g-8rjx](https://github.com/advisories/GHSA-65pc-fj4g-8rjx) · CVE-2026-45409 |
| mako 1.3.12 | API → Alembic | Windowsのテンプレート検索で指定ディレクトリ外を参照する | MODERATE | 1.4.2 | [GHSA-5639-2j2p-m4mx](https://github.com/advisories/GHSA-5639-2j2p-m4mx) · CVE-2026-102991 |
| pydantic-settings 2.13.1 | API → FastAPI standard | 設定ファイル探索で指定ディレクトリ外を参照する | MODERATE | 2.14.2 | [GHSA-4xgf-cpjx-pc3j](https://github.com/advisories/GHSA-4xgf-cpjx-pc3j) · CVE-2026-58203 |
| python-multipart 0.0.26 | API → FastAPI standard（現行GETでフォーム受付なし） | アップロードのヘッダー処理でメモリを過剰に消費する | HIGH | 0.0.27 | [GHSA-pp6c-gr5w-3c5g](https://github.com/advisories/GHSA-pp6c-gr5w-3c5g) · CVE-2026-42561 |
| python-multipart 0.0.26 | API → FastAPI standard（現行GETでフォーム受付なし） | フォームのパラメーター解析でCPUを過剰に消費する | HIGH | 0.0.30 | [GHSA-5rvq-cxj2-64vf](https://github.com/advisories/GHSA-5rvq-cxj2-64vf) · CVE-2026-53539 |
| python-multipart 0.0.26 | API → FastAPI standard（現行GETでフォーム受付なし） | フォーム解析時にリクエスト全体をメモリに読み込む | LOW | 0.0.31 | [GHSA-v9pg-7xvm-68hf](https://github.com/advisories/GHSA-v9pg-7xvm-68hf) · CVE-2026-53540 |
| python-multipart 0.0.26 | API → FastAPI standard（現行GETでフォーム受付なし） | 区切り文字の扱いの違いでフォームの解釈がずれる | LOW | 0.0.30 | [GHSA-6jv3-5f52-599m](https://github.com/advisories/GHSA-6jv3-5f52-599m) · CVE-2026-53538 |
| python-multipart 0.0.26 | API → FastAPI standard（現行GETでフォーム受付なし） | 添付ファイル名などのパラメーター解釈がずれる | LOW | 0.0.30 | [GHSA-vffw-93wf-4j4q](https://github.com/advisories/GHSA-vffw-93wf-4j4q) · CVE-2026-53537 |
| soupsieve 2.8.3 | scraper → Beautiful Soup | CSSセレクターの正規表現解析でCPUを過剰に消費する | HIGH | 2.8.4 | [GHSA-836r-79rf-4m37](https://github.com/advisories/GHSA-836r-79rf-4m37) · CVE-2026-49477 |
| soupsieve 2.8.3 | scraper → Beautiful Soup | CSSセレクター末尾の空白やコメント処理でCPU消費が増大する | MODERATE | 2.9.0 | [GHSA-j934-xhv5-fg8f](https://github.com/advisories/GHSA-j934-xhv5-fg8f) · CVE-2026-85999 |
| soupsieve 2.8.3 | scraper → Beautiful Soup | セレクターのコンパイルで正規表現処理が長時間化する | HIGH | 3.0.2 | [GHSA-6655-6qjp-jx7x](https://github.com/advisories/GHSA-6655-6qjp-jx7x) · CVE-2026-126191 |
| soupsieve 2.8.3 | scraper → Beautiful Soup | セレクターの識別子や値の解析でCPUを過剰に消費する | MODERATE | 2.9.0 | [GHSA-gjv8-xp57-g29c](https://github.com/advisories/GHSA-gjv8-xp57-g29c) · CVE-2026-86000 |
| soupsieve 2.8.3 | scraper → Beautiful Soup | 入れ子のセレクター解析で再帰が深くなりすぎる | MODERATE | 3.0.2 | [GHSA-7g44-g9rc-x53w](https://github.com/advisories/GHSA-7g44-g9rc-x53w) · CVE-2026-126193 |
| soupsieve 2.8.3 | scraper → Beautiful Soup | 多数のセレクターを解析するとメモリが枯渇する | HIGH | 2.8.4 | [GHSA-2wc2-fm75-p42x](https://github.com/advisories/GHSA-2wc2-fm75-p42x) · CVE-2026-49476 |
| soupsieve 2.8.3 | scraper → Beautiful Soup | 深いHTMLに対して子孫セレクターの照合が長時間化する | HIGH | 4.0.0 | [GHSA-mmhr-3c5m-f64f](https://github.com/advisories/GHSA-mmhr-3c5m-f64f) · CVE-2026-126190 |
| soupsieve 2.8.3 | scraper → Beautiful Soup | 特定の兄弟要素を調べる :has() の照合で処理が遅くなる | MODERATE | 2.10.0 | [GHSA-4j63-6c4x-wfg4](https://github.com/advisories/GHSA-4j63-6c4x-wfg4) · CVE-2026-126192 |
| urllib3 2.6.3 | API → sentry-sdk | HTTPSプロキシ経由でTLS設定が無視されることがある | HIGH | 2.8.0 | [GHSA-8988-9cw3-xx77](https://github.com/advisories/GHSA-8988-9cw3-xx77) · CVE-2026-97687 |
| urllib3 2.6.3 | API → sentry-sdk | ストリーミング時に展開量の制限が適用されない | HIGH | 2.7.0 | [GHSA-mf9v-mfxr-j63j](https://github.com/advisories/GHSA-mf9v-mfxr-j63j) · CVE-2026-44432 |
| urllib3 2.6.3 | API → sentry-sdk | プロキシ経由で別オリジンへ機密ヘッダーを転送するおそれ | HIGH | 2.7.0 | [GHSA-qccp-gfcp-xxvc](https://github.com/advisories/GHSA-qccp-gfcp-xxvc) · CVE-2026-44431 |
| urllib3 2.6.3 | API → sentry-sdk | 分割転送の応答を読む際にメモリを過剰に消費する | HIGH | 2.8.0 | [GHSA-vxq7-64xx-v4gw](https://github.com/advisories/GHSA-vxq7-64xx-v4gw) · CVE-2026-97689 |
| urllib3 2.6.3 | API → sentry-sdk | 圧縮応答のストリーム処理が終了しなくなる | MODERATE | 2.8.0 | [GHSA-gh4c-6fx4-qh6g](https://github.com/advisories/GHSA-gh4c-6fx4-qh6g) · CVE-2026-97688 |

### pnpm本体とWebの通常依存（3件）

semverの6系と7系は同一の勧告として数え、更新状況は系列ごとに確認する。

| 依存と固定版 | 利用経路 | 影響 | 公表重大度 | 修正版候補 | 根拠 |
| --- | --- | --- | --- | --- | --- |
| pnpm 12.8.1 | 依存の解決・導入 | 依存のインストール時に共有ストア外のファイルを書き換えるおそれ | CRITICAL | 12.10.0 | [GHSA-jg5c-8mvg-5wph](https://github.com/advisories/GHSA-jg5c-8mvg-5wph) · CVE-2026-145650 |
| semver 6.3.1 / 7.8.5 | Next.js → styled-jsx・Babel（6系）、開発用（7系） | バージョン範囲の解析でCPUを過剰に消費する | MODERATE | 6.3.2 / 7.8.6 | [GHSA-rfgr-cjwv-66j6](https://github.com/advisories/GHSA-rfgr-cjwv-66j6) · CVE-2026-137201 |
| source-map-js 1.2.1 | Next.js → PostCSS | 索引付きソースマップの処理でイベントループが停止する | HIGH | 1.2.2 | [GHSA-68fv-2mgg-jv7q](https://github.com/advisories/GHSA-68fv-2mgg-jv7q) · CVE-2026-93749 |

### Webの開発依存に限られる勧告（36件）

開発用shadcnからたどれる14パッケージを対象とする。
CLIの利用とWebでのCSSの読み込み、npmのundiciとNode.jsの同梱版をそれぞれ区別する。

| 依存と固定版 | 利用経路 | 影響 | 公表重大度 | 修正版候補 | 根拠 |
| --- | --- | --- | --- | --- | --- |
| @hono/node-server 2.1.3 | 開発用shadcn | WebSocket接続の切り替え中にプロセスが停止する | MODERATE | 2.1.6 | [GHSA-qv5m-9pm6-hqp3](https://github.com/advisories/GHSA-qv5m-9pm6-hqp3) · CVE-2026-126343 |
| @hono/node-server 2.1.3 | 開発用shadcn | パスの解釈の違いでアクセス制御が適用されない場合がある | MODERATE | 2.1.6 | [GHSA-jpvv-r467-5p4w](https://github.com/advisories/GHSA-jpvv-r467-5p4w) · CVE-2026-126210 |
| @modelcontextprotocol/sdk 1.31.0 | 開発用shadcn | HTTPリクエストの検証でメモリが枯渇する | HIGH | 1.32.0 | [GHSA-46jr-4wx8-v453](https://github.com/advisories/GHSA-46jr-4wx8-v453) · CVE-2026-111768 |
| @modelcontextprotocol/sdk 1.31.0 | 開発用shadcn | 別オリジンへリダイレクトした際に認証情報を再送するおそれ | MODERATE | 1.32.0 | [GHSA-6prh-2h8m-c8cw](https://github.com/advisories/GHSA-6prh-2h8m-c8cw) · CVE-2026-111769 |
| @modelcontextprotocol/sdk 1.31.0 | 開発用shadcn | 別サービス向けのアクセストークンを受け入れるおそれ | MODERATE | 1.32.0 | [GHSA-rvq5-wwqv-78pq](https://github.com/advisories/GHSA-rvq5-wwqv-78pq) · CVE-2026-111771 |
| @modelcontextprotocol/sdk 1.31.0 | 開発用shadcn | 実験的なタスクが作成元セッションに限定されない | HIGH | 1.32.0 | [GHSA-22jm-h49p-29qw](https://github.com/advisories/GHSA-22jm-h49p-29qw) · CVE-2026-111767 |
| body-parser 2.3.0 | 開発用shadcn | 圧縮されたリクエストの処理でサービスが停止するおそれ | HIGH | 2.4.0 | [GHSA-27r3-jxmh-p828](https://github.com/advisories/GHSA-27r3-jxmh-p828) · CVE-2026-111181 |
| cross-spawn 7.0.6 | 開発用shadcn | Windowsでコマンド名の扱いにより意図しないコマンドが実行される | HIGH | 7.1.1 | [GHSA-w3gc-668g-rf8f](https://github.com/advisories/GHSA-w3gc-668g-rf8f) · CVE-2026-137197 |
| cross-spawn 7.0.6 | 開発用shadcn | Windowsでプロセスに意図しない引数が渡る | HIGH | 7.1.0 | [GHSA-m6qr-m48x-3xhh](https://github.com/advisories/GHSA-m6qr-m48x-3xhh) · CVE-2026-137198 |
| cross-spawn 7.0.6 | 開発用shadcn | Windowsのバッチファイル起動時に意図しないコマンドが実行される | CRITICAL | 7.1.0 | [GHSA-ghv9-86vm-4v8m](https://github.com/advisories/GHSA-ghv9-86vm-4v8m) · CVE-2026-137199 |
| fast-uri 3.1.8 | 開発用shadcn | URIスキームの解釈に差異が生じる | MODERATE | 3.1.9 | [GHSA-w74x-v6f9-j3xg](https://github.com/advisories/GHSA-w74x-v6f9-j3xg) · CVE-2026-110306 |
| fast-uri 3.1.8 | 開発用shadcn | ホスト名の正規化で接続先の解釈がずれる | MODERATE | 3.1.9 | [GHSA-wjr9-j795-jxcr](https://github.com/advisories/GHSA-wjr9-j795-jxcr) · CVE-2026-110180 |
| fast-uri 3.1.8 | 開発用shadcn | 相対パスが誤って同一と判定される | LOW | 3.1.9 | [GHSA-xhq7-xmqj-769h](https://github.com/advisories/GHSA-xhq7-xmqj-769h) · CVE-2026-110095 |
| fast-uri 3.1.8 | 開発用shadcn | 相対参照の解釈で意図しないスキームが扱われる | LOW | 3.1.9 | [GHSA-333x-w4r6-6crp](https://github.com/advisories/GHSA-333x-w4r6-6crp) · CVE-2026-110725 |
| hono 4.13.12 | 開発用shadcn | AWS Lambdaアダプターでパスの解釈がずれる | LOW | 4.13.26 | [GHSA-fchq-xxfc-3c5m](https://github.com/advisories/GHSA-fchq-xxfc-3c5m) · CVE-2026-154431 |
| hono 4.13.12 | 開発用shadcn | CSS生成時のエスケープ不足でHTMLに影響する | LOW | 4.13.16 | [GHSA-3gg2-335m-rxc6](https://github.com/advisories/GHSA-3gg2-335m-rxc6) · CVE-2026-126359 |
| hono 4.13.12 | 開発用shadcn | マウント先への転送でミドルウェアの保護を受けない場合がある | MODERATE | 4.13.16 | [GHSA-4m76-xfj5-7975](https://github.com/advisories/GHSA-4m76-xfj5-7975) · CVE-2026-126357 |
| hono 4.13.12 | 開発用shadcn | ルーティング時に共通のミドルウェアが適用されない場合がある | MODERATE | 4.13.16 | [GHSA-h7mg-cq63-vhpq](https://github.com/advisories/GHSA-h7mg-cq63-vhpq) · CVE-2026-126358 |
| hono 4.13.12 | 開発用shadcn | 一部のリクエストにCSRF防止処理が適用されない | MODERATE | 4.13.16 | [GHSA-46wx-v44x-9hh2](https://github.com/advisories/GHSA-46wx-v44x-9hh2) · CVE-2026-126355 |
| hono 4.13.12 | 開発用shadcn | 特定のフォームに対する検証が省略される | MODERATE | 4.13.16 | [GHSA-4h7h-rv7c-7m2v](https://github.com/advisories/GHSA-4h7h-rv7c-7m2v) · CVE-2026-126356 |
| ip-address 10.7.3 | 開発用shadcn | IPv6アドレスの解析でCPUを過剰に消費する | MODERATE | 10.7.4 | [GHSA-rxp7-6hxx-x8q5](https://github.com/advisories/GHSA-rxp7-6hxx-x8q5) · CVE-2026-111997 |
| js-yaml 4.3.2 | 開発用shadcn | YAML解析でリソースを過剰に消費する | HIGH | 4.3.3 | [GHSA-2xrw-5p2q-h55j](https://github.com/advisories/GHSA-2xrw-5p2q-h55j) · CVE-2026-162278 |
| minimatch 10.2.6 | 開発用shadcn | エスケープした文字列が意図した範囲に一致しない | MODERATE | 11.0.8 | [GHSA-c859-jr93-m5j4](https://github.com/advisories/GHSA-c859-jr93-m5j4) · CVE-2026-140006 |
| minimatch 10.2.6 | 開発用shadcn | ファイル名パターンの展開でリソースを過剰に消費する | MODERATE | 11.0.1 | [GHSA-g3hv-75wg-m249](https://github.com/advisories/GHSA-g3hv-75wg-m249) · CVE-2026-118764 |
| postcss-selector-parser 7.1.6 | 開発用shadcn | CSSセレクター解析時のCPU消費が増大する | MODERATE | 7.1.8 | [GHSA-67xj-gfww-g738](https://github.com/advisories/GHSA-67xj-gfww-g738) · CVE-2026-144684 |
| qs 6.16.0 | 開発用shadcn | 配列の直列化に失敗して例外が発生する | MODERATE | 6.16.1 | [GHSA-6pq8-jhm2-2vcw](https://github.com/advisories/GHSA-6pq8-jhm2-2vcw) · CVE-2026-110816 |
| systeminformation 5.33.15 | 開発用shadcn | Windowsでサービス情報取得時に意図しないコマンドが実行される | HIGH | 5.33.16 | [GHSA-3f7j-7jwc-fxfj](https://github.com/advisories/GHSA-3f7j-7jwc-fxfj) · CVE-2026-116576 |
| undici 7.30.0 | 開発用shadcn | TLS再ネゴシエーション中にサービスが停止するおそれ | HIGH | 7.30.1 | [GHSA-qrxm-fqhp-jwvm](https://github.com/advisories/GHSA-qrxm-fqhp-jwvm) · CVE-2026-87018 |
| undici 7.30.0 | 開発用shadcn | TLS接続オプションの一部が反映されず証明書検証が不十分になる | HIGH | 7.30.1 | [GHSA-2m5v-pch6-74hx](https://github.com/advisories/GHSA-2m5v-pch6-74hx) · CVE-2026-109383 |
| undici 7.30.0 | 開発用shadcn | WebSocketの自動応答でメモリを過剰に消費する | MODERATE | 7.30.1 | [GHSA-9fm3-97px-rjf6](https://github.com/advisories/GHSA-9fm3-97px-rjf6) · CVE-2026-109932 |
| undici 7.30.0 | 開発用shadcn | サーバー送信イベントの解析でメモリを過剰に消費する | MODERATE | 7.30.1 | [GHSA-4qv8-2p9j-2685](https://github.com/advisories/GHSA-4qv8-2p9j-2685) · CVE-2026-109924 |
| undici 7.30.0 | 開発用shadcn | リソースの完全性チェックが適用されない場合がある | MODERATE | 7.30.1 | [GHSA-f72v-6w45-q472](https://github.com/advisories/GHSA-f72v-6w45-q472) · CVE-2026-109841 |
| undici 7.30.0 | 開発用shadcn | 別オリジンへのリダイレクトでキャッシュ汚染や情報漏えいが起こり得る | HIGH | 7.30.1 | [GHSA-4w7w-5xrc-9h26](https://github.com/advisories/GHSA-4w7w-5xrc-9h26) · CVE-2026-109829 |
| undici 7.30.0 | 開発用shadcn | 展開処理の未処理例外でプロセスが停止する | MODERATE | 7.30.1 | [GHSA-55wc-3pg8-jfw6](https://github.com/advisories/GHSA-55wc-3pg8-jfw6) · CVE-2026-87029 |
| undici 7.30.0 | 開発用shadcn | 複数の応答エンコーディングの処理中に未処理例外が発生する | HIGH | 7.30.1 | [GHSA-xjj6-f33q-929c](https://github.com/advisories/GHSA-xjj6-f33q-929c) · CVE-2026-109869 |
| zod 3.25.76 | 開発用shadcn | 大きなコレクションの検証でメモリが枯渇する | HIGH | 4.6.6 | [GHSA-mrhx-c7xc-m3w5](https://github.com/advisories/GHSA-mrhx-c7xc-m3w5) · CVE-2023-54404 |
