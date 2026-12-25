# ローカル開発手順

リポジトリルートから実行します。
アプリ全体を試す場合は、下記のDocker接続先と設定ファイルを準備してから[Docker Compose](#docker-compose-で全体を起動する)に進みます。
検索やページ送りは[合成データの確認](#合成データで検索と絞り込みを試す)に進みます。

## 前提ツール

全体の起動にはDockerとDocker Composeを使用します。
ホストでWebを起動する場合はNode.jsとpnpm、APIとscraperには各プロジェクトの指定に合うPythonとuvを用意します。

### ホストでの依存取得と実サイトへの接続

依存を取得する前に、実行するシェルで`uv --version`を確認します。
Dockerfileと隔離検証では、[認証局証明書](https://github.com/astral-sh/uv/security/advisories/GHSA-hq85-5cpj-mr62)と[ZIPの検証](https://github.com/astral-sh/uv/security/advisories/GHSA-vjvj-3m3f-fgmm)の両方を修正したuv 0.13.11を使用しています。
ホストのuvが未修正、または修正の有無が不明な場合は、そのまま依存を取得せず、修正版を用意した隔離環境を使います。
uvがOSや外部の証明書を使用する場合は、その信頼対象も確認し、確認できない場合は検証済みの隔離環境を使用します。

実サイトからの取得を開始・再開する前には、scraperを実行するPythonの[証明書の参照先](https://docs.python.org/3.14/library/ssl.html#ssl.get_default_verify_paths)も確認します。
DockerのuvやAPIのcertifiを更新しても、ホストのscraperが使うPython標準の信頼ストアは変わりません。
実行時と同じ環境で`ssl.get_default_verify_paths()`を使い、`SSL_CERT_FILE`・`SSL_CERT_DIR`による指定を含め、有効なCAファイルと証明書ディレクトリを調べます。
[読み込み済みのCA一覧](https://docs.python.org/3.14/library/ssl.html#ssl.SSLContext.get_ca_certs)には、ディレクトリ内の未使用の証明書が表示されないことがあります。
`emSign ECC Root CA - G3`を信頼している場合や、信頼対象から外れていることを確認できない場合は、実サイトへの接続を見合わせます。

## Web用のNode.jsとpnpm

Node.jsとpnpmの指定はルートの[package.json](../package.json)で確認します。
Node.jsは[Volta](https://docs.volta.sh/guide/getting-started)で選択し、pnpmは[導入手順](https://pnpm.io/installation)に従って指定版を用意します。
セットアップ後、ルートと `apps/web` で `node --version` と `pnpm --version` を確認してください。
既存のpnpmを更新する場合は、プロジェクトの版指定を書き換えないようリポジトリの外で更新します。

## ローカルDocker接続先

接続先に使うcontext名と実際のendpointを確認します。
ローカルで使用する既知のUnix socketを照合できた場合だけ起動します。
リモートや不明な接続先では操作を止めます。
例の `your-local-context` はDocker DesktopやローカルDocker Engineで確認したcontext名に置き換えます。

```bash
env -u DOCKER_HOST -u DOCKER_CONTEXT docker context ls
PW_DOCKER_CONTEXT="your-local-context"
PW_DOCKER_ENDPOINT=$(env -u DOCKER_HOST docker context inspect "$PW_DOCKER_CONTEXT" \
  --format '{{.Endpoints.docker.Host}}')
printf '%s\n' "$PW_DOCKER_ENDPOINT"

pw_check_docker() {
  case "${PW_DOCKER_ENDPOINT:-}" in
    unix:///*) ;;
    *) printf '確認済みのローカルUnix socketを指定してください。\n' >&2; return 1 ;;
  esac
  test "$(env -u DOCKER_HOST docker context inspect "${PW_DOCKER_CONTEXT:?}" \
    --format '{{.Endpoints.docker.Host}}')" = "$PW_DOCKER_ENDPOINT"
}
```

## 用意するファイル

通常の開発コンテナはリポジトリ全体をマウントします。
本番用設定やバックアップが残る場合はそれらを含まない別のチェックアウトを使い、既存資料は保全します。
ホスト側でWebを起動する場合も、Next.jsが設定ファイルを自動で読み込むため、本番用設定を置いていないチェックアウトを使います。
開発専用設定はリポジトリ外の所有者だけがアクセスできる場所に置き、アクセス権限を600にします。

設定ファイルには `POSTGRES_PASSWORD` を設定します。
新規に値を作る場合は、同名のDBボリュームが存在しないことを確認します。
新規の空DBでは、パスワードマネージャーなどで作った十分に長いランダム値を使います。
文字は英数字、ハイフン、アンダースコアから選びます。
Composeはこの値を接続URLへ直接組み込みます。
既存データボリュームを使う場合は、対応する既存の開発用パスワードを使います。
通常起動と手動取得の両方で使える文字は、半角英数字、ハイフン、アンダースコア、ピリオド、チルダです。
資格情報が不明、またはこれら以外の文字を含む場合は、接続方法を確認し、既存の `.env` やDBパスワードは保全します。
設定値は権限を絞ったファイルに記入し、コマンドや履歴へ貼り付けません。

## Docker Compose で全体を起動する

対象のDocker context、既存コンテナとデータボリューム、待受けポートを確認します。
別のチェックアウトから起動する場合もCompose project名は `press-watch` です。
同じprojectの既存リソースを使う場合は、所有元とマウント元を確認してから操作します。
確認には、秘密値を出力せずに名前・マウント元だけを照合できるDockerのフィルターや出力形式を使います。
異なるチェックアウトに属する既存コンテナや、対象サービス以外が使用中のポートを見つけた場合は停止します。

```bash
PW_DEV_ENV_FILE="/absolute/private/presswatch-development.env"
pw_compose() {
  pw_check_docker || return 1
  env -u DOCKER_HOST -u POSTGRES_PASSWORD -u COMPOSE_ENV_FILES -u COMPOSE_REMOVE_ORPHANS \
    docker --context "${PW_DOCKER_CONTEXT:?}" compose \
    --project-name press-watch --env-file "${PW_DEV_ENV_FILE:?}" -f infra/compose.yml "$@"
}
pw_compose ps -a
```

対象を確認し、問題がなければ起動します。

```bash
pw_compose up --build -d --wait
```

Webの`node_modules`は名前付きボリュームに保存されるため、`--build`でイメージを作り直しても、既存ボリュームには以前の依存関係が残ることがあります。
依存更新後にWebが起動しない場合は、`pw_compose logs --tail=50 web`で依存関係の不一致がないか確認します。
更新後の依存関係をDockerで検証する場合は、[Web単体の検証手順](testing.md#webの型チェックとビルド)に従い、秘密ファイルや既存の依存・生成物を含まない一時コピーからビルドし、既存ボリュームをマウントせずに起動します。

同じシェルで、確認・停止まで `pw_compose` を使います。
初回の空DBに限り、接続先に既存データがないことを確認して、順番に実行します。
各コマンドが成功したことを確認してから次へ進みます。
既存DBは[適用状況と対象を確認](db-migrations.md#実行方針)し、適用済みの手順は省略します。

```bash
pw_compose exec api uv run --locked --no-env-file alembic upgrade head
pw_compose exec api env PYTHONPATH=src uv run --locked --no-env-file python -m press_watch_api.commands.seed_fixed_categories
```

## 起動状態と疎通を確認する

```bash
pw_compose ps
curl --fail http://127.0.0.1:8000/health
curl --fail http://127.0.0.1:8000/fixed-categories
curl --fail http://127.0.0.1:8000/press-releases
```

初回は固定カテゴリ10件、記事0件を確認し、ブラウザーで `http://localhost:3000/` を開いて取得エラーがなく空の一覧を表示できることを確認します。
Webの公開ポートはループバック限定です。
コンテナ内のNext.js開発サーバーで開発用の自動更新が働くよう、ブラウザーでは `localhost` を使います。
ヘルスチェックはプロセスの応答を確かめるために使います。
一覧が失敗する場合は対象DB・migration・seedを確認し、必要に応じて `pw_compose logs api --tail=50` を確認します。
ログや展開済みの接続設定を共有する際は秘密値を含めません。

## 停止する

```bash
pw_compose down
```

停止後にポートが解放されたことを確認します。
通常の停止ではPostgreSQL 17の`postgres17_data`を保持します。
旧PostgreSQL 18の`postgres_data`が残っている場合は、そのまま保持します。
DBの初期化やボリューム削除が必要な場合は、対象と影響を別途確認してください。

## フロントエンドを単体で起動する

```bash
pnpm install --frozen-lockfile
pnpm dev:web --hostname 127.0.0.1
```

APIなしで画面の状態を確認するには[開発用Mock](#一覧mockの確認)を開きます。
製品の一覧を表示する場合は、Webを起動するプロセスに `PRESSWATCH_API_BASE_URL` を設定します。
同じホストで動くAPIの場合は、確認済みのループバックURLを指定します。

## 合成データで検索と絞り込みを試す

1. DockerとCompose、Node.js・pnpm、Python・uvを用意します。
   [専用検証DBの準備](testing.md#phase-6の接続検証用postgresql-17)でDocker接続先を確認し、初回は検証用設定ファイルを作ります。
   既存の検証用DBがある場合は対応する設定ファイルを指定します。
2. [専用コンソールを開き](testing.md#専用環境で既存コマンドを実行する)、[初回準備・再利用](testing.md#初回準備実api確認再利用)に進みます。
   初回は専用DBにmigration・カテゴリ・合成記事62件を適用し、再利用時は既存データを照合してから専用APIを起動します。
3. 専用APIのPythonコンソールを開いたまま、別のターミナルのリポジトリルートで次を実行します。

```bash
pnpm install --frozen-lockfile
PRESSWATCH_API_BASE_URL=http://127.0.0.1:8001 pnpm dev:web --hostname 127.0.0.1 --port 3108
```

`http://127.0.0.1:3108/` を開き、1ページ目50件・2ページ目12件、キーワード「大気」での検索と固定カテゴリの絞り込みを確認します。
確認後はWebを終了し、[専用DB・APIの停止手順](testing.md#停止再起動と確認実績)に従います。

## API を単体で起動する

DBを使わず起動だけを確認する場合は、次を実行します。

```bash
(cd apps/api && env -u DATABASE_URL uv run --locked --no-env-file fastapi dev src/press_watch_api/main.py --host 127.0.0.1 --port 8000)
```

別のターミナルから `curl --fail http://127.0.0.1:8000/health` で確認します。
一覧の確認には準備済みDBへの接続が必要です。
通常のローカル作業は[Compose](#docker-compose-で全体を起動する)、合成データでの確認は[専用検証DB](testing.md#phase-6の接続検証用postgresql-17)を使います。

## 一覧Mockの確認

[Web単体の起動手順](#フロントエンドを単体で起動する)でループバック限定の開発サーバーを起動し、`http://127.0.0.1:3000/mock`を開く。
別ポートを指定した場合は、そのポートへ読み替える。
Mockはdevelopment限定で、productionでは404になる。
Phase 6-3の検証は、秘密ファイル・既存依存・生成物を含まない一時コピーで行う。
採用した画面構成は[一覧UIの採用方針](frontend-ui.md#一覧uiの採用方針)を参照する。

- 「表示状態」で通常・ローディング・取得失敗・データなし・検索結果なしを切り替える。
- ライト／ダーク、標準／大きめ文字、長いタイトル・カテゴリ名、カテゴリなしの表示を確認する。
- キーワード・公開日は検索ボタン、カテゴリは選択時にヘッダーの条件表示が更新される。
  カテゴリ変更では未検索の入力値を反映しない。
  検索リセットは入力欄と適用済みのキーワード・公開日だけをクリアし、カテゴリ全選択・全解除はカテゴリだけを変更する。
  ドロワー内で解除しても閉じず、それぞれ他方の条件を維持することを確認する。
  一覧・件数・ページ位置・URLは固定のままで、実際の絞り込みは行わない。
- PCの固定サイドバー・ヘッダーと一覧スクロール、狭い画面のドロワー、検索条件詳細の開閉を確認する。
  幅767／768px、低い画面高さ、拡大表示でも内容に届くことを確認する。
- Tab・Space・Enter・Escape、フォーカス表示、ツールチップ、ブラウザ・サーバーのエラーを確認する。

テーマは再読み込み後も保持し、文字サイズは標準へ戻る。

## Markdownの書式とエディター設定

既存Markdownの段落、一文一行、末尾2スペースによる強制改行を維持します。
Gitの空白検査は`.gitattributes`、EditorConfig対応エディターの保存時の空白削除は`.editorconfig`で設定します。
`.editorconfig`では`[*.md]`の`trim_trailing_whitespace = false`でMarkdownの末尾空白を残し、他のファイルの末尾空白削除は維持します。
設定の意味は[EditorConfigの公式仕様](https://editorconfig.org/#supported-properties)を参照してください。

Cursorでは、既存の`.vscode/settings.json`へ次の言語別設定を追加します。
既存のキーは残し、`[markdown]`がある場合はその中へ統合します。

```json
{
  "[markdown]": {
    "files.trimTrailingWhitespace": false,
    "editor.formatOnSave": false
  }
}
```

`.vscode/`はGit管理外のため、この設定は各開発環境で追加してください。
この設定はMarkdownの保存時整形と末尾空白削除を無効にし、明示的な手動整形の禁止は行いません。
末尾2スペースを含む検証用Markdownを保存し、スペースが残ることとプレビューの強制改行を確認します。

Oxlint 1.87.0・Oxfmt 0.72.0をルートの開発依存へ置き、CLI・CIはルートの`.oxlintrc.json`・`.oxfmtrc.json`を明示して参照します。
Phase 6ではフロントエンドを対象とし、Oxfmtの共有設定の`ignorePatterns`に`**/*.md`を指定してMarkdownを除外します。
CLI・CIの対象パスもフロントエンドに限定し、CursorでOxcを既定のフォーマッターに指定する場合はJavaScript・JSX・TypeScript・TSXの言語別設定にします。
導入時は、エディター・CLI・CIで同じ除外設定が参照され、Markdownが整形・チェック対象に含まれないことを確認します。
除外設定はOxfmtの設定ファイルごとの範囲に適用されるため、設定を階層ごとに分ける場合は各設定でMarkdownの除外を維持します。
リポジトリルートと`apps/web`からの実行、Markdownファイルの明示指定でも除外が効くことを確認します。
除外対象だけを指定した検証では、「対象ファイルなし」による終了と整形失敗を区別し、元の内容が変更されていないことを確認します。
`.gitattributes`と`.editorconfig`だけではOxfmtの整形対象を制御できません。
詳細は[Oxfmtの除外設定](https://oxc.rs/docs/guide/usage/formatter/ignore-files)と[エディター設定](https://oxc.rs/docs/guide/usage/formatter/editors)を参照してください。

採用版のCLIとLSPでは、Markdownが除外され、TypeScriptの書式違反を検出できることを確認しました。
当時の比較条件と診断結果は[導入時の検証記録](https://github.com/64-HiroByte/press-watch/blob/9cb5dda/docs/local-development.md#markdownの書式とエディター設定)を参照してください。

採用版CLIの除外確認と[Cursorでの実保存・プレビューの確認](testing.md#webのlintformatとcursor連携)に加え、[PR #102とマージ後pushの実CI](testing.md#実行経路と省略経路の確認状況)で共通設定を使うformat確認と空白検査の成功を確認しました。
CIの`pnpm format:check:web`はWebの共有コマンドを呼び、ルートの`.oxfmtrc.json`を参照し、対象拡張子にMarkdownを含めません。
OxfmtのMarkdown除外設定とCLIの対象指定は維持されています。
空白検査ではMarkdownの末尾2スペースを許容し、TypeScriptの行末空白を検出します。

## lockfile について

`pnpm-lock.yaml` は Node.js 依存関係の lockfile です。
pnpm 12では、先頭の文書にpnpm本体の管理情報、最後の文書にWebの依存関係を記録します。
通常の再インストールでは`pnpm install --frozen-lockfile`を使い、lockfileの書き換えが必要な場合は差分を確認します。

Next.jsの更新では、本体と同時に更新する`@next/env`やSWCを含め、npm公式レジストリで各パッケージの公開時刻を確認します。
各パッケージの公開から24時間以上経過し、lockfileの`integrity`が公式メタデータと一致することを確認してから、パッケージを取得します。

`uv.lock` は Python 依存関係の lockfile です。API と scraper はそれぞれ `apps/api/uv.lock`、`packages/scraper/uv.lock` を持ちます。各 `pyproject.toml` をもとに `uv sync` すると、解決されたパッケージの具体的なバージョンが記録され、その内容に沿って仮想環境が作られます。

Dockerfileでは`uv sync --locked --no-dev`を使い、lockfileを更新せずに開発専用依存を除いて導入します。
`pyproject.toml`とlockfileが整合していない場合は、ビルドを失敗させます。
