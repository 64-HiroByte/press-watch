import { control } from "../support/access-servers";
import { expect, test } from "../support/production-test";
import { testBasicAuthHeaders } from "../support/basic-auth";
import { expectSourceLink } from "../support/source-link";

test("環境省の出典リンクとPressWatchによる一覧作成・独自分類を表示する", async ({
  page,
  request,
}) => {
  expect((await request.post(`${control}/__reset`, { data: {} })).ok()).toBe(true);
  await page.goto("/");
  await expectSourceLink(page);
  await expect(page.getByText("出典：", { exact: false })).toBeVisible();
  await expect(page.getByText(/この一覧はPressWatchが作成/)).toBeVisible();
  await expect(page.getByText(/一覧と絞り込み.*カテゴリ.*PressWatch独自の分類/)).toBeVisible();
});

test("ヘルスチェック、一覧、静的ファイル、RSCと先読みをキャッシュさせない", async ({
  request,
  baseURL,
  httpCredentials,
}) => {
  expect((await request.post(`${control}/__reset`, { data: {} })).ok()).toBe(true);
  const health = await fetch(`${baseURL}/health`);
  expect(health.status).toBe(200);
  expect(health.headers.get("cache-control")).toBe("private, no-store");
  expect(await health.text()).toBe("ok\n");
  expect(await (await request.get(`${control}/__requests`)).json()).toEqual([]);

  const headers = httpCredentials ? testBasicAuthHeaders : {};
  const home = await fetch(`${baseURL}/`, { headers });
  expect(home.status).toBe(200);
  expect(home.headers.get("cache-control")).toBe("private, no-store");
  const html = await home.text();
  expect(html).toContain("API由来の報道発表");
  const assets = html.match(/\/_next\/static\/[^"\s]+\.(?:css|js)(?=")/g) ?? [];
  for (const ext of [".css", ".js"]) {
    const asset = assets.find((path) => path.endsWith(ext));
    expect(asset).toBeDefined();
    const response = await fetch(`${baseURL}${asset}`, { headers });
    expect(response.status).toBe(200);
    expect(response.headers.get("cache-control")).toBe("private, no-store");
  }
  const notices = await fetch(`${baseURL}/third-party-notices.txt`, { headers });
  expect(notices.status).toBe(200);
  expect(notices.headers.get("cache-control")).toBe("private, no-store");
  for (const prefetch of [false, true]) {
    const response = await fetch(`${baseURL}/?_rsc=access-test`, {
      headers: { ...headers, rsc: "1", ...(prefetch ? { "next-router-prefetch": "1" } : {}) },
    });
    expect(response.status).toBe(200);
    expect(response.headers.get("content-type")).toContain("text/x-component");
    expect(response.headers.get("cache-control")).toBe("private, no-store");
    await response.arrayBuffer();
  }
});

test("productionでトップページを表示し、開発画面を公開しない", async ({ page, request }) => {
  expect((await request.post(`${control}/__reset`, { data: {} })).ok()).toBe(true);
  const homeResponse = await page.goto("/");

  expect(homeResponse?.status()).toBe(200);
  await expect(page.getByRole("heading", { name: "報道発表一覧", exact: true })).toBeVisible();

  const mockResponse = await page.goto("/mock");

  expect(mockResponse?.status()).toBe(404);
  await expect(page.getByRole("heading", { name: "一覧Mockの表示確認" })).toHaveCount(0);
  expect((await page.goto("/ui-foundation"))?.status()).toBe(404);
});

test("通常の一覧操作が実時間の補充で429にならない", async ({ page, request, baseURL }) => {
  expect((await request.post(`${control}/__reset`, { data: {} })).ok()).toBe(true);
  const listResponses: number[] = [];
  page.on("response", (response) => {
    const url = new URL(response.url());
    if (url.origin === baseURL && url.pathname === "/") listResponses.push(response.status());
  });

  await page.goto("/");
  const search = page.getByRole("button", { name: "検索", exact: true });
  const result = page.getByRole("link", { name: "API由来の報道発表" });
  await expect(result).toBeVisible();
  await expect(search).toBeEnabled();
  await page.getByLabel("キーワード", { exact: true }).fill("water");
  await search.click();
  await expect(page).toHaveURL("/?q=water");
  await expect(search).toBeEnabled();

  await page.getByRole("button", { name: "土壌", exact: true }).click();
  await expect(page).toHaveURL("/?q=water&categories=soil");
  await expect(search).toBeEnabled();

  await page.getByLabel("開始日", { exact: true }).fill("2026-01-01");
  await page.getByLabel("終了日", { exact: true }).fill("2026-01-05");
  await search.click();
  await expect(page).toHaveURL("/?q=water&categories=soil&from=2026-01-01&to=2026-01-05");
  await expect(search).toBeEnabled();

  await page.getByRole("navigation", { name: "ページ送り" }).getByLabel("次のページへ").click();
  await expect(page).toHaveURL((url) => url.searchParams.get("page") === "2");
  await expect(search).toBeEnabled();
  await page.reload();
  await expect(result).toBeVisible();
  await expect(search).toBeEnabled();

  const calls: { path: string; query: string }[] = await (
    await request.get(`${control}/__requests`)
  ).json();
  expect(listResponses.length).toBeGreaterThan(0);
  expect(listResponses).not.toContain(429);
  const datedQuery =
    "?q=water&fixed_category=soil&published_from=2026-01-01&published_to=2026-01-05";
  expect(calls.filter((call) => call.path === "/press-releases").map((call) => call.query)).toEqual(
    [
      "",
      "?q=water",
      "?q=water&fixed_category=soil",
      datedQuery,
      `${datedQuery}&page=2`,
      `${datedQuery}&page=2`,
    ],
  );
  expect(calls).toHaveLength(12);
  console.log(`通常操作の要求数 Web ${listResponses.length}件、模擬API ${calls.length}件`);
});
