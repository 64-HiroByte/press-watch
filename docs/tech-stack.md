# PressWatch - Tech Stack

## 1. 目的

本ドキュメントは、PressWatch の初期技術前提を整理するためのものである。  
実装開始前に使用技術とバージョン方針を明確にし、開発時の判断ぶれを防ぐことを目的とする。

---

## 2. 技術選定

### フロントエンド

- Next.js
- React
- TypeScript
- Tailwind CSS 4.3.3
- shadcn/ui（base-nova・Base UIの基本部品、CLI 4.21.1）
- Kibo UI（必要性を評価し、Phase 6-2では導入保留）
- Oxlint 1.87.0 / Oxfmt 0.72.0（Phase 6-5で導入済み）

### バックエンド

- FastAPI
- Python

### データ取得

- Python によるスクレイピング処理

### データベース

- PostgreSQL
- SQLAlchemy
- Alembic
- psycopg

### 開発環境

- Docker
- docker compose

### リポジトリ構成

- モノレポ

### パッケージ管理

- フロントエンド: pnpm
- Python: uv

---

## 3. バージョン方針

### Node.js

- Node.js 24系 LTS を採用する
- 現行の固定版は24.24.0とし、ルートVolta・Webの継承設定・Web Dockerfile・Web CIで揃える

[24.24.0](https://nodejs.org/en/blog/release/v24.24.0)で2026年12月9日公開の[セキュリティ修正](https://nodejs.org/en/blog/vulnerability/december-2026-security-releases)を取り込む。
ローカルでは、Voltaのプロジェクト指定で実行版を揃える。
ローカルとDockerでの確認方法は[Node.js更新時の隔離検証手順](testing.md#隔離検証の準備と実行経路)を参照する。

### Next.js

- Next.js 16系の最新を採用する
- セキュリティ修正を含む更新は適宜取り込む

Next.jsの指定は`^16.5.2`で、lockfileは本体・`@next/env`・各環境向けSWCを[セキュリティ修正版16.5.2](https://nextjs.org/blog/december-2026-security-release)に揃える。
Next.jsの間接依存のsharpは0.35.6に解決し、`allowBuilds`でこの版のビルドスクリプトを無効にする。
React / React DOMの解決版は19.3.1である。
セキュリティ更新時は、Next.js同梱のRSCとReactの直接依存を分けて修正の適用状況を確認する。

### 2026年10月のセキュリティ更新

当時の採用理由と検証記録は[PR #119の変更差分](https://github.com/64-HiroByte/press-watch/pull/119/files)を参照する。

### Phase 6開始時のフロントエンド更新候補

2026年9月30日の候補を基に、10月2日に公開状況・互換性・セキュリティ情報を再確認した。
以下は初回の依存更新と後続のTypeScript更新時の記録である。
Next.js・Reactの現行版は[Next.jsの方針](#nextjs)を参照する。
実際の指定・解決バージョンは各マニフェストと`pnpm-lock.yaml`を正本とする。

| 対象 | プロジェクト指定 | lockfileの解決版・方針 |
| --- | --- | --- |
| Node.js | 24.21.0 | 前の小タスクでローカル・Web単体Dockerを確認済み、今回は維持 |
| Next.js | `^16.3.8` | 16.3.8 |
| React / React DOM | 両方`^19.3.0` | 両方19.3.0 |
| `@types/react` / `@types/react-dom` | 両方`^19.3.0` | 両方19.3.0 |
| `@types/node` | `^24.19.0` | 24.19.0、Node.jsと同じ24系を維持 |
| TypeScript | `^7.0.2` | 7.0.2、ネイティブコンパイラーを採用 |
| pnpm | 12.8.1 | 前の小タスクでローカル・Web単体Dockerを確認済み、今回は維持 |
| PostCSS | workspaceの上書き`^8.5.28`、Webの直接指定8.5.28 | Next.jsとTailwindで8.5.28を共用 |
| sharp | Next.jsの間接依存 | 0.35.5 |

`@types/node`は公開後24時間を経過した24.19.0を採用し、pnpmの待機ポリシーの例外は追加しない。
24.19.1の型定義追加は現在のWebソースで使用していないZstd圧縮のオプションであり、この更新の必須条件ではない。

Next.js・React・型定義・PostCSSの更新では、2026年10月2日に、秘密ファイル・既存の`node_modules`・`.next`・`tsbuildinfo`を含めない一時環境で更新前後を検証した。
Node.js 24.21.0・pnpm 12.8.1で型生成・型チェック・ビルドが成功し、ローカル・Web単体Dockerの1280×720の表示で文言・レイアウト・タイトル・日本語設定が一致した。
更新後のfrozen再インストールでlockfileが変わらず、macOS arm64・Linux arm64で解決版・peer条件とsharpのネイティブ読み込み・PNG生成も確認した。

Phase 6更新時は、Node.jsをルートのVolta設定とWebの`volta.extends`、Web Dockerfileで24.21.0に揃えた。
現行のNode.js版は[Node.jsの方針](#nodejs)を参照する。
pnpmの指定版はルートの`packageManager`を正本とし、ローカルでは同じ版のグローバルpnpmを、Dockerでは既存のCorepack経路を使用する。
PostCSSの上書き設定は`pnpm-workspace.yaml`に置く。
Next.jsが指定するPostCSSには、追加修正を含む8.5.28を適用する。
旧解決版8.5.14が対象となる[ソースマップ読み込みのHigh](https://github.com/postcss/postcss/security/advisories/GHSA-r28c-9q8g-f849)と[不完全な修正のMedium](https://github.com/postcss/postcss/security/advisories/GHSA-fxqj-rqcc-2cmp)は、それぞれ8.5.18・8.5.23で修正されている。

[Next.js 16.3.8](https://github.com/vercel/next.js/releases/tag/v16.3.8)は9月30日に公開され、High 1件・Medium 5件・Low 1件の修正を含む。
10月2日の調査時点では、[公式予告](https://nextjs.org/blog/upcoming-nextjs-security-release-september-2026)にある別のCritical・High各1件は後続修正待ちであり、すべて修正済みとは扱わない。
後続の対応は[10月のセキュリティ更新](#2026年10月のセキュリティ更新)を参照する。
現在の案内画面で、告知された全機能の脆弱性が悪用可能だと確認したわけではない。
sharpは、同梱librsvgの[セキュリティ修正](https://github.com/lovell/sharp/security/advisories/GHSA-wq5f-xc86-pv6w)を含む0.35.5へ解決する。
[sharp 0.35.0](https://github.com/lovell/sharp/releases/tag/v0.35.0)でinstallスクリプトは廃止されているが、`allowBuilds`は採用版の`"sharp@0.35.5": false`へ揃え、ビルド処理の一括許可は行わない。

初回の更新に伴う間接依存として、Next.jsの`@next/env`・各OS向けSWCを16.3.8、`@swc/helpers`を0.5.23へ更新した。
React DOMのschedulerは0.28.0、Node.js型定義のundici-typesは7.24.6、PostCSSのnanoidは3.3.19へ更新する。
sharpの各OS向けパッケージは0.35.5、libvips配布パッケージは1.3.4、semverは7.8.5、Wasm経路の`@emnapi/runtime`は1.11.3へ更新する。
sharpの配布構成に合わせてFreeBSD・WebContainers向けWasm経路と、Linuxのglibc・musl条件がlockfileへ反映される。
この小タスクではpnpm本体の管理情報とTypeScript 5.9.3の解決版を維持した。

Next.jsの設定では[公式の停止手順](https://nextjs.org/docs/app/guides/ai-agents#opting-out)に従い、`agentRules: false`で指示ファイルの自動生成・更新を止める。
型生成・型チェック・ビルド・更新前後の表示比較は[開発手順](testing.md#webの型チェックとビルド)に従う。

更新は「Node.js・pnpmと実行環境」「Next.js・React・型定義・PostCSS」「TypeScript」に分け、各段階で再インストール・型チェック・ビルド・既存画面の表示を確認する。
[pnpm 11](https://pnpm.io/blog/releases/11.0)・[pnpm 12](https://github.com/pnpm/pnpm/releases/tag/v12.0.0)の変更点に従い、設定の配置、Docker・開発手順とのバージョン統一、PostCSSの上書き設定を確認する。
TypeScriptは独立した小タスクで5.9.3から7.0.2へ更新した。
[Microsoftのリリース情報](https://devblogs.microsoft.com/typescript/announcing-typescript-7-0/)と[Next.jsの公式手順](https://nextjs.org/docs/app/api-reference/config/typescript#using-typescript-7)に従い、公開後の待機ポリシーを満たす安定版の`typescript`を採用する。
7系の`tsc`はネイティブコンパイラーへ処理を渡し、lockfileにはOS・CPU別の`@typescript/typescript-*`がoptional dependencyとして追加される。
別のプレビュー用npmパッケージやTypeScript 6の併用は不要であり、Node.js・pnpm・他のWeb依存関係とpnpm本体の管理情報は維持した。
調査時点の[TypeScript公式セキュリティ情報](https://github.com/microsoft/TypeScript/security/advisories)に公開されたアドバイザリーはなく、今回の更新をセキュリティ修正としては扱わない。

Next.js 16.3.8は既定でCLIによる型チェックを使用するため、`next.config.ts`・`tsconfig.json`・scripts・Dockerfileの変更は不要だった。
既存の`next-env.d.ts`によるNode.js・React・React DOMの型参照で型チェックが成功し、`compilerOptions.types`の追加も不要だった。
ローカルのmacOS arm64とWeb単体DockerのLinux arm64で、更新前後の型生成・型チェック・ビルド・表示と、更新後のfrozen再インストールを確認した。
更新後のCLIとNext.jsビルドがそれぞれのプラットフォーム用7.0.2のバイナリーを起動し、意図的な型エラーはローカルの型チェック・ビルドの両方で拒否された。
Cursorでは公式TypeScript 7拡張とワークスペース内の7.0.2を使用し、TypeScript・TSXの補完・エラー診断・定義への移動を確認した。
設定と確認手順は[開発手順](testing.md#cursorでのtypescript-7の型支援)に記録する。
7系では従来のJavaScriptコンパイラーAPI・言語サービスプラグインを使用できず、Next.js固有のエディタープラグインの診断・補完と、ビルド時の独自の診断表示は利用できない。
基本の型支援とCLIの型チェックを採用し、この制限を許容する。
型チェックやビルド全体の速度比較は未測定であり、高速化の倍率は完了判断に含めない。

互換性に問題があれば、エラーを無視する設定で通さず、原因と代替案を整理する。

### ローカルのNode.js・pnpm実行環境

Node.jsは既存のVoltaがルートの`package.json`の`volta.node`に従って選択する。
Webの`volta.extends`はルートの指定を継承する。
pnpmはグローバルに導入した12.8.1を使用し、版指定の正本は引き続きルートの`packageManager`とする。
pnpmの版を自動切り替えする構成ではないため、指定版の変更時はグローバル版も同期し、不一致は`pmOnFail: error`で検出する。
`verifyDepsBeforeRun: error`と既存のビルド許可設定も維持する。

準備・通常操作・版の確認は[開発手順](local-development.md#web用のnodejsとpnpm)を参照する。

### Python

- Python 3.14 を採用する

### PostgreSQL

- PostgreSQL 17 を採用する
- Phase 0 では PostgreSQL 18 を初期採用したが、Phase 5 開始前に Supabase を管理 PostgreSQL として採用したため、17 へ変更する

---

## 4. Docker 方針

- Docker を用いてローカル開発環境を再現可能にする
- Docker ベースイメージは Alpine ではなく slim 系を採用する
- 初期段階では軽量化よりも安定性と再現性を優先する
- フロントエンド、バックエンド、データベースを docker compose で起動できる構成を目指す

---

## 5. Python 開発方針

- Python のパッケージ管理には uv を採用する
- FastAPI ベースで API を構築する
- スクレイピング処理は Python で実装する
- 実装時は Python 3.14 対応ライブラリを前提に選定する
- Python 3.14 および利用ライブラリで非推奨の言語機能・APIは使用せず、サポートされる代替手段を採用する
- 型注釈は Python 3.14 標準の遅延評価を使用し、非推奨の `from __future__ import annotations` は使用しない
- Pydantic は v2 系を前提とする

---

## 6. フロントエンド開発方針

- Next.js は App Router 構成とする
- TypeScript を使用する
- パッケージマネージャーは pnpm を使用する
- 一覧表示、検索、共有の固定カテゴリによる絞り込みを MVP の中心機能とする

### UI部品と選定理由

| 技術 | 役割と選定理由 |
| --- | --- |
| Tailwind CSS | 慣れた方法でスタイルを調整し、画面の作り込みに時間をかけすぎないために採用する |
| shadcn/ui | 基本部品と見た目を揃え、取り込んだコードを理解・調整して保守するために採用する |
| Kibo UI | 標準部品で不足する複合UIが必要になった時に再評価する。Phase 6-2では導入を保留する |
| Oxlint / Oxfmt | lintとformatの実行方法を揃え、機能実装時の確認を再現できるようにするために採用する |

Phase 6-2ではNeutralを初期テーマとし、ライト・ダーク・システム追従と7種類の基本部品を用意する。
採用版、Server／Client境界、出典・ライセンス、独自変更と更新手順は[UI基盤](frontend-ui.md)を参照する。
既存のNode.js・pnpm・Next.js・React・TypeScriptとDockerのCorepack経路は維持する。

- UI部品は使用するものだけ取り込み、基本部品との整合、追加依存、選定理由と保守範囲を確認する。
- UI部品は無料で利用できる公開OSS部品を選び、採用時にライセンスと利用条件を確認する。
  有料AI生成サービスの契約を導入の前提にしない。
- 採用部品の出典URL、取り込み日または参照バージョン、独自変更の要点を、docsの設計文書とGit履歴で追えるようにする。
- 画面固有の処理、UI部品、Mock用データを分け、Mockの表示部品を本実装へ引き継げる構成にする。
- 画面には保存済みの固定カテゴリを使用し、取得元カテゴリの`source_categories`は表示・絞り込みに使わない。
- カテゴリの選択肢と記事の所属はAPIから取得し、フロントエンドで定義の二重管理やタイトルの再分類を行わない。
- API側はページ内の記事の所属カテゴリをまとめて取得し、記事ごとのSQL照会によるN+1を防ぐ。
  記事件数を増やしても照会回数が増えないことを実DB統合テストで確認する。
- フロントエンドは一覧レスポンスに含まれる固定カテゴリを使用し、記事ごとの追加API呼び出しを行わない。
  1回の一覧表示について、カテゴリ選択肢の取得も含め、Next.jsサーバーからAPIへの要求数がページ内の記事数に比例して増えないことを確認する。

### 一覧の取得とServer／Client境界

Phase 6-4で合意した取得設計をPhase 6-7の一覧へ実装した。
Serverの入口は`apps/web/app/(list)/page.tsx`、取得・応答検証は`apps/web/lib/press-releases-api.ts`、URL検証は`apps/web/lib/press-release-query.ts`に置く。
再試行・復旧操作・ページ遷移と下書きは`apps/web/components/press-releases/workbench.tsx`で扱い、Serverの一覧・件数表示を子として渡す。
Phase 6-8のページ送りはServerで検証した`pagination`をClientへ渡し、`apps/web/components/press-releases/pagination.tsx`から既存のURL遷移へ接続する。
Phase 6-9の通常検索・リセットも既存のURL遷移へ接続し、下書きと適用条件は`workbench.tsx`で管理する。
フォームの描画・入力エラーの関連付け・IME対応は`apps/web/components/press-releases/search-form.tsx`、日本時間の今日と暦による期間計算は`apps/web/lib/press-release-dates.ts`に置く。
URLの`parseQuery`とフォームの`validateForm`は、同じファイルの条件検証を使用し、検証した欄をフォームのエラー表示・フォーカスへ渡す。
Phase 6-12のWeb URL生成は`webQueryString`とし、`categories`のカンマ区切りと`from`・`to`を使用する。
Webの比較用整形ではカテゴリの区切りだけを表示し、検索語などのエンコードを維持する。
Serverの入口は検証済みの`Conditions`をAPI取得処理へ渡し、API取得処理内で従来のクエリ名とカテゴリの繰り返しを生成する。
要求ページは同じ条件オブジェクトから取得し、Web URL文字列の再解析に依存しない。
不正URLは一覧取得を省略して選択肢だけを取得し、正規化待ちは両APIを取得しない。
Phase 6-10のカテゴリ変更も`workbench.tsx`の既存URL遷移へ接続し、選択状態はURLから求める。
`apps/web/components/press-releases/category-filters.tsx`はカテゴリの描画・上限の案内・操作可否を担当し、取得・履歴・検索下書きの更新は行わない。
未定義slugの個別解除も同じカテゴリ変更処理を使用し、変更のない選択集合や20指定超過では遷移しない。
カテゴリ指定数の上限は`apps/web/lib/press-release-values.ts`の`MAX_FIXED_CATEGORY_COUNT`に置き、URL検証・操作ガード・UI判定と説明文で共有する。
同じファイルにカテゴリslug長の`MAX_FIXED_CATEGORY_SLUG_LENGTH`とキーワード長の`MAX_SEARCH_KEYWORD_LENGTH`を別々に定義し、判定とエラー文言で共有する。
カテゴリslug長はAPI応答の検証にも使用し、数値が同じでも意味の異なる契約は結び付けない。
同じ契約値の表示件数`LIST_PAGE_SIZE`と最大ページ番号`MAX_LIST_PAGE`も共有し、URL検証・API応答検証・ページ送りの判定と説明文を揃える。
表示範囲は検証済みの`pagination.page_size`から計算し、API由来のページ情報を使用する。
狭い画面のJavaScript判定は`apps/web/lib/press-release-layout.ts`の`NARROW_SCREEN_QUERY`で共有し、ドロワー・ページ送り完了時のフォーカスで同じ境界を使う。
CSSのメディア条件は同じ768pxの境界を宣言し、APIの値の定義と画面配置の定義は分ける。
FastAPIが入力検証・検索・DB取得を担当し、Next.jsサーバーが`GET /press-releases`と`GET /fixed-categories`を共通の取得方針で呼び出す。
ブラウザはキーワード・日付の下書き、カテゴリ操作、URLへの反映、テーマ・文字サイズ・ドロワーを担当する。
一覧の取得・描画はServer側を基本とし、入力状態と操作に必要な部分だけをClient側へ置く。
検索をFastAPIへ集約し、入力中の値と取得結果の描画を分けるためにこの境界を採用する。

- 両APIを並行取得し、各応答の成功・失敗を個別に確定させる。
  両方の確定後に表示し、片側の失敗で成功したもう一方を破棄しない。
- 両APIへ`cache: "no-store"`を指定する。
  戻る／進むでは取得済みの画面の再利用を許容し、明示的な検索・再読み込み・再試行では再取得する。
- 各APIの通信開始からレスポンス本文の読み取り完了までの期限は10秒とする。
  値は取得処理内の`API_REQUEST_TIMEOUT_MS`に置き、同じ数値の最大ページ番号とは別の契約として扱う。
  超過した通信を中断して、そのAPIの取得失敗として扱い、成功したもう一方の結果を保持する。
  10秒は合意した初期値であり、実環境の応答時間を測定した結果ではない。
- 通信の期限超過はNext.js側の取得失敗であり、FastAPIの既存500・503応答へ置き換える契約を追加しない。
  自動再試行は行わず、利用者の再試行で両APIを取得し直す。
- 1回の取得単位でNext.jsからFastAPIへの要求は最大2回とする。
  記事ごとの取得、未分類・最古日・保存データ全体の有無を調べる追加要求を行わない。
- 連続操作では現在のURLと取得処理に対応する結果だけを表示する。
  同じURLでの再検索・再試行も区別し、古い取得結果で新しい結果や下書きを上書きしない。

接続先はサーバー専用の`PRESSWATCH_API_BASE_URL`で固定し、URLクエリやブラウザから選ばせない。
DB資格情報をNext.jsへ渡さず、未設定・不正な接続先は取得失敗として表示する。
HTTP／HTTPS、userinfoなし、クエリ・fragmentなしの接続先だけを使用し、APIのリダイレクトを追わない。
応答の型・日付・件数・カテゴリ・HTTP／HTTPSの詳細リンクを検証し、内部例外やAPIのエラー本文を画面・ログへ出さない。
一覧ルートは動的取得とし、ビルド時にAPIへ接続しない。
`loading.tsx`は一覧のroute group内に限定し、development専用ページのproductionでのHTTP 404を維持する。

Serverでの取得とキャッシュは[Next.jsのデータ取得](https://nextjs.org/docs/app/getting-started/fetching-data)と[fetch](https://nextjs.org/docs/app/api-reference/functions/fetch)、履歴と再取得は[useRouter](https://nextjs.org/docs/app/api-reference/functions/use-router)を参照する。
10秒の期限は本文読み取りを含む標準の中断機構で実装し、取得ライブラリの追加を前提にしない。
URL・下書きの復元、ローディング、片側失敗、再試行、空状態は[一覧の操作・状態仕様](frontend-ui.md#一覧の操作状態仕様)に従う。

### 開発・検証の順序

- 依存関係の更新とUI基盤の導入後に、固定データのMockでPC上の見た目を確認する。
  スマートフォン専用の作り込みはPhase 6の完成条件に含めない。
- Mock確認後に操作・API設計を記録・合意し、Oxlint・Oxfmtと検証基盤を整えてから機能を実装する。
- Phase 6のlint・formatはフロントエンドを対象とし、既存Markdownの書式を変更しない。
  Oxfmt導入時は共有設定の`ignorePatterns`に`**/*.md`を指定し、CLI・CIの対象パスもフロントエンドに限定する。
  Markdownの行末空白を許容する`.gitattributes`はGitの検査用であり、Oxfmtの除外設定や保存時設定とは別に維持する。
- Cursorでは公式Oxc拡張からプロジェクト内のOxlint・Oxfmtを利用し、lintとformatのルールをエディター・CLI・CIで共通に参照する。
  診断表示、保存時の整形、任意のlint自動修正を区別して設定・確認し、他言語の既存設定を維持する。
  Oxcを既定のフォーマッターに指定する場合はJavaScript・JSX・TypeScript・TSXの言語別設定とし、全言語へ一括適用しない。
  Markdownの保存時整形と末尾空白の削除を無効にし、Oxfmt導入後も末尾2スペースによる強制改行が残ることを確認する。
  [Oxlint](https://oxc.rs/docs/guide/usage/linter/editors)・[Oxfmt](https://oxc.rs/docs/guide/usage/formatter/editors)の公式手順を基に連携を確認し、導入後の設定・実行手順を[テストと検証](testing.md#webのlintformatとcursor連携)に記録する。
- Oxlint 1.87.0・Oxfmt 0.72.0をルートの開発依存とし、共有設定を一つずつ置く。
  保存時のlint自動修正は無効とし、formatはimport・package.jsonキー・Tailwindクラスの並べ替えを行わない。
- 画面テストはPlaywright 1.63.0のChromiumをWebの開発依存へ置く。
  developmentのMock確認とproductionの公開ガード確認をprojectごとに分け、対象ファイルと接続先を指定する。
  ブラウザーはプロジェクト専用領域へ取得し、既存サーバーを再利用せずループバック限定で起動・終了する。
  [Next.jsの公式手順](https://nextjs.org/docs/app/guides/testing/playwright)を基に、API応答を制御した画面テストと実API・DBとの結合確認を分ける。
  Server側取得の応答制御には検証用HTTPサーバー等を用い、ブラウザー側のリクエスト差し替えだけで検証済みとしない。
- 型チェック・lint・format確認・ビルド・画面テストをCIへ追加し、既存Python CIとの実行範囲と省略経路を確認する。
  Web専用workflowで共通scriptsを使い、変更判定の失敗・不正出力を失敗として扱う。
  実行・省略の証拠は対象SHA・step・理由で確認し、ローカル検証と実CIを区別する。
  必須チェック設定の変更は、workflowの実装・動作確認と分けて扱う。

作業項目と進捗は[Phase 6のタスク](tasks.md#phase-6-フロントエンド実装)を参照する。
検索・カテゴリ操作・URL状態・取得方針はPhase 6-4で設計し、上記の設計と[公開APIの契約](requirements.md#26-api)に沿ってPhase 6-7〜6-10で実装した。
Phase 6-11では実APIの連続操作と応答制御の自動確認を実施した。
本人確認で受けたUI調整と記事リンクの別画面化を反映し、条件保持を含む最終再確認を問題なしで終えた。
検証結果と残る範囲は[結合確認の記録](testing.md#phase-6-11の結合確認と文書点検)を参照する。

---

## 7. データベース方針

- 管理 PostgreSQL には Supabase を採用する
- Supabase とローカル開発環境では PostgreSQL 17 を使用する
- Python アプリケーションからのDB接続には SQLAlchemy + psycopg を採用する
- ORM には SQLAlchemy を採用する
- マイグレーション管理には Alembic を採用する
- PostgreSQL ドライバには psycopg を採用する
- FastAPI から `DATABASE_URL` を使って PostgreSQL へ接続する既存の構成を維持する
- Supabase への接続には、継続稼働する FastAPI と Alembic migration に適した Direct connection を使用する
- Supabaseへの接続では`sslmode=verify-full`と明示したCAを使い、証明書とホスト名を検証する
- Phase 5 の最初の読み取り API では Supabase SDK、Data API、Auth を利用しない
- Phase 3 初期では、報道発表の原本に近いデータを `press_releases` に保存することを優先する
- `press_releases.source_url` には、環境省の報道発表詳細ページURLを保存し、一意制約で重複登録を防ぐ
- `source_categories` は環境省ページから取得した分類情報として保持し、PressWatch 独自カテゴリとは分けて扱う
- PressWatch 独自カテゴリは、旧 Topics Checker で使用していたCSVを初期データとする共有の固定カテゴリとして扱う
- 旧CSVの水質カテゴリは、2024年以降の報道発表を確認した結果に基づき、水道、環境水、排水へ分ける
- 固定カテゴリは、カテゴリ定義、分類キーワード、報道発表との多対多分類結果を別テーブルで管理する
- 初期データは責務を分けた2つのCSVで管理し、専用seed CLIから取り込む
- 分類は正規化したタイトルへの部分一致で行い、結果をDBへ保存する
- 固定カテゴリの初期データと分類設計の詳細は `docs/fixed-categories.md` を参照する
- ブックマーク、ユーザー登録、ユーザー定義カテゴリはMVP後に設計する
- 初期段階では、MVPに必要な最小限のテーブル構成とする
- マイグレーションは Alembic で管理し、アプリケーション起動時の `metadata.create_all()` には頼らない
- DB接続情報は環境変数から読み込む
- `.env` や秘密情報を含みうるファイルは原則読まない。確認が必要な場合も、理由を添えてユーザーの許可を得てから読む

### DB周りの採用理由

- Supabase は PostgreSQL と将来の認証基盤を一つのサービスで扱え、インフラの学習範囲を抑えながら段階的に導入しやすい
- SQLAlchemy は FastAPI と組み合わせた利用例が多く、ORM と Core の両方を使い分けやすいため、MVP 以降の検索・ページネーション・保存処理を段階的に育てやすい
- Alembic は SQLAlchemy のメタデータと連携しやすく、テーブル定義の変更履歴をレビュー可能なマイグレーションとして残せる
- psycopg は PostgreSQL 向けの標準的な Python ドライバであり、SQLAlchemy から利用しやすい

### DB責務分割方針

- API route や scraper から SQLAlchemy model を直接操作しない
- DB操作は repository 層に閉じ込める
- API schema / 入出力DTOは Pydantic で定義し、DB model と分ける
- scraper の `PressRelease` は取得結果を表す型として扱い、DB model と直接同一視しない
- スクレイピング結果を保存する処理では、変換関数または service 層を挟む
- `source_url` の一意制約をDB側に置き、repositoryで`ON CONFLICT (source_url) DO NOTHING`による一括INSERTを行う
- serviceは入力内の同一URLをまとめ、最大1,000件ずつrepositoryへ渡し、保存件数とskip件数を集計する

### DB実装状態と未対応範囲

- Supabase PostgreSQLへはDirect connectionで同期版SQLAlchemy + psycopgから接続する
- ローカルのDocker ComposeにはPostgreSQL 17を使い、スキーマはAlembic migrationで管理する
- 固定カテゴリ3テーブルはmigration `a51eab6808f3`で追加し、カテゴリ・キーワード定義は専用seed CLIで登録する
  migration・seedを適用したことと、保存済み実データを投入・再分類したことは区別する
  保存済み実データのSupabaseへの投入・再分類と限定配置での動作確認は完了し、[適用・確認状況](supabase-data-import.md#限定配置の適用と確認状況)に確認範囲を記録している
  取得ジョブはRailwayの`fetch-job`に配置し、APIと分けた保存用ロールで差分取得を定期実行する
  同じDBへ接続する定期取得管理コマンド同士を排他する
  記事取得・保存コマンドの直接起動、seed、再分類は排他の対象外なので、同じDBへの書込み作業が重ならないように調整する
  取得ジョブは失敗時に自動再試行しない
  実行時刻や保存結果の確認は[定期取得ジョブの運用](scheduled-fetch.md)を参照する
- 実環境の適用revision・記事件数・カテゴリ定義・権限は、変更前に読み取りで確認する
  限定配置の接続・権限と検証手順は[デプロイ構成と運用計画](deployment.md#限定配置のdb接続)、実データの検証手順は[開発手順](data-operations.md#supabaseへ進む条件)を参照する
- Data APIは利用せず、`anon`・`authenticated`が`public.press_releases`のSELECT権限を持たない状態を配置条件とする
  既存テーブル・列の実効権限に加え、新規テーブルへ適用されるデフォルト権限も確認する
  Data APIやSupabase Authの採用時、権限やmigrationの変更時、SupabaseプロジェクトやDBの再作成時、公開前には再確認する
  Data API無効時のPostgRESTログ連発は、既存の保護を維持する[確認・回避策・解除手順](deployment.md#data-api無効時のpostgrestログ抑制)に従って扱う
- SQLAlchemy は同期版から始める
- Phase 3 初期では保存処理、重複防止、マイグレーションの見通しを優先し、async SQLAlchemy は高並行アクセスや非同期I/Oの必要性が明確になった段階で再検討する
- DB接続設定は `apps/api/src/press_watch_api/config.py` で `DATABASE_URL` を環境変数から読み込む
- SQLAlchemy の Engine / sessionmaker は `apps/api/src/press_watch_api/db.py` でDB利用時に遅延初期化し、プロセス内で再利用する
- Docker Compose 内の接続URLは `postgresql+psycopg://presswatch:${POSTGRES_PASSWORD}@db:5432/presswatch` を基本形とする
- ローカルPCから直接接続する場合は `127.0.0.1:5432` を使い、Compose の `db` サービスはこのポートをローカルPCに限定して公開する
- 通常の保存処理では、`source_url` が既存なら重複登録せずスキップする
- `source_url` の競合以外の制約違反は失敗として扱い、呼び出し元でトランザクション全体のrollbackを試みる
- 通常の差分取得では `source_url` の一致だけを確認し、保存済みレコードの内容は更新しない
- 既存データの修正検知は、通常の差分取得とは分け、メンテナンス用フルスキャンとして MVP後に再検討する
- 週次フルスキャンや再照合モード、`last_seen_at`、`content_hash`、変更履歴の保存は、実運用で過去データ修正の検知が必要になった時点で検討する
- 初期実装では、既存データを自動上書きするよりも重複登録を避けることを優先する
- `source_categories` は初期実装では PostgreSQL の `text[]` として保存する
- 過去ページではカテゴリ表示がない報道発表が存在するため、`source_categories` は NULL を許容する
- scraper の `source_categories` が空の場合は、保存用 DTO への変換時に `None` へ正規化し、DB には NULL として保存する
- `source_categories` にカテゴリ名以外の属性を持たせる必要が出た場合は、別テーブル化または `jsonb` 化を後続フェーズで検討する
- PressWatch独自の固定カテゴリは`press_releases`へ列を追加せず、固定カテゴリ用のマスター、キーワード、分類結果テーブルへ分ける
- 固定カテゴリのAlembic migrationはスキーマ変更だけを扱い、初期データ取込は専用seed CLIへ分ける
- 新規報道発表は保存処理と同じトランザクション内で分類し、既存報道発表は専用CLIで再分類する
- `fetched_at` / `created_at` / `updated_at` などの時刻は UTC 基準で保存する
- `fetched_at` は環境省ページからデータを取得した日時として扱い、DB行の作成・更新日時とは分ける
- 初回保存時は `created_at` と `updated_at` に同じ時刻が入る想定とする
- `updated_at` はユーザー操作による編集日時ではなく、環境省サイト上の修正などを検知して保存済み行を更新した日時として扱う
- SQLAlchemy model では `DateTime(timezone=True)` を使い、UTC への統一は保存処理で timezone aware な UTC datetime を渡すことで担保する
- 時刻をユーザーに表示する必要が出た場合は、表示層で日本時間などのローカルタイムへ変換する
- MVP の主な表示対象は公開日 `published_at` であり、取得時刻は主に定時実行、差分取得、保存状況確認、調査用のメタデータとして扱う
- scraper 取得結果から API 側 DTO へ変換し、repository / service 経由で保存する処理は Phase 3 で用意済み
- Phase 4 では、scraper CLI の取得結果をDBに保存する記事取得・保存コマンドを実装済み
  手動での実行、初回全件取得、通常の差分取得に対応
- メンテナンス用フルスキャンは MVP後の改善候補とする
- Phase 7では差分取得の定期実行を設定し、運用者が実行結果と失敗を確認できるようにした
- 実行履歴の検索、長期保存、再試行管理などの本格的な運用機能はMVP後に検討する

### マイグレーション方針

- Alembic の設定と migration ファイルは `apps/api` 配下に置く
- `target_metadata` は `press_watch_api.models.base.Base.metadata` を使う
- Autogenerate でSQLAlchemy modelを認識できるように、Alembicの`env.py`では`press_watch_api.models`パッケージをimportする
- 初版 migration は `press_releases` テーブルと `source_url` の名前付き一意制約に限定する
- 初版 migration では `source_categories` を NULL 許容にする
- 初版 migration では `updated_at` 自動更新用の PostgreSQL トリガーは作らない
- DB 直接更新でも `updated_at` を必ず更新する要件が出た場合は、後続 migration でトリガー追加を検討する

詳細は `docs/db-migrations.md` に整理する。

### API 側の配置方針

一覧API、記事の取得・保存、固定カテゴリの管理に関わる主なファイルを抜粋する。

```text
apps/api/src/press_watch_api/
├── config.py
├── db.py
├── db_tls.py
├── dependencies.py
├── http_errors.py
├── commands/
│   ├── fetch_and_save_env_press.py
│   ├── run_fetch_job.py
│   ├── _fetch_arguments.py
│   ├── _scraper_cli.py
│   ├── _scraper_process.py
│   ├── _job_connection.py
│   ├── _job_lock.py
│   ├── _job_supervisor.py
│   ├── seed_fixed_categories.py
│   └── reclassify_fixed_categories.py
├── models/
│   ├── fixed_category.py
│   └── press_release.py
├── routers/
│   ├── fixed_categories.py
│   └── press_releases.py
├── schemas/
│   ├── error.py
│   ├── fixed_category.py
│   ├── press_release.py
│   └── press_release_create.py
├── repositories/
│   ├── fixed_category.py
│   └── press_release.py
└── services/
    ├── fixed_category_csv.py
    ├── fixed_category_seed.py
    ├── fixed_category_classification.py
    ├── fixed_category_reclassification.py
    ├── known_release_urls.py
    └── press_release_save.py
```

- `commands/` には手動取得・定期取得・固定カテゴリ管理のCLIを置く。
  取得条件は `_fetch_arguments.py` で共有し、scraperの起動準備と入出力は `_scraper_cli.py`、子プロセスの制御は `_scraper_process.py` が担う。
  定期取得では、DB接続の設定、ロックの保持、プロセス管理を別々のモジュールに分ける。
  `run_fetch_job.py` の `main()` は、接続確認や記事取得で使った一時CA証明書の後始末を終えてから最終結果を報告する。
- `models/`: SQLAlchemy model を置く
- `dependencies.py`: HTTPリクエストごとのDB Sessionの生成と終了を扱う
- `http_errors.py`: DB関連例外のHTTP応答への変換、固定診断の出力、読み取りAPIで共有するOpenAPIエラー応答定義を扱う
- `routers/`: FastAPIのpath operationとAPIレスポンスの組み立てを置く
- `schemas/` では、一覧APIの応答を `press_release.py`、保存用DTOと入力の正規化を `press_release_create.py` に分ける。
- `repositories/`: DB操作を置く
- `services/` では、差分取得に使う既知URLの取得と、取得結果の保存・新規記事の分類を分ける。
  固定カテゴリの初期登録とタイトル分類は `fixed_category_csv.py` でCSVの読み込みと検証を共有し、DBとの照合はそれぞれの用途に合わせて行う。

### SQLModel の扱い

- SQLModel は今回は採用しない
- 現時点では、SQLAlchemy model と Pydantic schema / DTO を明示的に分け、永続化責務と入出力責務の境界を分かりやすく保つことを優先する
- 将来、SQLModel によって型定義の重複を減らす価値が大きくなった場合は再検討する
- 将来のリプレースに備え、API route、scraper、DB model を直接結合せず、repository 層、service 層、変換関数を境界として扱う

---

## 8. 初期ディレクトリ構成方針

以下のようなモノレポ構成を想定する。

```txt
press-watch/
├── README.md
├── docs/
│   ├── project-overview.md
│   ├── requirements.md
│   ├── tasks.md
│   └── tech-stack.md
├── infra/
│   ├── docker/
│   └── compose.yml
├── apps/
│   ├── web/
│   └── api/
├── packages/
│   └── scraper/
└── .gitignore
```

- `docs`: プロジェクトドキュメント
- `infra`: Docker 関連設定やインフラ補助ファイル
- `apps/web`: Next.js アプリケーション
- `apps/api`: FastAPI アプリケーション
- `packages/scraper`: スクレイピング処理

---

## 9. 今後の見直し対象

### Phase 7のデプロイ・運用構成

Web・API・取得ジョブをRailwayに配置し、DBにはSupabase PostgreSQLを使う。
APIは内部用で、Webから呼び出す。
差分取得はRailway Cronで1日2回実行する。
将来はSupabase Authとユーザー別ブックマークを検討するが、今回のMVP実装には含めない。

限定配置の構成・閲覧制限・DB接続・費用確認と、配置・検証・停止の手順は[デプロイ構成と運用計画](deployment.md)を正本とする。

### 引き続き見直す項目

以下は、今後のタスクで決定する項目、または必要に応じて見直す項目である。

- 公開APIのリクエスト数を制限する方式
- CI/CD 構成
- 本番向け Docker 最適化
- スクレイピング対象の拡張
- AI 要約機能の追加
- Supabase Auth と RLS を利用する範囲

---

## 10. 開発上の前提

- 実装は AI を活用して進める
- 要件定義、設計判断、レビュー、修正指示は開発者本人が担う
- 一度に大きく実装せず、小さな単位で差分確認しながら進める
- まずは PressWatch の MVP 完成を優先する

本番用Dockerは[構成・検証手順](production-docker.md)を参照する。
