import { testBasicAuthEnv } from "./basic-auth";

export const webOrigin = (port: number) => `http://127.0.0.1:${port}`;
export const control = webOrigin(3107);
export const publicPort = 3112;
export const publicInvalidAuthPort = 3117;

export const publicRateLimitServers = [
  { name: "public-rate-limit", port: 3114, env: testBasicAuthEnv },
  { name: "public-rate-limit-no-credentials", port: 3118, env: {} },
] as const;

export const unavailableServers = [
  {
    port: 3110,
    label: "モード未指定・空のパスワード",
    env: { ...testBasicAuthEnv, PRESSWATCH_BASIC_AUTH_PASSWORD: "" },
  },
  {
    port: 3113,
    label: "末尾に空白のある公開設定",
    env: { ...testBasicAuthEnv, PRESSWATCH_WEB_ACCESS_MODE: "public " },
  },
  {
    port: 3115,
    label: "空の公開設定",
    env: { ...testBasicAuthEnv, PRESSWATCH_WEB_ACCESS_MODE: "" },
  },
  {
    port: 3116,
    label: "basic・認証設定なし",
    env: { PRESSWATCH_WEB_ACCESS_MODE: "basic" },
  },
] as const;
