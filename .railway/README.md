# Railway設定

`railway.ts`は、Web・API・取得ジョブの配置設定を管理する。
`preserve()`を指定した環境変数はRailway上の既存値を保持する。
取得ジョブの実行ターゲットなど、共有する設定値はファイルに記載する。
新環境では環境変数と手動管理項目を別途用意する必要がある。

SDK・CLIの固定版、認証と接続先の確認、取り込み・照合の手順は[Railway設定のファイル管理](../docs/deployment.md#railway設定のファイル管理)に従う。
実環境へのアクセスは、対象と影響を示して承認を得てから行う。

```bash
pnpm typecheck:railway
pnpm plan:railway
```

planは終了コード0と変更ゼロを確認する。
適用・再配置・CI自動適用は今回の対象外である。
