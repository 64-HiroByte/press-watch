import { defineConfig, devices } from "@playwright/test";
import { resolve } from "node:path";
import {
  control,
  publicInvalidAuthPort,
  publicPort,
  publicRateLimitServers,
  unavailableServers,
  webOrigin,
} from "./tests/support/access-servers";
import { testBasicAuth, testBasicAuthEnv } from "./tests/support/basic-auth";
import { fixedClockFile, smokeClockFile } from "./tests/support/rate-limit-clock";

const devURL = "http://127.0.0.1:3105";
const productionPort = 3106;
const rateLimitPort = 3111;
const productionURL = webOrigin(productionPort);
const rateLimitURL = webOrigin(rateLimitPort);

// Playwrightが起動元の設定を引き継ぐため、未指定のケースに混入させない。
delete process.env.PRESSWATCH_WEB_ACCESS_MODE;
delete process.env.PRESSWATCH_BASIC_AUTH_USER;
delete process.env.PRESSWATCH_BASIC_AUTH_PASSWORD;

const clockEnv = {
  NODE_OPTIONS: `--require ${resolve("tests/support/server-clock.cjs")}`,
  PRESSWATCH_TEST_CLOCK_FILE: resolve("../../tmp/playwright/server-clock.json"),
};

function productionServer(
  port: number,
  env: Record<string, string>,
  ready: "port" | "health" = "port",
) {
  return {
    command: `pnpm start --hostname 127.0.0.1 --port ${port}`,
    ...(ready === "health" ? { url: `${webOrigin(port)}/health` } : { port }),
    env: {
      NODE_ENV: "production",
      NEXT_TELEMETRY_DISABLED: "1",
      PRESSWATCH_API_BASE_URL: control,
      ...env,
    },
    reuseExistingServer: false,
    timeout: 120_000,
  };
}

export default defineConfig({
  testDir: "./tests/e2e",
  outputDir: "../../tmp/playwright/test-results",
  forbidOnly: !!process.env.CI,
  workers: 1,
  retries: 0,
  reporter: process.env.CI ? [["list"], ["github"]] : "list",
  use: {
    ...devices["Desktop Chrome"],
    viewport: { width: 1280, height: 720 },
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "dev-mock",
      testMatch: "mock.spec.ts",
      use: { baseURL: devURL },
    },
    {
      name: "production-smoke",
      testMatch: [
        "production.spec.ts",
        "browsing.spec.ts",
        "list.spec.ts",
        "search.spec.ts",
        "category.spec.ts",
        "url.spec.ts",
      ],
      use: {
        baseURL: productionURL,
        httpCredentials: { ...testBasicAuth, origin: productionURL },
      },
    },
    {
      name: "public-access",
      testMatch: ["public-access.spec.ts", "browsing.spec.ts"],
      use: { baseURL: webOrigin(publicPort) },
    },
    ...publicRateLimitServers.map(({ name, port }) => ({
      name,
      testMatch: "request-rate-limit.spec.ts",
      use: { baseURL: webOrigin(port) },
    })),
    {
      name: "request-rate-limit",
      testMatch: "request-rate-limit.spec.ts",
      use: {
        baseURL: rateLimitURL,
        httpCredentials: { ...testBasicAuth, origin: rateLimitURL },
      },
    },
  ],
  webServer: [
    {
      command: "node tests/support/api-server.mjs",
      url: `${control}/__ready`,
      reuseExistingServer: false,
      timeout: 10_000,
    },
    {
      command: "pnpm dev --hostname 127.0.0.1 --port 3105",
      url: `${devURL}/third-party-notices.txt`,
      env: { NODE_ENV: "development", NEXT_TELEMETRY_DISABLED: "1" },
      reuseExistingServer: false,
      timeout: 120_000,
    },
    productionServer(
      productionPort,
      {
        ...testBasicAuthEnv,
        ...clockEnv,
        PRESSWATCH_TEST_RATE_LIMIT_CLOCK_FILE: smokeClockFile,
      },
      "health",
    ),
    productionServer(
      rateLimitPort,
      {
        ...testBasicAuthEnv,
        ...clockEnv,
        PRESSWATCH_WEB_ACCESS_MODE: "basic",
        PRESSWATCH_TEST_RATE_LIMIT_CLOCK_FILE: fixedClockFile,
      },
      "health",
    ),
    productionServer(publicPort, {
      ...clockEnv,
      PRESSWATCH_WEB_ACCESS_MODE: "public",
      PRESSWATCH_TEST_RATE_LIMIT_CLOCK_FILE: smokeClockFile,
    }),
    ...publicRateLimitServers.map(({ port, env }) =>
      productionServer(port, {
        ...clockEnv,
        ...env,
        PRESSWATCH_WEB_ACCESS_MODE: "public",
        PRESSWATCH_TEST_RATE_LIMIT_CLOCK_FILE: fixedClockFile,
      }),
    ),
    productionServer(publicInvalidAuthPort, {
      ...testBasicAuthEnv,
      PRESSWATCH_WEB_ACCESS_MODE: "public",
      PRESSWATCH_BASIC_AUTH_USER: "invalid:user",
    }),
    ...unavailableServers.map(({ port, env }) => productionServer(port, env)),
  ],
});
