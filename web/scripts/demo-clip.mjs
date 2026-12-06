import { mkdir, rename } from "node:fs/promises";
import { chromium } from "playwright-core";

const base = process.env.REPLAY_JAM_WEB_TEST_URL || "http://127.0.0.1:4178";
const output = new URL("../../artifacts/private/", import.meta.url);
await mkdir(output, { recursive: true });
const browser = await chromium.launch({ headless: true });
const context = await browser.newContext({
  viewport: { width: 1440, height: 1000 },
  deviceScaleFactor: 1,
  permissions: ["clipboard-read", "clipboard-write"],
  recordVideo: { dir: output.pathname, size: { width: 1440, height: 1000 } },
});
const page = await context.newPage();
const caption = async (text) =>
  page.evaluate((value) => {
    let node = document.querySelector("#demo-caption");
    if (!node) {
      node = document.createElement("div");
      node.id = "demo-caption";
      Object.assign(node.style, {
        position: "fixed",
        bottom: "24px",
        left: "50%",
        transform: "translateX(-50%)",
        background: "#25251f",
        color: "#fffef9",
        padding: "15px 25px",
        borderRadius: "8px",
        font: '500 16px "DM Sans", sans-serif',
        zIndex: "1000",
        boxShadow: "0 8px 25px #25251f33",
        whiteSpace: "nowrap",
        pointerEvents: "none",
      });
      document.body.append(node);
    }
    node.textContent = value;
  }, text);
try {
  await page.goto(`${base}/app`);
  await page.getByRole("heading", { name: "Worth a second look." }).waitFor();
  await caption("Start with a finding. This is a saved synthetic example.");
  await page.waitForTimeout(3800);
  await page.locator(".problem-card").first().click();
  await page.waitForFunction(
    () => !document.querySelector(".play-toggle")?.disabled,
  );
  await caption("Click the timestamp to see what happened.");
  await page.waitForTimeout(2200);
  await page
    .getByRole("button", {
      name: "Jump to 0:08: Save fails without telling the user",
    })
    .click();
  await page.waitForTimeout(1700);
  await page
    .getByRole("button", { name: "Play recording", exact: true })
    .click();
  await caption("The save fails twice. The form never shows an error.");
  await page.waitForTimeout(5300);
  await page
    .getByRole("button", { name: "Pause recording", exact: true })
    .click();
  await page.getByRole("button", { name: "Mark finding useful" }).click();
  await caption("Review the evidence. Keep the final call.");
  await page.waitForTimeout(3300);
  await page.getByRole("button", { name: "Copy issue with evidence" }).click();
  await caption("Copy an issue with the evidence and a replay link.");
  await page.waitForTimeout(4300);
  await page.getByRole("link", { name: "Replay Jam home" }).click();
  await page.getByRole("heading", { name: /Find where/ }).waitFor();
  await caption("Replay Jam. Built by Doruk at POPJAM.");
  await page.waitForTimeout(9000);
  const video = page.video();
  await context.close();
  if (!video) throw new Error("No video recording was created");
  const destination = new URL("replay-jam-demo.webm", output).pathname;
  await rename(await video.path(), destination);
  console.log(
    JSON.stringify({
      video: destination,
      synthetic: true,
      saved_report: true,
      model_calls: 0,
    }),
  );
} finally {
  await browser.close();
}
