# PressWatch - デプロイ構成と運用計画

本人向け限定配置の構成、設定と検証の手順をまとめる。
進捗と未完了の条件は[Phase 7のタスク](tasks.md#phase-7-定期実行と運用準備)で管理する。
一般公開、実データ投入、取得ジョブの配置・定期実行は、それぞれ別の完了条件として扱う。

## 限定配置の構成と選定理由

```text
本人のブラウザ
  → HTTPS・Basic認証 → Railway Web（Next.js）
  → Railway内部通信 → Railway API（FastAPI）
  → 証明書・ホスト名を検証するTLS接続 → Supabase PostgreSQL
```

| 配置先 | 責務と接続 |
| --- | --- |
| Railway Web | 画面を生成する。外部からの入口とし、APIを内部ネットワークで呼ぶ |
| Railway API | 入力検証・検索・DB読取りを行う。公開ドメイン・TCP Proxyを設けない |
| Supabase | 記事・固定カテゴリ・分類結果をPostgreSQLで保持する。WebへDB資格情報を渡さない |
| Railway `fetch-job` | [定期取得ジョブ](#定期取得ジョブ)として差分取得・分類・保存を行う。APIとは別の書込み用資格情報を使う |

Web・APIの配置先には、既存のNext.jsとPython APIをコンテナで動かせ、管理先をまとめられるRailwayを選んだ。
DBは採用済みのSupabase PostgreSQLを継続利用する。
WebサーバーがAPIを呼ぶ既存構成を維持できるため、ブラウザからAPIへ直接接続する公開入口は必要ない。
同じRailway環境の内部通信を使い、APIへの直接の外部アクセスを避ける。
[Railway Private Networking](https://docs.railway.com/networking/private-networking)を参照する。

Web・APIは各1レプリカ、APIは1 workerを起点とする。
自動増台、PR環境、永続ディスク、追加サービスは必要性を確認してから導入する。

## 費用の見込みと停止条件

契約・プラン変更前に、料金、利用枠、期限、通知と停止の条件を公式情報で確認する。
Trialのクレジットを継続運用の無料枠とみなさず、有料移行は別に判断する。
リソース上限は利用量を制限する設定であり、固定の月額料金を意味しない。

Web・API・取得ジョブを含むRailwayプロジェクト全体の利用実績を基に、月額を見積もる。
必要に応じてサービス別の内訳を確認する。
起動直後の利用額やローカルの瞬間的なメモリ使用量だけで月額を確定しない。

費用上限を使う場合は、通知と停止を区別し、対象料金、他サービスへの影響、停止精度、再開条件を確認する。
停止を解約や請求総額の保証とは扱わず、最低料金・対象外料金・Supabaseの費用も確認する。
Supabaseの休止条件と、再開時のDB接続確認は[DBの運用手順](#db運用と復旧)を参照する。

[Railway料金](https://docs.railway.com/pricing/plans)、[Trial](https://docs.railway.com/pricing/free-trial)、[費用管理](https://docs.railway.com/pricing/cost-control)、[見積もり方法](https://docs.railway.com/pricing/faqs)、[Supabase料金](https://supabase.com/pricing)を参照する。

### Railwayの料金と利用上限

Railway Hobbyを利用する。
月額は税別5 USDからで、同額のリソース利用枠が含まれる。
利用枠を超えた分は追加で請求される。

Workspace全体のCompute使用額にはCPU・メモリ・ストレージ・外向き通信が含まれる。
メール通知は7 USD、Compute Hard limitは10 USDに設定している。
停止上限に達すると、同じWorkspaceのWeb・API・`fetch-job`を含むワークロードが停止する。
Compute Hard limitを設定する場合の最小値は税別10 USDである。
税込10 USDを予算の上限とする場合、消費税10%では税別約9.09 USDに相当するため、通知後に使用額の増加を確認し、その額に達する前に対応を判断する。
Railway AgentはRailwayのAI機能で、利用額と上限はComputeと別に管理される。
PressWatchのWeb・API・定期取得はRailway Agentを使わない。

[Railwayの費用管理](https://docs.railway.com/pricing/cost-control)、[請求内訳の見方](https://docs.railway.com/pricing/understanding-your-bill)、[利用上限の設定範囲](https://docs.railway.com/cli/usage#set-workspace-compute-limits)を参照する。

## 公開時の保護とSupabase接続

### 本人向け限定配置の閲覧制限

本番Webの公開範囲はサーバーの実行時環境変数 `PRESSWATCH_WEB_ACCESS_MODE` で指定する。
一般公開の承認までは限定運用を維持する。

| 設定 | 閲覧条件 | 認証なしの `/health` |
| --- | --- | --- |
| 未指定または `basic` | Basic認証必須。未認証・不正認証はチャレンジ付き401 | 200 |
| `public` | 匿名閲覧可。Basic認証情報の設定・検証は不要 | 200 |
| 空文字・その他の値、または限定運用で認証設定が欠落・不正 | 503 | 503 |

値は完全一致で判定し、大文字や前後の空白は許容しない。
限定運用では `PRESSWATCH_BASIC_AUTH_USER` と `PRESSWATCH_BASIC_AUTH_PASSWORD` の両方が必要で、空白だけの値やコロンを含むユーザー名は無効とする。
ページ・RSC・先読み・静的ファイルに同じ閲覧条件を適用し、両モードで応答に `Cache-Control: private, no-store` を指定する。
拒否時と `/health` ではAPIを呼ばない。
DBの接続確認には一覧とカテゴリの取得まで通す必要がある。
Basic認証は将来のユーザー登録機能とは別であり、Supabase Authを採用する場合は認証情報の検証と利用者ごとの所有者確認を設計する。

### 一般公開から限定運用への切り戻し

1. Webの `PRESSWATCH_WEB_ACCESS_MODE` を `basic` に変更するか、変数自体を削除する。
   有効なBasic認証情報を保持していない場合は、上記の2変数を同時に設定する。
2. Webを再配置し、`/health` の200を確認する。
   新しい配置が有効になるまで、従来の公開状態が続く可能性がある。
3. 外部HTTPS入口で、未認証・不正認証の一覧要求が `WWW-Authenticate` 付き401になることを確認する。
   RSC・先読み・実在するJSとCSS・告知ファイルも未認証で401になり、応答に `private, no-store` が付くことを確認する。
4. 正しい認証情報で記事とカテゴリの表示を確認する。
   503や取得失敗画面は復旧成功と扱わず、匿名閲覧が続く場合は[停止手順](#検証と停止復旧)に従う。

### 限定配置のDB接続

- APIは外向きIPv6を有効にし、SupabaseのDirect connectionを`sslmode=verify-full`で利用する。
  SupabaseのCAを`PRESSWATCH_DB_CA_CERT`へ設定する。
  APIは起動時に所有者のみ読書きできる一時ファイルを作成し、`PGSSLROOTCERT`へ指定する。
- API専用ロールには対象DBの`CONNECT`、`public` schemaの`USAGE`、`press_releases`・`fixed_categories`・`press_release_fixed_categories`の`SELECT`だけを付与する。
  接続上限は4とし、所有・管理・書込み権限がないことをロール所属と`PUBLIC`由来の権限も含めて確認する。
  migration・seedには別の管理接続を使い、WebへDB資格情報を渡さない。
- APIの接続URLは`connect_timeout=5`、専用ロールは`statement_timeout='5s'`とする。
  APIの共有プールは最大2接続・追加接続なし・空き待ち5秒とする。
  各期限は独立しており、Webの10秒以内に要求全体が完了する保証はない。
- Data API・RLS・既存権限は適用前に確認し、追加変更が必要なら対象と影響を別に判断する。
  HTTPS入口追加前に`anon`・`authenticated`が`public.press_releases`のSELECT権限を持たないことを確認する。
  Data API・Authの採用、権限・migration変更、DB再作成時の再確認条件は[DBの利用方針](tech-stack.md#db実装状態と未対応範囲)に従う。

[Railwayの外向きIPv6](https://docs.railway.com/networking/outbound-networking#outbound-ipv6)、[Supabaseの接続・SSL設定](https://supabase.com/docs/guides/database/connecting-to-postgres)を参照する。
準備と適用は[Supabaseへ進む条件](data-operations.md#supabaseへ進む条件)に従って分ける。
ローカルの実データ確認をSupabase適用済みの根拠にしない。

### Data API無効時のPostgRESTログ抑制

Data APIを無効にしてもPostgRESTは停止せず、存在しない`pg_pgrst_no_exposed_schemas`を参照してschema不存在ログを繰り返す既知事象がある。
[Issue #136](https://github.com/64-HiroByte/press-watch/issues/136)では、監視を妨げるログを[Supabase公式KBの回避策](https://supabase.com/kb/troubleshooting/schema-pg_pgrst_no_exposed_schemas-does-not-exist)で抑制する。
空の`pgrst_no_exposed_schemas`へPostgRESTの参照先を変更し、Data APIはオフのまま維持する。
ログに出るschema名と、作成するschema名は異なる。
業務schemaの公開、追加GRANT、業務データ・API専用ロールの変更、migration・seedの再実行、再配置は含めない。

本節は実行承認を兼ねない。
実アカウント閲覧と読取り診断は対象・項目・方法を提示して承認後に行い、変更SQL・影響・実行主体・復旧方法・APIとWebの利用を確定してから適用の別承認を得る。
資格情報の入力と認証後の画面確認は本人操作を基本とする。
ターミナルを使う場合は接続元・先、読取りか書込みか、記録先、成功判定を先に説明する。
親の`DATABASE_URL`・`PG*`を除去し、承認された対象の接続情報とCAだけを渡して`sslmode=verify-full`を維持する。
秘密ファイルは明示許可なく読まず、秘密値をコマンド引数・履歴・ログ・Issue・Docsへ残さない。

#### 適用前の本人確認と読取り診断

1. Supabaseで対象プロジェクトを照合し、Data APIの`Enable Data API`がオフであることを確認する。
2. Postgresログの直近の発生時刻・件数・間隔と1件の詳細を確認する。
   エラー文、SQLSTATE `3F000`、約32秒間隔、構造調査SQL、接続情報のPostgREST・`authenticator`との整合を確認する。
   対象や発行元が違う場合は適用しない。
3. 対象プロジェクトのSQL Editorで、次の読取り専用SQLを実行する。
   管理ロールを使い、診断時と適用時の`current_user`を一致させてschema作成者のデフォルト権限を照合する。
   出力は業務データ・パスワード・設定配列全体を含まず、1つのJSONとして取得する。

```sql
BEGIN READ ONLY;
SET LOCAL statement_timeout = '15s';
SET LOCAL lock_timeout = '2s';
SET LOCAL search_path = pg_catalog;
WITH target_schemas AS (
  SELECT oid, nspname, nspowner, nspacl
  FROM pg_namespace
  WHERE nspname IN ('pgrst_no_exposed_schemas', 'pg_pgrst_no_exposed_schemas')
), role_settings AS (
  SELECT r.rolname, s.setdatabase, d.datname,
         substr(v.setting, strpos(v.setting, '=') + 1) AS db_schemas
  FROM pg_db_role_setting s
  JOIN pg_roles r ON r.oid = s.setrole
  LEFT JOIN pg_database d ON d.oid = s.setdatabase
  CROSS JOIN LATERAL unnest(s.setconfig) AS v(setting)
  WHERE r.rolname = 'authenticator'
    AND split_part(v.setting, '=', 1) = 'pgrst.db_schemas'
)
SELECT jsonb_build_object(
  'observed_at', clock_timestamp(),
  'database', current_database(),
  'executor', current_user,
  'server_version', current_setting('server_version'),
  'transaction_read_only', current_setting('transaction_read_only'),
  'authenticator_exists', EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticator'),
  'db_schemas_settings', (SELECT coalesce(jsonb_agg(to_jsonb(s) ORDER BY setdatabase), '[]'::jsonb) FROM role_settings s),
  'schema_inventory', (
    SELECT jsonb_agg(jsonb_build_object(
      'name', nspname, 'owner', pg_get_userbyid(nspowner), 'acl', nspacl
    ) ORDER BY nspname) FROM pg_namespace
  ),
  'target_schema_objects', (
    SELECT coalesce(jsonb_agg(jsonb_build_object(
      'schema', n.nspname, 'object', pg_describe_object(d.classid, d.objid, d.objsubid)
    ) ORDER BY n.nspname, d.classid, d.objid, d.objsubid), '[]'::jsonb)
    FROM target_schemas n
    JOIN pg_depend d ON d.refclassid = 'pg_namespace'::regclass AND d.refobjid = n.oid
  ),
  'creator_default_acl', (
    SELECT coalesce(jsonb_agg(jsonb_build_object(
      'object_type', a.defaclobjtype, 'schema', n.nspname, 'acl', a.defaclacl
    ) ORDER BY a.defaclnamespace, a.defaclobjtype), '[]'::jsonb)
    FROM pg_default_acl a
    LEFT JOIN pg_namespace n ON n.oid = a.defaclnamespace
    WHERE a.defaclrole = (SELECT oid FROM pg_roles WHERE rolname = current_user)
  ),
  'raw_select', (
    SELECT jsonb_agg(jsonb_build_object(
      'role', x.role_name, 'role_exists', r.oid IS NOT NULL,
      'table_exists', c.oid IS NOT NULL,
      'table_select', has_table_privilege(r.oid, c.oid, 'SELECT'),
      'any_column_select', has_any_column_privilege(r.oid, c.oid, 'SELECT'),
      'rls', c.relrowsecurity, 'force_rls', c.relforcerowsecurity
    ) ORDER BY x.role_name)
    FROM (VALUES ('anon'), ('authenticated')) AS x(role_name)
    LEFT JOIN pg_roles r ON r.rolname = x.role_name
    LEFT JOIN pg_class c ON c.oid = to_regclass('public.press_releases')
  )
) AS diagnostic;
COMMIT;
```

`transaction_read_only`は`on`、`authenticator_exists`は`true`を期待する。
`raw_select`は両ロール・原本テーブルが存在し、`table_select`・`any_column_select`とも`false`であることを確認する。
`null`や対象欠落は権限なしの証拠にせず、診断を未完了とする。
列単位のGRANTは`has_table_privilege`だけでは検出できないため、[列権限の確認関数](https://www.postgresql.org/docs/17/functions-info.html#FUNCTIONS-INFO-ACCESS-TABLE)も使用する。
RLSは適用前後で照合し、RLSだけを原本保護の根拠にしない。
ACLの`null`は権限なしではなく標準のデフォルト権限を表すため、所有者とデフォルト権限を含めて判断する。

4. API専用ロール名を本人が既存の設定・記録と照合し、次の`<API専用ロール名>`だけを置き換えて別に実行する。
   接続URLやパスワードは貼り付けない。
   対象ロールの欠落、想定外の所属・所有・権限・設定があれば適用せず調査へ戻る。

```sql
BEGIN READ ONLY;
SET LOCAL statement_timeout = '15s';
SET LOCAL lock_timeout = '2s';
SET LOCAL search_path = pg_catalog;
WITH api AS (
  SELECT oid, rolname, rolsuper, rolinherit, rolcreaterole, rolcreatedb,
         rolcanlogin, rolreplication, rolbypassrls, rolconnlimit
  FROM pg_roles WHERE rolname = '<API専用ロール名>'
), objects AS (
  SELECT c.oid, c.relname, c.relkind
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'v', 'm', 'f', 'S')
)
SELECT jsonb_build_object(
  'observed_at', clock_timestamp(),
  'database_identity', (
    SELECT jsonb_build_object('oid', oid, 'name', datname, 'acl', datacl)
    FROM pg_database WHERE datname = current_database()
  ),
  'role_found', EXISTS (SELECT 1 FROM api),
  'attributes', (SELECT to_jsonb(a) FROM api a),
  'memberships', (
    SELECT coalesce(jsonb_agg(jsonb_build_object(
      'role', r.rolname, 'can_inherit', pg_has_role(a.oid, r.oid, 'USAGE'),
      'can_set_role', pg_has_role(a.oid, r.oid, 'SET')
    ) ORDER BY r.rolname), '[]'::jsonb)
    FROM api a CROSS JOIN pg_roles r
    WHERE r.oid <> a.oid AND pg_has_role(a.oid, r.oid, 'MEMBER')
  ),
  'settings', (
    SELECT coalesce(jsonb_agg(jsonb_build_object(
      'database_oid', s.setdatabase, 'key', split_part(v.setting, '=', 1),
      'value', substr(v.setting, strpos(v.setting, '=') + 1)
    ) ORDER BY s.setdatabase, v.setting), '[]'::jsonb)
    FROM api a JOIN pg_db_role_setting s ON s.setrole = a.oid
    CROSS JOIN LATERAL unnest(s.setconfig) AS v(setting)
    WHERE split_part(v.setting, '=', 1) IN (
      'statement_timeout', 'lock_timeout', 'default_transaction_read_only', 'search_path'
    )
  ),
  'owned_objects', (
    SELECT coalesce(jsonb_agg(pg_describe_object(d.classid, d.objid, d.objsubid)
      ORDER BY d.classid, d.objid, d.objsubid), '[]'::jsonb)
    FROM api a JOIN pg_shdepend d ON d.refobjid = a.oid
    WHERE d.refclassid = 'pg_authid'::regclass AND d.deptype = 'o'
      AND d.dbid IN (0, (SELECT oid FROM pg_database WHERE datname = current_database()))
  ),
  'database_privileges', (
    SELECT jsonb_build_object(
      'connect', has_database_privilege(a.oid, current_database(), 'CONNECT'),
      'create', has_database_privilege(a.oid, current_database(), 'CREATE'),
      'temporary', has_database_privilege(a.oid, current_database(), 'TEMPORARY')
    ) FROM api a
  ),
  'schema_privileges', (
    SELECT jsonb_agg(jsonb_build_object(
      'schema', n.nspname, 'usage', has_schema_privilege(a.oid, n.oid, 'USAGE'),
      'create', has_schema_privilege(a.oid, n.oid, 'CREATE')
    ) ORDER BY n.nspname) FROM api a CROSS JOIN pg_namespace n
    WHERE n.nspname IN ('public', 'pgrst_no_exposed_schemas', 'pg_pgrst_no_exposed_schemas')
  ),
  'object_privileges', (
    SELECT jsonb_agg(jsonb_build_object(
      'object', c.relname, 'kind', c.relkind,
      'select', CASE WHEN c.relkind = 'S' THEN has_sequence_privilege(a.oid, c.oid, 'SELECT')
        ELSE has_table_privilege(a.oid, c.oid, 'SELECT') END,
      'any_column_select', CASE WHEN c.relkind <> 'S' THEN has_any_column_privilege(a.oid, c.oid, 'SELECT') END,
      'write_or_definition_privilege', CASE WHEN c.relkind = 'S'
        THEN has_sequence_privilege(a.oid, c.oid, 'USAGE, UPDATE')
        ELSE has_table_privilege(a.oid, c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER, MAINTAIN')
          OR has_any_column_privilege(a.oid, c.oid, 'INSERT, UPDATE, REFERENCES') END
    ) ORDER BY c.relname) FROM api a CROSS JOIN objects c
  )
) AS api_diagnostic;
COMMIT;
```

`role_found`が`true`であることを確認し、属性・所属・所有・設定・権限を[限定配置の基準](#限定配置のdb接続)と照合する。
`database_identity`でDB別設定のOIDと現在のDBを照合する。
DBの`TEMPORARY`権限がある場合はDBのACLから付与元を確認し、専用ロールへの直接付与と`PUBLIC`由来の実効権限を区別して記録する。
`TEMPORARY`は一時テーブルの作成権限であり、業務テーブルへの書込み権限とは別に扱う。
想定外なら適用を止め、APIロールや`PUBLIC`の権限変更を今回の対応へ自動追加しない。
権限確認関数は`PUBLIC`・継承由来も含む実効権限を返す。
直接ログイン時の権限と、所属先へ`SET ROLE`できる権限は区別して確認する。
このSQLは`public`のテーブル・列・連番と対象schemaを調べるもので、全schemaや全関数の権限監査ではない。
想定外の所属があれば所属先の権限も確認するまで適用しない。

5. Railwayで本人向け限定配置のプロジェクト・環境、Web・APIの配置SHA、APIに公開ドメイン・TCP Proxyがないことを照合する。
6. 適用前後で比較する内部APIとWebの代表条件・期待結果を固定する。
   環境利用の承認後、既存のRailway Console等から一覧・検索・カテゴリ絞り込み・ページ切替の基準を取得する。
   `/fixed-categories`と`/press-releases`を使い、検索語・カテゴリslug・ページ番号・件数・応答の表示項目を記録する。
   公開APIや新しいサービスは作成しない。

今回の代表ケースは、カテゴリ一覧、無条件の一覧1ページ目・2ページ目、タイトル検索`q=土壌`、カテゴリ絞り込み`fixed_category=air`の5件とする。
既存APIサービスのConsoleから`127.0.0.1`の既存待受けポートへGETだけを送り、HTTP 200、件数・ページ情報、応答JSON全体のSHA-256を記録する。
応答はJSONのキーをソートし、`ensure_ascii=False`、`separators=(",", ":")`で直列化して比較する。
同じ条件での適用後確認と区別し、過去のハッシュだけを現在の基準にせず、適用前に基準を取得する。

同名schemaがあれば内容・所有者・ACLと用途を調べ、無条件に作成・再利用・削除しない。
`authenticator`の独自設定、想定外の権限、公式手順の変更があれば、変更範囲と復旧方法を見直して別承認を得る。
診断時と適用直前の対象・設定・schema・権限が変わっていないことも照合する。

#### 別承認後の適用と解除

事前確認でschemaが存在せず、既存設定との衝突もないことを確認した場合の適用SQLを示す。
変更用SQLを準備する前に、読取り診断で直前の対象・設定・権限を記録と再照合する。
結果を報告して適用の承認を得てから、適用SQL用の新しいクエリを作成する。
読取り診断と変更用SQLは別タブに分け、その段階で実行するSQLを明示する。
本人が対象プロジェクトのSQL Editorで管理ロールを使い、選択実行せず全体を実行する。
途中で失敗した場合はコミット成功と扱わず、残ったトランザクションがあれば`ROLLBACK`し、状態を読み取りで確認する。

```sql
BEGIN;
CREATE SCHEMA pgrst_no_exposed_schemas;
ALTER ROLE authenticator SET pgrst.db_schemas = 'pgrst_no_exposed_schemas';
NOTIFY pgrst;
COMMIT;
```

公式の3文をトランザクションにまとめ、変更のコミット後に再読込み通知を配送する。
`NOTIFY pgrst;`は設定とschemaキャッシュの両方の再読込みを通知するが、通知成功だけで反映済みとは判断しない。
[PostgreSQLの通知とトランザクション](https://www.postgresql.org/docs/17/sql-notify.html)、[PostgRESTのListener](https://docs.postgrest.org/en/v13/references/listener.html)を参照する。

事前に対象のロール共通設定が未設定だった場合の解除SQLは次のとおりとする。
既存値があった場合はRESETだけでは復元できないため、元の値と設定スコープへ戻すSQLを適用前に確定する。
解除も事前承認された復旧範囲だけで行う。

```sql
BEGIN;
ALTER ROLE authenticator RESET pgrst.db_schemas;
NOTIFY pgrst;
COMMIT;
```

Data APIがオフのまま解除すると、元のログ連発が再発し得る。
空schemaの削除やData APIの再有効化は通常の解除に含めず、必要なら依存・権限・公開範囲を調べて別承認を得る。

#### 適用後の判定と記録

1. 読取り診断を再実行し、空schemaの所有者・ACL・オブジェクトなし、`authenticator`の保存設定を確認する。
   Data APIオフ、原本のテーブル・列SELECT不可、RLS、API専用ロールの既存権限・設定も前後で照合する。
2. コミット時刻以後の新規ログを最低5分観測する。
   約32秒間隔の同一エラーが停止し、別のschema・権限・接続エラーへ置き換わっていないことを確認する。
   過去ログの残存・表示遅延と新規発生を区別し、区別できない場合は停止確認を未完了とする。
3. 承認された既存内部APIと認証後Webで、基準と同じ一覧・検索・カテゴリ絞り込み・ページ切替を確認する。
4. 本人が未認証の別ブラウザ環境で認証要求、誤認証で拒否、正しい認証で表示されることを確認する。
   Railway APIに公開ドメイン・TCP Proxyがないことも再確認する。

SQL Editor自身の`current_setting()`や`SET ROLE`後の値を、PostgRESTの設定反映の証拠にしない。
保存設定とPostgRESTの新規ログ・既存機能を合わせて判定する。
`SET ROLE`ではログイン時の設定は読み直されないことを[PostgreSQL公式](https://www.postgresql.org/docs/17/sql-alterrole.html)でも説明している。
Webのブラウザ操作、HTTP応答・ヘッダー、設定閲覧は別の確認として記録し、未実施のRSC等の全経路まで確認済みと報告しない。
新たなエラー・公開範囲の変化・APIやWebの不具合があれば後続変更を止め、事前記録と照合して報告する。
復旧は事前承認された設定復元の範囲を守る。

必要な実行記録は秘密値を含めずGit管理外へ保存する。
共有する結果には実施主体、対象の一致、公式手順の確認日、適用・観測開始・終了の時刻とタイムゾーン、前後の設定とログ、API・Webの条件と結果、保証範囲・未確認事項、解除条件を残す。
確認後に本節へ結果を反映し、完了条件を満たした項目だけ[Phase 7の進捗](tasks.md#phase-7-定期実行と運用準備)へ反映する。

#### 限定配置での確認状況

2026年11月8日に、本人がSupabaseのSQL Editorで公式の回避策を適用した。
PostgreSQL 17.6、PostgREST 14.5の限定配置で、約32秒間隔のSQLSTATE `3F000` が適用後5分以上停止したことを確認した。
DBと内部APIの照合結果、本人によるWeb操作、ログ画像を確認に用いた。

| 対象 | 適用・確認結果 |
| --- | --- |
| schema・保存設定 | 適用前は対象2schemaなし、`pgrst.db_schemas`はロール共通・DB別とも未設定。適用後は空の`pgrst_no_exposed_schemas`、所有者`postgres`、標準のデフォルトACL、オブジェクト0件。`authenticator`のロール共通設定はこのschemaだけを指定 |
| 原本の保護 | 前後とも`anon`・`authenticated`は原本のテーブル・列SELECT不可。原本のRLSとFORCE RLSはオフのまま維持 |
| API専用ロール | `presswatch_api_readonly`の既存属性・所属・所有・権限・設定は前後一致。指定3テーブルのSELECTのみ、確認対象のテーブル・連番の書込み等権限、所有、所属、管理属性なし。接続上限4、対象DBの`statement_timeout=5s`。新しい空schemaへのUSAGE・CREATEなし |
| DB権限の区別 | DBのACLは前後一致。専用ロールへの直接付与はCONNECTのみ。既存の`PUBLIC`由来のCONNECT・TEMPORARYを維持し、一時テーブル作成権限もあることを区別して記録 |
| Data API・API非公開 | 本人の適用後の設定閲覧でもData APIオフ、Railway APIの公開ドメイン・TCP Proxyなしを再確認 |
| 既存内部API | 前後の代表5件すべてHTTP 200。応答全体のSHA-256・件数・ページ情報・API配置SHAが一致。カテゴリ10件、原本34,421件、検索「土壌」823件、カテゴリ`air`1,004件 |
| Web・認証拒否 | 本人のブラウザ操作で代表4操作の件数・ページ切替が前後一致。適用後も未認証・誤認証で一覧を見られないことを確認 |
| 配置コード | Web・APIの配置SHAを作業前後で照合し、再配置していないことを確認 |

保証範囲は当日の診断・ログ画像・代表操作であり、将来の無期限の無発生や全schema・全関数の権限監査は含まない。
WebのHTTPステータス・ヘッダーやRSC等の全経路を今回実測したとは扱わず、ブラウザ上で確認した範囲と区別する。
解除SQLによる復旧試験は行っていない。
今回の適用前設定は未設定だったため、解除には本節のRESETと再読込み通知を使う。
上流修正の採用や将来のData API再有効化で解除が必要になった場合は、その時点の公式手順・保存設定・公開範囲と承認を再確認する。

## Railwayでの限定配置手順

1. 利用プランと費用・停止条件を確認する。
   外部環境への操作は、対象と影響を示して段階ごとに承認を得る。
2. Supabaseのrevision・記事件数・権限を読み取りで確認し、書込みを止めてバックアップを取得・検査する。
   変更内容と復旧方法を確認してから必要なmigration・seed・専用ロールの設定を行う。
   記事0件で疎通を検証する場合、実データ投入を同時に行わない。
3. CIと本番イメージの検証を通過したコミットSHAを特定する。
   GitHub連携では初回配置を保留し、Web・APIを同じ配置元へ接続して自動デプロイを無効にする。
   次の設定が完了するまで、ビルド・配置を開始しない。
4. 下表の設定をWeb・APIへ登録し、同じRailway環境へ手動配置する。
   build contextはリポジトリルートとし、各Dockerfileの最終`production`ステージと既存の起動コマンドを使う。
   初回検証ではServerlessを無効、Restart PolicyをNeverにする。
   配置直前と直後にSHAを照合し、不一致ならHTTPS入口の追加へ進まない。
   停止や失敗があれば原因を確認してから再配置する。
5. 内部疎通・DB接続・読取り権限・Webの認証拒否と認証済み表示を確認する。
   セキュリティ情報と検証結果を確認し、未対応事項があれば影響と対応時期を示して判断・承認を得る。
6. WebだけにHTTPSドメインを付け、外部からの未認証・不正認証の拒否と、APIに公開経路がないことを再確認する。
   本人のブラウザでログイン、一覧・カテゴリ表示、検索条件の操作を確認する。
   配置後の継続した利用量評価は、起動確認とは別に行う。

| サービス | 配置用の設定 | アプリ用の実行時設定 |
| --- | --- | --- |
| Web | `RAILWAY_DOCKERFILE_PATH=infra/docker/web.Dockerfile` | `PRESSWATCH_API_BASE_URL`に内部APIのHTTP URL、`PRESSWATCH_WEB_ACCESS_MODE`は未指定または`basic`、`PRESSWATCH_BASIC_AUTH_USER`と`PRESSWATCH_BASIC_AUTH_PASSWORD`を設定 |
| API | `RAILWAY_DOCKERFILE_PATH=infra/docker/python.Dockerfile`、`PORT=8000`、`HOST=0.0.0.0`、外向きIPv6有効、公開ドメイン・TCP Proxyなし | 読取り専用ロールの`DATABASE_URL`、`PRESSWATCH_DB_CA_CERT` |

内部IPv4に対応するRailway環境では、APIの待受は`0.0.0.0`を使う。
APIの待受アドレスと、Supabaseへ接続するための外向きIPv6は別の設定である。
Webの`PORT`はRailwayが渡す値を使い、公開ドメインの転送先ポートと一致させる。
環境変数の値を入力する際は、Markdownのバッククォート等を含めない。

Basic認証のパスワードは十分に長いランダム値とし、ユーザー名にはコロンを含めない。
資格情報は必要なサービスだけへ渡し、ビルド・ログ・クライアントコード・テスト成果物に含めない。
[内部ネットワーク](https://docs.railway.com/networking/private-networking/how-it-works)、[Uvicornの待受設定](https://docs.railway.com/networking/troubleshooting/application-failed-to-respond)、[Dockerfileの指定](https://docs.railway.com/builds/dockerfiles)、[GitHubの配置設定](https://docs.railway.com/deployments/github-autodeploys)を参照する。

### 検証と停止・復旧

| 確認する経路 | 合格条件 |
| --- | --- |
| Web・APIの`/health` | 各プロセスが応答する。これだけでDB疎通の合格とはしない |
| API → Supabase | 一覧・カテゴリ取得が成功し、TLS・証明書とホスト名の検証・専用ロールの権限と期限が設定どおりである |
| Web → 内部API | 内部URLで取得でき、認証済み画面へ反映される |
| Webの閲覧制限 | HTML・RSC・prefetch・実在する静的ファイル・告知ファイルを未認証で取得できず、不正な資格情報も拒否される |
| Webの外部HTTPS入口 | 未認証・不正認証をチャレンジ付き401で拒否し、保護する応答に`private, no-store`が付く |
| 本人のブラウザ | 認証後に一覧・カテゴリを表示し、条件操作でURLと結果表示が更新される |
| APIの公開経路 | 公開ドメイン・TCP Proxyがない |

ヘルスチェック、内部HTTP、外部HTTPS、ブラウザ操作の結果は区別し、実施していない検証を合格と扱わない。
認証迂回や情報露出時はWebの公開ドメインを外して配置を停止し、保護が確認できるまで公開を再開しない。
DB障害時は追加の書込みを止め、現況・バックアップ・ロールと権限の記録から復旧方法を決めて別承認を得る。
アーカイブを読み取れたことと、実際のDBへ復元できたことを区別し、全体復元やdowngradeを自動実行しない。
本番イメージの構成と合成データによる検証手順は[本番用Docker](production-docker.md)を参照する。

## Railway設定のファイル管理

`.railway/railway.ts`でWeb・API・取得ジョブの設定を管理する。
環境固有の変数は`preserve()`で既存値を保持し、取得ジョブの実行ターゲットなど、共有する設定値はファイルに記載する。
適用・再配置・CIからの自動適用は、この段階の対象外とする。

### ローカルの準備

Node.jsとpnpmはルートの指定版を使い、`pnpm install --frozen-lockfile`でIaC用の開発依存も導入する。
SDKは`railway` 3.16.0、CLIは5.71.0に固定する。
CLIは[公式リリース](https://github.com/railwayapp/cli/releases/tag/v5.71.0)からOS・CPUに合う配布物を取得し、公式のSHA-256 digestと照合した後、Git管理外の`tmp/tools/railway/5.71.0/railway`へ配置する。
macOS arm64の配布物は`railway-v5.71.0-aarch64-apple-darwin.tar.gz`である。
インストーラーやCLIの自動更新を使わず、別の版への変更は互換性を確認してから判断する。

```bash
pnpm railway:cli --version
```

`railway:cli`は固定バイナリの絶対パスと`RAILWAY_NO_AUTO_UPDATE=1`を使い、毎回版を確認する。
SDKの版確認にも同じ実行ファイルを渡し、旧TypeScript runnerへの環境変数による切替は継承しない。
認証・接続先選択・pull・planもこの入口を使う。
CLI認証と接続先保存ではローカルのCLI設定が読み書きされるため、実環境の読み取り承認にはこの操作も含める。

### 承認後の取り込みと照合

対象プロジェクト・環境を示し、設定閲覧、CLI認証・接続先保存、pull・planの承認を得てから実行する。
DBへの接続や書込みは含めない。

```bash
pnpm railway:cli login
pnpm railway:cli link
pnpm railway:cli config pull --variables=managed
```

接続先は本人向け限定配置の環境と照合し、予期しないサービスやリソースがあれば取り込み結果を省略せず作業を止める。
秘密値を展開・復号するオプション、変数を省略するオプション、値を表示するオプションを使わない。
初回取り込み後、または既存ファイルを退避・比較したうえで再取り込みする場合は、CLIが生成するproject直下の`variables: { managed: true }`だけを除き、SDK 3.16.0の型に合わせる。
サービスごとの`env`と`preserve()`は保持し、型キャストで検査を回避しない。
CLI 5.71.0ではprojectの指定省略時もmanaged・除外なしが既定値であり、planの表示で`variables: managed (default)`を確認する。

```bash
pnpm typecheck:railway
pnpm plan:railway
```

設定ファイルが未取り込みの場合、両コマンドは失敗する。
型検査の成功と実環境での照合は区別し、既存のWeb CI成功をIaC型検査の成功とは扱わない。
planの終了0と追加・変更・削除ゼロを合格とし、終了2は未解消の差分、その他の非0は実行エラーとして扱う。
差分が残る場合は内容を報告し、実環境を書き換えてゼロに合わせない。

`preserve()`は実環境に同名変数が存在することを保証しない。
現在の限定運用では値を表示せず、Webの`PRESSWATCH_API_BASE_URL`・`PRESSWATCH_BASIC_AUTH_USER`・`PRESSWATCH_BASIC_AUTH_PASSWORD`、APIと取得ジョブそれぞれの`DATABASE_URL`・`PRESSWATCH_DB_CA_CERT`のキーが存在することを別に確認する。
欠落があれば未完了とし、この段階で追加・変更しない。
変更ゼロは秘密値の正しさやサービスの正常動作の保証ではない。

### 管理する範囲と新環境で必要な操作

配置元、Dockerfile、起動・ヘルスチェック、地域・レプリカ、再起動、Serverless、外向きIPv6、設定済みリソース上限と通常の環境変数を現況と対応付ける。
設定値は以下のサービス別の手順を参照し、明示値とRailway提供値を区別する。
自動デプロイ無効・初回配置保留、生成HTTPSドメインと転送先ポート、APIに公開経路がないこと、費用上限・通知は手動の設定・確認事項として残す。
Supabaseのmigration・seed・ロール・バックアップも既存のDB手順で管理する。
新環境では、Web・APIは[限定配置手順の設定表](#railwayでの限定配置手順)、取得ジョブは[定期取得ジョブの運用](scheduled-fetch.md)に従い、各サービスに必要な値を安全に登録する。
接続先と手動管理項目を確認してから配置承認へ進む。
Web・APIの`build.builder`は`RAILPACK`で、Dockerfileの指定には`preserve()`で保持する`RAILWAY_DOCKERFILE_PATH`を使う。
取得ジョブの`RAILWAY_DOCKERFILE_PATH`はIaCに直接記載している。
キーの存在とplanの変更ゼロだけでは、`preserve()`で保持する値の正しさまでは確認できない。

[公式IaC手順](https://docs.railway.com/infrastructure-as-code)、[CLI仕様](https://docs.railway.com/cli/config)を参照する。

## 一般公開前の過剰要求対策

本人向けの閲覧制限と、過剰要求対策は別の条件である。
APIが内部専用でもWeb経由の検索は可能なので、[要件NFR-006](requirements.md#nfr-006-公開apiへの過剰なリクエストを抑制できること)の対策を省かない。

Webと内部APIはそれぞれプロセス内のトークンバケットで要求数を制限し、空きがなければHTTP 429と、次の1件分が補充されるまでの秒数を切り上げた `Retry-After` を返す。

| 対象 | 制限する要求 | 容量 | 補充 |
| --- | --- | ---: | ---: |
| Web | 本番モードで閲覧を許可した `/` の要求（公開時の匿名閲覧、限定時の認証済み閲覧。検索・ページ移動・RSC・先読みを含む） | 10件 | 毎秒1件 |
| 内部API | `GET /press-releases` と `GET /fixed-categories` の合計 | 20件 | 毎秒2件 |

Webの静的ファイルと、両サービスの `/health` は制限枠を消費しない。
Webは描画前、APIはDBセッション生成前に拒否する。
通常の一覧操作でWebからAPIへ最大2要求を送るため、APIの容量と補充速度はWebの2倍とする。
枠は接続元IPや転送ヘッダーで分けず、各プロセス内の利用者で共有する。
Web・API各1レプリカ、API 1 workerを前提とし、プロセスの再起動で枠は満杯に戻る。
レプリカやworkerを増やすとプロセスごとに枠が作られるため、増設前にサービス全体の許容量を見直す。

ローカルの本番モードWebと模擬APIで通常の検索・絞り込み・ページ移動、認証・ヘルスチェック、429、Webが拒否した要求が模擬APIに届かないこと、およびWebの再起動後に枠が満杯に戻ることを確認した。
APIのHTTPテストではDB処理をMockにし、429を返す要求でDBセッションの生成に進まないことを確認した。
Web・APIともに、転送ヘッダーを変えても同じ枠を消費することをローカルで確認した。
これらはローカルでの確認結果であり、Railway上での動作確認は一般公開前に行う。

Railwayの基盤上限をアプリのリクエスト数制限とは扱わない。
Under Attack Modeは非ブラウザ通信への影響も確認してから使う。
[公開ネットワークの仕様](https://docs.railway.com/networking/public-networking/specs-and-limits)、[Railway WAF](https://docs.railway.com/networking/waf)を参照する。

<a name="db運用と後続の取得ジョブ"></a>

## DB運用と復旧

保存済み原本のSupabaseへの投入・再分類と内部API・本人向けWebの確認は完了し、確認範囲は[限定配置での適用・確認状況](supabase-data-import.md#限定配置の適用と確認状況)に記録する。

取得ジョブはRailwayの`fetch-job`に配置し、`scheduled-job`ターゲットの`press_watch_api.commands.run_fetch_job`を手動・Cron共通の入口とする。
構成と確認状況は[定期取得ジョブ](#定期取得ジョブ)、実行上限・排他・終了処理・失敗時の対応は同節から運用手順を参照する。

### 復旧時の現況確認

閲覧の復旧と定期取得の再開はそれぞれ判断する。
利用できる復元点、想定される欠損範囲、復旧の進行と未確認事項を記録する。

次の現況値は、本人が確認した値と確認日時を優先し、足りない場合は対象・確認方法・取得項目を示して別承認で読み取る。
公開仕様と過去の運用記録は日付を付けて扱い、現在のアカウント値として転記しない。

| 対象 | 確認する画面と項目 | 判断に使う目的 |
| --- | --- | --- |
| Supabase | Projects／Project Overviewの状態・DBサイズ・休止時バックアップの有無、Infrastructureのディスク使用量、組織のBilling・Usageの契約プラン・請求期間・当期Egress・利用枠の制限、Backupsの利用可能な復元点 | 同じプロジェクトの再開可否、容量・通信量の余力、復元候補を判断 |
| Railway | Workspace Usage・Billingのプラン・請求期間・使用額・残高・通知額・Compute Hard limit、Deployments・Cron Runsの対象サービスと直近run | 停止原因・自動復帰の時期・保存照合の対象を判断 |

### Supabaseが休止・異常になった場合

1. Dashboardで組織・対象プロジェクトと状態を照合する。
   `Paused`なら再開可否を確認し、[取得ジョブの停止](scheduled-fetch.md#停止再開)に従って実行終了と次回起動の抑止を確かめてから、同じプロジェクトを`Resume project`で再開する。
   Railwayも停止中なら[Railwayの起動抑止](#railwayだけが停止した場合)を先に検討する。
   休止中はDB側の`NOLOGIN`に頼れないため、Railway側で抑止を確認できなければ`Resume project`を保留する。
   Freeは直近7日間のDB活動が少ないと休止対象になり、有料プランはこの自動休止の対象外となる。
   同じプロジェクトを再開できる期間は公式ガイド上は休止後1年で、対象のDashboard表示も確認する。
   期限切れや再開失敗なら、ダウンロードできる休止時バックアップや手元の世代を[復元候補](#バックアップから復元する場合)とする。
2. `Active`なら、接続設定・サービス障害、ディスクによる読取り専用化・DB停止、組織の利用枠制限、請求問題、欠損・誤変更を切り分ける。
   容量・利用枠・請求の解消で書込みが戻る場合も、先に取得ジョブの停止と次回起動の抑止を確認する。
   接続障害ではサービス状態・対象のDirect接続先・TLS・ロールを照合し、原因が不明な間は書込みを止める。
   欠損・誤変更では後続書込みを止め、元DBを保持して[復元候補](#バックアップから復元する場合)を評価する。
3. FreeのDB枠は500 MB、ディスクは固定2 GBとなる。
   ディスク使用率95%を目安に読取り専用になるが、進行中の書込みやWALで満杯になることがある。
   読取り専用なら書込みを止め、容量の内訳と原因を調べ、しきい値を下回って解除されたことを確認する。
   満杯でPostgresが止まった場合、元プロジェクトを戻すにはProへ移行して`Restart project`を行うため、別承認に回す。
4. DB容量枠やEgressによる組織制限では、対象の使用量・請求期間・解除条件を確認し、期間更新を待つか、適用可能なプラン変更を別承認に回す。
   Egressの当期使用量はデータ削除や復元で減らない。
   請求問題はBillingで支払い状況と解除条件を確認し、必要な支払い等を別承認に回す。

[Supabaseの休止と再開](https://supabase.com/docs/guides/platform/free-project-pausing)、[期限後の復旧](https://supabase.com/kb/troubleshooting/restore-project-after-90-days-pause)、[DBとディスク容量](https://supabase.com/docs/guides/platform/database-size)、[Egressと利用制限](https://supabase.com/docs/guides/platform/manage-your-usage/egress)、[請求FAQ](https://supabase.com/docs/guides/platform/billing-faq)を参照する。

### Railwayだけが停止した場合

1. Supabaseの状態と読み取りを確認し、Railwayの使用量・請求・配置からCompute Hard limit、Trial枯渇、支払い問題、配置失敗を見分ける。
   Compute Hard limitではワークロードが停止し、上限を引き上げ・解除すると自動再配置される。
   次の請求期間にも自動復帰が試行される。
   Trial枯渇や支払い問題で停止してから30日以内に原因を解消した場合も、サービスが自動再配置される。
2. 手動の復旧操作や請求期間更新より先に、既存runの終了と起動抑止を確認する。
   通常は[停止手順](scheduled-fetch.md#停止再開)に従い、`prepare-only`とCron解除を適用して確認する。
   停止中にこれを確認できない場合は、既存runと専用ロールのDBセッションが終了し、対象の配置が取得前にそのロールで接続することを確認できたときに限り、別承認で保存用ロールを一時的に`NOLOGIN`にする方法を検討する。
   適用した場合は、対象DBの`pg_roles`で専用ロールの`rolcanlogin`が`false`であり、残存セッションもないことを確認してから抑止済みとする。
   `NOLOGIN`は既存接続を切断しない。
   どちらの方法でも抑止を確認できない場合は手動の復旧を保留し、更新前にRailwayサポートに抑止方法を確認する。
   抑止できずに更新を迎えた場合は未抑止と記録し、配置とrunを監視して、起動を検知した場合は停止手順に従い保存結果を照合する。
   監視は事後対応として扱う。
3. 抑止を確認したら、原因に応じて承認済みの上限変更、契約・支払いの解消、または自動復帰の結果確認へ進む。
   配置失敗や自動復帰に失敗したサービスは、対象配置・起動設定・失敗理由を照合し、再配置が必要なサービスだけを別承認に回す。
   Supabaseの読み取りが正常なら、DB復元は不要となる。
4. `NOLOGIN`を使った場合は、Railway復帰後も維持したまま`prepare-only`とCron解除を適用する。
   対象配置の`prepared acquisition=false exit_code=0`を確認し、旧配置の実行中・開始待ちrunが残っていないことを確かめる。
   直前のrunと自動復帰時に起動したrunの保存結果が確定し、費用・容量が運転条件を満たすまで`NOLOGIN`を維持する。
   条件を満たしたら、取得を停止した設定のまま別承認で元の`LOGIN`に戻し、[取得を伴わないDB接続診断](scheduled-fetch.md#db権限と実行保護)で対象DB・ロール・TLS・ロック取得を確認する。
   診断が成功した後に取得再開を判断する。

[Railwayの費用上限と再開条件](https://docs.railway.com/pricing/cost-control#usage-limits-faq)、[契約・支払いによる停止後の再配置](https://docs.railway.com/pricing/faqs#my-services-were-stopped-what-do-i-do)、[PostgreSQLのロール属性](https://www.postgresql.org/docs/17/role-attributes.html)を参照する。

### バックアップから復元する場合

1. 利用可能な世代と取得時刻、欠損・誤変更の発生時刻、戻すと失われる変更を分かる範囲で照合し、不明点を記録する。
   元DBが残っていれば保全する。
   隔離環境で復元してから、対象のバックアップ・復元先・影響を示して本番復元と接続先切替を別承認に回す。
   記事スナップショットを使う場合は、[保存済みの基準と再構築結果](#バックアップと公開前の復元確認)を照合する。
   手元のcustom形式と事業者側のバックアップは、形式・収録範囲・復元方法を個別に確認する。
   休止時にダウンロードしたバックアップの形式・展開・投入方法は[事業者の復元手順](https://supabase.com/kb/troubleshooting/restore-project-after-90-days-pause)で確認する。
   Supabaseへの投入では[既存の接続・認証手順](supabase-data-import.md#接続とツール)を適用し、対象プロジェクトのDirect HostとCAを照合して`sslmode=verify-full`で接続する。
   管理パスワードはクライアントの非表示プロンプトに入力し、接続文字列やコマンド引数、履歴、ログに含めない。
   Direct接続を確認できない場合は投入を保留する。
   取得時の基準がない復元候補は照合未完了と記録し、使う場合は確認できた範囲と未確認の項目を提示して判断を仰ぐ。
   正常な後続データの救出・部分修復が必要な場合も別に判断する。
2. 新しいSupabaseでは対象のプロジェクトとDirect接続先を照合し、業務データの投入前にData APIを無効化する。
   投入後は、接続先を切り替える前に、業務データと定義（列のデフォルト式を含む）が隔離復元の確認結果と一致することを照合する。
   Data APIの無効化を維持し、`anon`・`authenticated`による原本のテーブル・列のSELECT不可、デフォルト権限、RLS、API読取りロールと取得の保存用ロールの実効権限を確認する。
   不一致があれば切替を保留する。
   切替中は、照合済みの旧環境で閲覧を継続できる場合を除き、Webの公開経路を止める。
   旧環境へ戻す場合も、データと保護設定を再確認してから閲覧を継続する。
   必要なロールの資格情報は安全に新規設定し、接続するサービスだけへ渡す。
   `fetch-job`は[停止手順](scheduled-fetch.md#停止再開)の`prepare-only`とCron解除を維持し、旧runの終了を確かめてから接続設定を変更する。
   `api`と`fetch-job`それぞれの反映済み配置IDを確認する。
   APIの接続先は[切替後のAPI接続先の照合](#切替後のapi接続先の照合)を行い、`fetch-job`は反映済みの設定が新プロジェクトのDirect Hostを指すことを確認する。
   各配置が新プロジェクト用のCAを使うことも確認し、接続文字列全体や資格情報は表示・記録しない。
   旧ホストとの混在や設定の反映を確認できない場合は、切替完了とせず取得停止を維持する。
   [PostgRESTのログ抑制](#data-api無効時のpostgrestログ抑制)が必要な場合は、既存の保護を確認した上で別途設定する。
   [DB再作成時の保護要件](tech-stack.md#db実装状態と未対応範囲)と[データ復旧の手順](supabase-data-import.md#停止と復旧)を参照する。

### 切替後のAPI接続先の照合

Railwayの操作承認後、対象のproject・environment・`api`サービスを指定し、[Railway SSH](https://docs.railway.com/cli/ssh)で反映済みの配置に入る。
下の例にその配置IDと、新しいSupabaseのConnect → Direct connectionに表示されたHostだけを指定する。
稼働中の配置の環境変数をコンテナ内で照合し、合否だけを出力する。

```bash
/app/.venv/bin/python -I -B - 'DEPLOYMENT_ID' 'db.example-project.supabase.co' <<'PY'
import os
import re
import sys

try:
    from sqlalchemy.engine import make_url

    expected_deployment, expected_host = sys.argv[1:]
    url = make_url(os.environ["DATABASE_URL"])
    matches = (
        os.environ.get("RAILWAY_DEPLOYMENT_ID") == expected_deployment
        and os.environ.get("RAILWAY_SERVICE_NAME") == "api"
        and re.fullmatch(r"db\.[a-z0-9-]+\.supabase\.co", expected_host) is not None
        and url.drivername == "postgresql+psycopg"
        and url.host == expected_host
        and url.port == 5432
        and dict(url.query) == {"sslmode": "verify-full", "connect_timeout": "5"}
        and not any(os.environ.get(name) for name in ("PGHOSTADDR", "PGSERVICE"))
    )
except Exception:
    matches = False

print("API_DIRECT_HOST_MATCH=true" if matches else "API_DIRECT_HOST_MATCH=false")
sys.exit(0 if matches else 1)
PY
```

URLのクエリに接続先の指定があると、SQLAlchemyがURL本体のホストを上書きすることがある。
APIでは[限定配置のDB接続](#限定配置のdb接続)で定めた2つのパラメータに限り、libpqの`PGHOSTADDR`・`PGSERVICE`による接続先の指定も除外する。
`API_DIRECT_HOST_MATCH=true`と終了0を確認できた場合に、[共通の復旧確認](#共通の復旧確認と取得再開)で実際のTLS接続とAPIの読み取りを確認する。
配置や実行環境を特定できない場合、または照合に失敗した場合は切替完了を保留し、`fetch-job`の取得停止を維持する。

### 共通の復旧確認と取得再開

1. 対象DBへのDirect接続、ホスト名と証明書を検証するTLS、専用ロールの権限・期限、revisionを照合する。
2. APIに公開ドメイン・TCP Proxyがないことを確かめ、内部APIの一覧とカテゴリ、Webの一覧と絞り込みを照合する。
   限定配置では[認証と閲覧制限の合格条件](#検証と停止復旧)、一般公開時は公開構成の[過剰要求対策](#一般公開前の過剰要求対策)を適用する。
   照合は制限された経路から行い、新しい接続先での利用者向け閲覧は合格まで保留する。
   公開経路を再開した後も応答を確認し、不一致や情報露出があれば公開経路を閉じる。
3. 取得再開の前にRailwayのプラン・費用余力、Supabaseの運転基準（DB 400 MB・ディスク1.6 GB・当期Egress 4 GB）、保存用ロールの有効性、停止・復帰に関わる各runのログとDBの保存状態を照合する。
   接続先を変更した場合は、Cronを解除したまま`fetch-job`に反映した接続設定で[取得を伴わないDB接続診断](scheduled-fetch.md#db権限と実行保護)を行う。
   診断用の起動に配置変更が必要な場合は別承認を得て診断コマンドだけを起動し、診断後は`prepare-only`に戻す。
   新プロジェクトのDirect Hostとの一致と診断の成功を確認し、再開時は確認済みの接続設定を使う。
   復元先のrevisionとカテゴリ・キーワード定義を、再開に使う実配置のマイグレーションと同梱CSVに照合する。
   DB接続診断や全件重複のrunでは、新規記事の分類に必要な定義の一致までは確認できない。
   接続先・定義・権限の不一致や未確認、診断失敗、運転条件を満たさない場合は、手動再実行とCron再開を保留する。
   元DBを確認できる間は、保存状態を確定してから再開を判断する。

#### 元DBを失った場合の取得再開

旧runの終了と旧DBへの書込み抑止を確認する。
元DBの喪失で直前の保存成否を確定できない場合は、不明な時間帯、失われ得る記事、再取得できる範囲を記録する。
隔離復元、本番切替、前節の接続先・権限・配置とDBの整合を確認したうえで、欠損の可能性を示し、手動取得とCron再開を個別に判断する。

### バックアップと公開前の復元確認

限定運用中は[初回取得JSONと再構築手順](data-operations.md#永続開発dbで実データを確認する)を保持する。
DB移行や一括更新の前は[変更前バックアップ](scheduled-fetch.md#バックアップの実行と検査)を取得する。
過去の[変更前バックアップの隔離復元](supabase-data-import.md#バックアップと隔離復元)は、その取得方法と収録範囲での実績として扱う。

Basic認証を外して一般公開する直前に、対象・取得方法・影響を示し、別承認後に本番記事のスナップショットを一度取得する。
この作業は[公開前チェック](tasks.md#公開前の再確認と文書点検)に残す。

1. 本番記事と照合基準を同じDB時点から読み取る。
   取得時刻、ファイルのSHA-256、DBのrevision、復元に使ったGitコミットと分類定義、投入手順、照合結果を対応付ける。
   書込みを含む操作の影響を分け、取得物と基準の時点が一致すると確認できる組を採用する。
   保管場所と読出し方法を非公開で記録し、ファイルと照合基準はGit管理外かつ開発コンテナのマウント範囲外に保管する。
   利用できる代替が確認できるまで保持し、元端末の障害で回収できない保管構成ならその制約も記録する。
2. 隔離DBにmigrationと固定カテゴリのseedを適用し、記事の投入と再分類で再構築する。
   [環境間の照合基準](data-operations.md#永続開発dbで実データを確認する)に従い、URLごとにタイトル、公開日、取得元カテゴリ、記事ごとの取得日時を比較する。
   カテゴリ・キーワード定義と、記事URL・カテゴリslugの組で全所属も照合する。
   本番の権限・サービス設定は接続先切替時に別途確認する。
   不一致や未確認があれば公開を保留する。
   [専用runner](testing.md#完成済み実データスナップショットを検証する)は初回と2026年12月22日の全月取得JSONを対象とし、本番記事の復元照合には使用しない。
3. スナップショット以降の記事は[定期取得の巡回上限と停止条件](scheduled-fetch.md#起動コマンドと取得範囲)を踏まえ、公開元から再取得できる範囲で補う。
   スナップショットに収録されず、公開元から消えた記事や巡回範囲外の記事は復元できないことがある。

定常バックアップは、ユーザー登録やブックマークなどユーザー固有のデータを扱う機能の開発時に設計・導入する。
そのデータを保存し始める前に復元を確認する。

## セキュリティ更新と後続タスク

配置直前と一般公開前に、使用するNode.js・Next.js・React・Python依存のセキュリティ情報を確認する。
更新した場合は本番イメージを再ビルドし、依存再現性・回帰確認・配置SHAの照合まで行う。
固定・解決版は各マニフェストとlockfile、残作業は[一般公開前の確認と切り替え](tasks.md#一般公開前の確認と切り替え)で管理する。

### 2026年12月25日の公開候補の判断

- 匿名閲覧では未認証の利用者も一覧やRSCへ到達する。
  [Next.jsの12月の修正](https://nextjs.org/blog/december-2026-security-release)にはProxyの認可に関わるものがあり、実際の迂回の有無を問わず、同梱RSCを含むNext.jsを16.4.5から16.5.2へ更新した。
  ReactとReact DOMの直接依存は19.3.1を維持した。
- 証明書の問題に対し、依存を取得する[uv](https://github.com/astral-sh/uv/security/advisories/GHSA-hq85-5cpj-mr62)を0.11.2から0.13.11へ、APIの[certifi](https://github.com/certifi/python-certifi/security/advisories/GHSA-6q48-6c7w-9gw2)を2026.2.25から2026.10.18へ更新した。
- [FastAPIの大量パラメーター処理の問題](https://github.com/fastapi/fastapi/security/advisories/GHSA-f56c-v883-vx8r)は0.136.0の一覧APIにも該当する。
  APIには公開ドメインもTCP Proxyもなく、匿名閲覧でもWebが内部向けに組み立てる条件はカテゴリ20個と検索語・開始日・終了日・ページの最大24個に限られる。
  0.163.2への更新では既存の`standard`構成に16パッケージが加わるため、今回は現行版を維持した。
  内部からの直接要求にはリスクが残る。
  配置直前と公開前に、APIの非公開と転送条件の上限を再確認する。

[隔離検証の結果](testing.md#phase-8のセキュリティ更新の検証)と本番の稼働版を区別する。
Phase 8を先に`main`へ統合する場合は、Web・APIの[自動配置](https://docs.railway.com/deployments/github-autodeploys)が無効であることを統合前に確認する。
各サービスの配置直後に、有効な配置ID・ソース・イメージdigestと動作を確認してから次へ進む。
`fetch-job`の現行配置ではRollbackとRedeployが利用できなかった。
初回送信時のファイル一覧だけでは現行配置との一致を証明できないため、復旧先と復旧方法が確定するまでジョブの配置は保留する。

### 2026年11月のStarlette更新

2026年11月16日の調査では、Starlette 1.0.0が[公式アドバイザリ](https://github.com/Kludex/starlette/security/advisories)5件の影響範囲に含まれていた。
限定配置の設計ではAPIは内部向けであり、現行APIは対象のフォーム解析、`HTTPEndpoint`、`StaticFiles`、`request.url`に基づくアクセス制御を使っていない。
確認した5件をすべて修正する[最小版の1.3.1](https://github.com/Kludex/starlette/releases/tag/1.3.1)へ更新し、FastAPI 0.136.0との組み合わせを検証した。

- ローカル検証では、lockfileからの導入と既存API unittestを確認した。
  macOSで309件が成功し、スキップされたLinux専用9件はLinux arm64のコンテナで成功した。
- 隔離したAPIイメージでは依存版、`/health`、合成記事62件の一覧、固定カテゴリ10件、OpenAPI、末尾スラッシュ補正の`307`と`Location`を確認した。
  `scheduled-job`イメージでは同じ依存版と、通信を遮断した`prepare-only`の正常終了を確認した。
- 更新前の本番APIは公開ドメインとTCP Proxyがないことをユーザーが確認した。
  更新後は本番APIを再配置し、Railwayの配置画面とWebの動作を確認したとユーザーから報告があった。
  当時の配置候補のlockfileはStarlette 1.3.1とFastAPI 0.136.0を固定している。
  再配置後の実イメージの依存版と、本番のfetch-jobの配置SHA・依存版は未確認である。

一般公開前には過剰要求対策、最新のセキュリティ情報、実測費用、DBの復旧とバックアップ方針を再確認する。

## 定期取得ジョブ

`fetch-job`はAPIと分離した専用保存用ロールで動かし、同じ定期取得管理コマンドを手動実行とRailway Cronに使用する。
Railwayの[標準メール通知への対応](scheduled-fetch.md#異常通知を受けたとき)では、配置の失敗と取得処理の異常終了を区別する。
[週1回程度の実行履歴確認](scheduled-fetch.md#週1回程度の実行履歴確認)に加え、起動設定の変更後や定期取得の再開後は[最初の予定実行の結果](scheduled-fetch.md#予定実行で記事を取得したことの確認)を確認する。
実行コマンド、TLS・権限、バックアップ、費用上限、期限管理、停止・再開は[定期取得ジョブの運用](scheduled-fetch.md)を参照する。
Docker構成とローカル検証は[本番用Docker](production-docker.md#定期取得用scheduled-jobターゲット)と[定期取得管理コマンドの検証](testing.md#定期取得管理コマンドを検証する)に記載する。

初回の手動取得では249件を追加し、既存データ保持・分類・API・Webの正常動作を確認した。
定期取得の導入時に、両方の予定枠の起動・終了と、新着の保存・Web表示・DB件数の一致を確認した。
