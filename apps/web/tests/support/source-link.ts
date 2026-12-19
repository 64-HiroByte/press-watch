import { expect, type Page } from "@playwright/test";

export const sourceURL = "https://www.env.go.jp/press/index.html";

export async function expectSourceLink(page: Page) {
  const link = page.getByRole("link", { name: "環境省「報道発表一覧」", exact: true });
  await expect(link).toBeVisible();
  await expect(link).toHaveAttribute("href", sourceURL);
  await expect(link).toHaveAccessibleDescription("別の画面で開く");
  return link;
}
