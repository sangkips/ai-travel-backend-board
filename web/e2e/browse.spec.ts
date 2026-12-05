import { expect, test, type APIRequestContext } from "@playwright/test";

// The browser tests' own API stack (make web-e2e).
const API = "http://localhost:18000/graphql";

async function graphql(request: APIRequestContext, query: string, token?: string) {
  const response = await request.post(API, {
    data: { query },
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  const body = await response.json();
  expect(body.errors).toBeUndefined();
  return body.data;
}

test("a Place near Nairobi shows on the real map and in the list, and opens its page", async ({ page, request }) => {
  const tag = Date.now();
  const { signUp } = await graphql(
    request,
    `mutation { signUp(data: {name: "Discoverer", email: "d-${tag}@example.com", role: TOURIST, password: "supersecret"}) { accessToken } }`,
  );
  const name = `Uhuru Park ${tag}`;
  await graphql(
    request,
    `mutation { createPlace(data: {name: "${name}", lat: -1.2890, lng: 36.8160, kind: ATTRACTION}) { id } }`,
    signUp.accessToken,
  );

  // No location permission: the map opens over Nairobi.
  await page.goto("/");

  await expect(
    page.getByRole("list", { name: "Places nearby" }).getByRole("link", { name: new RegExp(name) }),
  ).toBeVisible();
  const pin = page.getByRole("region", { name: "Map" }).getByRole("button", { name: `${name}, Unrated` });
  await expect(pin).toBeVisible();
  await expect(page.locator(".maplibregl-canvas")).toBeVisible(); // the real map drew

  await pin.click();
  await expect(page.getByRole("heading", { name })).toBeVisible();
});
