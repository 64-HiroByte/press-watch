import { expect, test } from "../support/production-test";
import {
  control,
  publicInvalidAuthPort,
  unavailableServers,
  webOrigin,
} from "../support/access-servers";

test("公開時はBasic認証設定がなくても匿名で記事を閲覧できる", async ({
  page,
  request,
  httpCredentials,
}) => {
  expect(httpCredentials).toBeUndefined();
  expect((await request.post(`${control}/__reset`, { data: {} })).ok()).toBe(true);
  expect((await page.goto("/"))?.status()).toBe(200);
  await expect(page.getByRole("link", { name: "API由来の報道発表" })).toBeVisible();
});

test("公開時は不正なBasic認証設定が残っていても匿名で閲覧できる", async ({ request }) => {
  expect((await request.post(`${control}/__reset`, { data: {} })).ok()).toBe(true);
  const origin = webOrigin(publicInvalidAuthPort);
  expect((await fetch(`${origin}/health`)).status).toBe(200);
  const response = await fetch(origin);
  expect(response.status).toBe(200);
  expect(await response.text()).toContain("API由来の報道発表");
});

for (const { port, label } of unavailableServers) {
  test(`${label}なら一覧とヘルスチェックを503にしAPIへ送らない`, async ({ request }) => {
    expect((await request.post(`${control}/__reset`, { data: {} })).ok()).toBe(true);
    for (const path of ["/", "/health"]) {
      const response = await fetch(`${webOrigin(port)}${path}`);
      expect(response.status).toBe(503);
      expect(response.headers.get("cache-control")).toBe("private, no-store");
    }
    expect(await (await request.get(`${control}/__requests`)).json()).toEqual([]);
  });
}
