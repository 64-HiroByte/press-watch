import { control } from "../support/access-servers";
import { expect, test } from "../support/production-test";
import { testBasicAuthHeaders } from "../support/basic-auth";

test("未認証の一覧要求を拒否しAPIへ送らない", async ({ request, baseURL }) => {
  expect((await request.post(`${control}/__reset`, { data: {} })).ok()).toBe(true);

  const response = await fetch(`${baseURL}/`);

  expect(response.status).toBe(401);
  expect(response.headers.get("www-authenticate")).toMatch(/^Basic realm=/);
  expect(await (await request.get(`${control}/__requests`)).json()).toEqual([]);
});

test("認証済みの取得後も未認証の派生要求を拒否する", async ({ request, baseURL }) => {
  expect((await request.post(`${control}/__reset`, { data: {} })).ok()).toBe(true);
  const allowed = await fetch(`${baseURL}/`, { headers: testBasicAuthHeaders });
  expect(allowed.status).toBe(200);
  expect(allowed.headers.get("cache-control")).toBe("private, no-store");
  const html = await allowed.text();
  expect(html).toContain("API由来の報道発表");
  const assets = html.match(/\/_next\/static\/[^"\s]+\.(?:css|js)(?=")/g) ?? [];
  const paths = ["/third-party-notices.txt", ...new Set(assets)];
  expect(assets.length).toBeGreaterThan(0);
  const calls = await (await request.get(`${control}/__requests`)).json();
  expect(calls).toHaveLength(2);
  for (const [path, headers] of [
    ["/", { authorization: "Basic aW52YWxpZDppbnZhbGlk" }],
    ["/", {}],
    ["/?_rsc=auth-test", { rsc: "1" }],
    ["/?_rsc=auth-test", { rsc: "1", "next-router-prefetch": "1" }],
    ...paths.map((path) => [path, {}] as const),
  ] as const) {
    const response = await fetch(`${baseURL}${path}`, { headers });
    expect(response.status).toBe(401);
    expect(response.headers.get("www-authenticate")).toMatch(/^Basic realm=/);
    expect(response.headers.get("cache-control")).toBe("private, no-store");
    expect(await response.text()).toBe("Unauthorized");
  }
  expect(await (await request.get(`${control}/__requests`)).json()).toEqual(calls);
});
