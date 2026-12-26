# PressWatch

PressWatch は、環境省の報道発表を収集・整理し、環境計量分野に合わせた独自のカテゴリやキーワードで検索できる個人開発のWebアプリケーションです。

## 開発の背景

以前勤務していた環境計量証明事業所では、水質検査や大気（ばい煙）測定など、環境法令に基づく測定業務や法令対応に関わっていました。

法令を遵守した正しい計量証明書を発行するためには、環境省などが公表する報道発表や行政情報を継続的に確認し、業務への影響を把握する必要がありました。

一方で、分野横断の情報から自分の担当業務に関係するものを見つけ続けるには多くの手間がかかり、情報の見落としや確認の属人化、確認忘れといった課題がありました。

PressWatch は、必要な記事を探す手間を減らし、担当分野の新着を継続して確認できるようにするために開発しています。

## 現在の機能と開発状況

### 実装済みの機能

- Webの一覧で、報道発表のタイトル・公開日・所属する固定カテゴリを確認し、元記事を別画面で開けます。
- タイトルのキーワードと公開日範囲で検索し、固定カテゴリの複数選択と組み合わせて絞り込めます。
- 50件ずつのページ送り、検索条件の解除、URLによる条件の共有・復元、ブラウザーの戻る／進むに対応しています。
- 取得中・取得失敗・データなし・検索結果なしを表示し、失敗時には再取得できます。
  文字サイズ・テーマの切り替えと、狭い画面の検索ドロワーも利用できます。
- 手動コマンドで環境省の一覧・月別アーカイブから報道発表を取得し、PostgreSQLへ保存できます。
  初回全件取得、通常の差分取得、詳細ページURLによる重複防止に対応しています。
- Railway Cronで環境省の報道発表を定期取得し、新規記事を保存します。
  運用者はRailwayの標準メール通知を受けて異常を調べ、週1回程度、[実行履歴と直近の取得結果](docs/scheduled-fetch.md#結果失敗の確認)を確認します。
- 共有の固定カテゴリのseed、新規保存時の自動分類、既存記事の再分類を行うCLIを用意しています。
- ヘルスチェック、検索・絞り込み・ページ送りに対応した一覧取得、固定カテゴリの選択肢取得の読み取りAPIを提供します。
  `GET /health`はDB設定に依存せず、`GET /press-releases`はoffset方式のページネーションに対応しています。

### 取得・保存のしくみと制約

タイトル・公開日・詳細ページURL・取得元カテゴリを収集し、取得時刻などとともにDBへ保存します。
詳細ページURLを重複判定キーとし、通常の差分取得では保存済みレコードのタイトル・公開日・取得元カテゴリを更新しません。
定期取得では、DB内の最新公開月を含む直近3か月の既知URLを使い、月別ページを最大6ページ巡回します。
既知URLだけの月に達すると止まるため、長期停止後にすべての不足分を取得できるとは限りません。
固定カテゴリの初期データは保存前にseedで取り込み、既存記事の分類変更は専用の再分類CLIで行います。

環境省の取得元カテゴリとPressWatchの固定カテゴリは分けて保存します。
水関連は検査・測定の対象に合わせて「水道」「環境水」「排水」に分け、記事タイトルのキーワードで分類します。
一つの記事が複数カテゴリに該当することや、どのカテゴリにも該当しないことがあります。
採用した語句と調査対象は[固定カテゴリ](docs/fixed-categories.md)を参照してください。

取得・保存の仕様と利用条件は[スクレイピング仕様](docs/scraping-env-go-jp.md)、手動取得・seed・再分類の操作は[データ操作](docs/data-operations.md)にまとめています。

### 公開・運用に向けた残作業

RailwayにWeb、内部API、定期取得ジョブを配置し、SupabaseのPostgreSQLを使用しています。
現在のWebはBasic認証付きの本人向け限定運用です。
2026年12月7日のRailway Hobby移行後も、予定枠の起動と新着の保存を確認しました。

実データ投入時は、保存済み原本34,421件の投入・再分類と内部API・Webでの表示を確認しました。
確認範囲は[限定配置での適用・確認状況](docs/supabase-data-import.md#限定配置の適用と確認状況)に記録しています。

一般公開前には、本番記事のスナップショット取得と隔離DBでの再構築、公開構成での要求数制限・内部APIとDBの保護、画面の出典・独自分類の表示を確認します。
詳しくは[デプロイと復旧](docs/deployment.md#db運用と復旧)と[公開前のタスク](docs/tasks.md#公開前の再確認と文書点検)を参照してください。

MVPは定期取得と失敗確認までを含みます。
ユーザー登録・アカウント認証、ブックマーク、ユーザー定義カテゴリ、本格的な実行履歴管理はMVP後に扱います。
進捗と残作業は[タスク一覧](docs/tasks.md)、詳しい製品要件とMVP範囲は[要件定義](docs/requirements.md)を参照してください。

## 全体構成

手動コマンドと定期取得ジョブは、スクレイパーで環境省の報道発表を取得し、共通の保存処理を通してPostgreSQLへ保存します。
FastAPIは保存済みデータの検索・絞り込みと一覧・カテゴリ選択肢の取得を担当します。
Next.jsサーバーがFastAPIへ問い合わせ、ブラウザーには一覧と検索・カテゴリ・ページ送りの操作を表示します。

DBにはSQLAlchemyとpsycopgで直接接続し、SupabaseのData APIは無効にしています。
APIのロールは読み取り専用とし、取得ジョブには原本と所属の追加に必要な権限を持つ別のロールを使います。
WebのAPI接続先はサーバー専用の`PRESSWATCH_API_BASE_URL`で指定し、DB資格情報をWebへ渡しません。
取得・描画と画面操作の責務は[Server／Client境界](docs/tech-stack.md#一覧の取得とserverclient境界)にまとめています。

## 技術スタック

| 区分 | 採用技術 |
| --- | --- |
| Web | Next.js / React / TypeScript / Tailwind CSS / shadcn/ui |
| API・DB操作 | FastAPI / Python / SQLAlchemy / Alembic / psycopg |
| スクレイパー | Python / Beautiful Soup / lxml |
| データベース | PostgreSQL 17（管理PostgreSQLにSupabaseを採用） |
| 開発・依存管理 | Docker / Docker Compose / pnpm / uv |
| 検証 | GitHub Actions / unittest / Playwright / Oxlint / Oxfmt |

採用版と選定方針は[技術構成](docs/tech-stack.md)、UI部品の出典・ライセンスは[一覧UI](docs/frontend-ui.md#利用条件と表示)を参照してください。

## リポジトリ構成

```text
press-watch/
├── apps/
│   ├── api/          # FastAPI・DB操作・取得保存コマンド
│   └── web/          # Next.jsの一覧画面
├── docs/             # 要件・設計・開発手順
├── infra/            # Docker構成・検証用fixture
└── packages/
    └── scraper/      # 環境省報道発表の取得・解析
```

## ローカルで動かすには

1. [ローカル開発手順](docs/local-development.md)に従い、新規DBにmigrationと初期カテゴリを適用します。
   ブラウザーで記事0件の一覧が正常表示されるところまで確認できます。
2. [合成データでの機能確認](docs/local-development.md#合成データで検索と絞り込みを試す)では、専用のDBとAPIを使い、実サイトにアクセスせずに検索・絞り込み・ページ送りを試せます。

### 実サイト・DBを使わずに取得・解析を確認する

リポジトリルートから次を実行すると、テスト用HTMLを解析してJSONを表示します。
このコマンドは環境省サイトへのアクセスやDB保存を行いません。
`uv sync`で依存を取得する前に[ホストのuvの確認手順](docs/local-development.md#ホストでの依存取得と実サイトへの接続)を参照してください。

```bash
cd packages/scraper
uv sync --locked
PYTHONPATH=src uv run --locked --no-env-file python -m press_watch_scraper --from-file tests/fixtures/env_press_index_sample.html
cd ../..
```

JSONでは取得件数、月別リンク候補、停止理由、各記事のタイトル・公開日・URL・取得元カテゴリを確認できます。
ファイル出力・実HTTP取得・手動再開・完了stateの削除など、詳しいCLI操作は[データ操作](docs/data-operations.md#scraper-を単体で起動する)を参照してください。

## 詳しいドキュメント

| 文書 | 内容 |
| --- | --- |
| [プロジェクト概要](docs/project-overview.md) | 背景・目的・想定ユーザー |
| [要件定義](docs/requirements.md) | 製品要件とMVP範囲 |
| [タスク一覧](docs/tasks.md) | 進捗・完了状態・残作業 |
| [技術構成](docs/tech-stack.md) | 技術選定・採用版・責務分担 |
| [一覧UI](docs/frontend-ui.md) | 操作・URL・表示状態とUI部品の出典 |
| [ローカル開発手順](docs/local-development.md) | ツール準備・起動・確認・停止 |
| [テストと検証](docs/testing.md) | テスト・専用検証DB・CI |
| [取得・保存とデータの確認](docs/data-operations.md) | 取得、分類、保存データの照合 |
| [デプロイと運用](docs/deployment.md) | 限定配置・一般公開前の確認・DB復旧 |
| [定期取得ジョブ](docs/scheduled-fetch.md) | 実行範囲・結果確認・停止と再開 |
| [スクレイピング仕様](docs/scraping-env-go-jp.md) | 取得対象・巡回・待機・停止条件 |
| [DB migration](docs/db-migrations.md) | スキーマ変更と環境別の適用状況 |
| [固定カテゴリ](docs/fixed-categories.md) | 初期データ・分類・絞り込みの仕様 |
