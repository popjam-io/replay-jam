import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import { chromium } from "playwright-core";

const base = process.env.REPLAY_JAM_WEB_TEST_URL || "http://127.0.0.1:4178";
const adminToken = process.env.REPLAY_JAM_WEB_ADMIN_TOKEN;
const selfhost = Boolean(adminToken);
const prefix = selfhost ? "web-selfhost" : "web";
const output = new URL("../../artifacts/private/", import.meta.url);
await mkdir(output, { recursive: true });
const browser = await chromium.launch({ headless: true });
const failures = [];
const requests = [];
const results = [];
try {
  const context = await browser.newContext({
    viewport: { width: 1440, height: 1000 },
    permissions: ["clipboard-read", "clipboard-write"],
  });
  const page = await context.newPage();
  page.on("pageerror", (error) => failures.push(error.message));
  page.on("request", (request) => requests.push(request.url()));
  if (selfhost) {
    assert.equal((await fetch(`${base}/api/sessions`)).status, 401);
    await page.goto(`${base}/app`);
    await page.getByLabel("Admin token").fill(adminToken);
    await page.getByRole("button", { name: "Open workspace" }).click();
    results.push(
      "Self-hosted: private API rejects unauthenticated access; browser token login succeeds",
    );
  } else {
    await page.goto(base);
    await page.getByRole("heading", { name: /Find where/ }).waitFor();
    await page
      .getByRole("button", { name: "Play recording", exact: true })
      .waitFor({ state: "visible" });
    await page.waitForFunction(
      () => !document.querySelector(".play-toggle")?.disabled,
    );
    await page.waitForTimeout(900);
    await page.screenshot({
      path: new URL("web-landing-desktop.png", output).pathname,
      fullPage: true,
    });
    await page.getByRole("link", { name: "Explore the demo" }).click();
  }
  await page.getByRole("heading", { name: "Worth a second look." }).waitFor();
  if (selfhost) assert.ok((await page.locator(".problem-card").count()) >= 2);
  else assert.equal(await page.locator(".problem-card").count(), 2);
  await page.screenshot({
    path: new URL(`${prefix}-problems-desktop.png`, output).pathname,
    fullPage: true,
  });
  await page
    .locator(".problem-card")
    .filter({ hasText: "Save fails without telling the user" })
    .first()
    .click();
  await page
    .getByRole("heading", { name: "Silent failure when saving a brand" })
    .waitFor();
  await page.waitForFunction(
    () => !document.querySelector(".play-toggle")?.disabled,
  );
  const jump = page.getByRole("button", {
    name: "Jump to 0:08: Save fails without telling the user",
  });
  await jump.click();
  assert.equal(
    await page
      .getByRole("slider", { name: "Position in recording" })
      .inputValue(),
    "8133",
  );
  const replayText = await page
    .locator('iframe[title="Sandboxed session recording"]')
    .evaluate(
      (frame) =>
        frame.contentDocument?.querySelector(".replayer-wrapper > iframe")
          ?.contentDocument?.body.innerText,
    );
  assert.match(replayText || "", /Save brand profile/);
  const useful = page.getByRole("button", { name: "Mark finding useful" });
  if ((await useful.getAttribute("aria-pressed")) === "true")
    await useful.click();
  await useful.click();
  await page.waitForFunction(
    () =>
      document
        .querySelector('[aria-label="Mark finding useful"]')
        ?.getAttribute("aria-pressed") === "true",
  );
  await page.getByRole("button", { name: "Copy issue with evidence" }).click();
  const clipboard = await page.evaluate(() => navigator.clipboard.readText());
  assert.match(clipboard, /Show an error when saving a brand profile fails/);
  assert.match(clipboard, /\?t=8\.133/);
  await page.screenshot({
    path: new URL(`${prefix}-review-desktop.png`, output).pathname,
    fullPage: true,
  });
  await page.getByRole("link", { name: "Next", exact: true }).click();
  await page
    .getByRole("heading", { name: "A generation that never finishes" })
    .waitFor();
  await page.getByRole("link", { name: "Settings", exact: true }).click();
  await page.getByRole("heading", { name: "Your workbench." }).waitFor();
  assert.equal(
    await page.getByRole("button", { name: "Save settings" }).isDisabled(),
    !selfhost,
  );
  results.push(
    "Desktop: findings, timestamp seek, actual DOM playback, feedback, issue copy, queue navigation, settings",
  );
  const mobile = await browser.newPage({
    viewport: { width: 390, height: 844 },
    isMobile: true,
    deviceScaleFactor: 1,
    hasTouch: true,
    storageState: selfhost ? await context.storageState() : undefined,
  });
  mobile.on("pageerror", (error) => failures.push(error.message));
  mobile.on("request", (request) => requests.push(request.url()));
  if (!selfhost) {
    await mobile.goto(base);
    await mobile.waitForFunction(
      () => !document.querySelector(".play-toggle")?.disabled,
    );
    assert.equal(
      await mobile.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
      true,
      "Landing must not overflow on mobile",
    );
    await mobile.waitForTimeout(900);
    await mobile.screenshot({
      path: new URL("web-landing-mobile.png", output).pathname,
      fullPage: true,
    });
  }
  await mobile.goto(
    `${base}/app/sessions/d80a7590-308b-4814-9301-88756f5a6401?t=8.133`,
  );
  await mobile.waitForFunction(
    () => !document.querySelector(".play-toggle")?.disabled,
  );
  assert.equal(
    await mobile.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
    true,
    "Session view must not overflow on mobile",
  );
  await mobile
    .getByRole("button", { name: "Play recording", exact: true })
    .click();
  await mobile.waitForTimeout(500);
  await mobile
    .getByRole("button", { name: "Pause recording", exact: true })
    .click();
  await mobile.screenshot({
    path: new URL(`${prefix}-review-mobile.png`, output).pathname,
    fullPage: true,
  });
  await mobile
    .getByRole("button", {
      name: "Jump to 0:08: Save fails without telling the user",
    })
    .click();
  await mobile.waitForTimeout(450);
  const playerTop = await mobile
    .locator(".review-stage")
    .evaluate((node) => node.getBoundingClientRect().top);
  assert.ok(
    playerTop >= -5 && playerTop < 120,
    "Mobile finding must scroll back to the player",
  );
  results.push(
    "Mobile Chromium 390px: no horizontal overflow, responsive replay, play and pause",
  );
  assert.deepEqual(failures, [], "No uncaught browser errors");
  if (!selfhost)
    assert.deepEqual(
      requests.filter((url) => url.includes("/api/")),
      [],
      "Static demo must not contact a backend or collect recordings",
    );
  assert.deepEqual(
    requests.filter(
      (url) =>
        !url.startsWith(base) &&
        !url.startsWith("data:") &&
        !url.startsWith("blob:"),
    ),
    [],
    "Demo assets must be local",
  );
  results.push(
    selfhost
      ? "Self-hosted: authenticated playback on desktop and mobile, no remote assets or uncaught errors"
      : "Static demo: no /api requests, no remote assets, no uncaught JavaScript errors",
  );
  const report = { passed: true, browser: "Chromium", results, model_calls: 0 };
  await writeFile(
    new URL(`${prefix}-smoke.json`, output),
    JSON.stringify(report, null, 2),
  );
  console.log(JSON.stringify(report));
} finally {
  await browser.close();
}
