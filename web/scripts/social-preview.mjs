import { readFile, writeFile } from "node:fs/promises";
import { chromium } from "playwright-core";

// Only the approved synthetic screenshot is used. Do not substitute customer media.
const screenshot = await readFile(
  new URL("../../docs/assets/replay-jam-preview.png", import.meta.url),
);
const font = async (name) =>
  (
    await readFile(
      new URL(`../node_modules/@fontsource/${name}`, import.meta.url),
    )
  ).toString("base64");
const sans = await font("dm-sans/files/dm-sans-latin-500-normal.woff2");
const serif = await font(
  "instrument-serif/files/instrument-serif-latin-400-italic.woff2",
);
const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630" role="img" aria-labelledby="title description">
<title id="title">Replay Jam</title>
<desc id="description">Find where people get stuck. Replay the evidence. A real synthetic session recording with an illustrative saved finding. Built by Doruk at POPJAM.</desc>
<defs>
  <style>@font-face{font-family:DM;src:url(data:font/woff2;base64,${sans})} @font-face{font-family:Instrument;src:url(data:font/woff2;base64,${serif});font-style:italic}text{font-family:DM,sans-serif}</style>
  <clipPath id="recording"><rect x="606" y="170" width="548" height="335" rx="0"/></clipPath>
</defs>
<rect width="1200" height="630" fill="#f6f3eb"/>
<path d="M58 110H1154M58 536H1154" stroke="#d7d9ca"/>
<rect x="58" y="44" width="41" height="41" rx="10" fill="#ed654b" transform="rotate(-5 78 64)"/>
<path d="M72 55v20M79 54v22l17-11z" fill="#25251f" stroke="#25251f" stroke-width="2" stroke-linecap="round"/>
<text x="113" y="74" fill="#25251f" font-size="29" letter-spacing="-1.1">Replay Jam<tspan fill="#df593e">.</tspan></text>
<text x="1154" y="69" text-anchor="end" font-size="10" letter-spacing="1.6" fill="#717663">OPEN SOURCE SESSION REPLAY</text>
<text x="58" y="209" font-size="43" letter-spacing="-1.6" fill="#25251f">Find where people</text>
<text x="58" y="262" font-size="43" letter-spacing="-1.6" fill="#25251f">get stuck.</text>
<text x="58" y="326" style="font-family:Instrument,serif;font-style:italic" font-size="52" letter-spacing="-1" fill="#df593e">Replay the evidence.</text>
<text x="58" y="387" font-size="17" fill="#727963">Session replay with an AI reviewer.</text>
<text x="58" y="415" font-size="17" fill="#727963">A finding. A timestamp. The recording.</text>
<rect x="605" y="137" width="550" height="369" rx="9" fill="#fffefb" stroke="#cfd5c2"/>
<path d="M606 170H1154" stroke="#d6ddc9"/>
<circle cx="621" cy="154" r="3" fill="#c4cdb5"/><circle cx="631" cy="154" r="3" fill="#c4cdb5"/><circle cx="641" cy="154" r="3" fill="#c4cdb5"/>
<text x="1138" y="158" font-size="9" text-anchor="end" fill="#7a8866">SYNTHETIC DEMO · SAVED EXAMPLE FINDINGS</text>
<image x="485.25" y="20.46" width="668.75" height="578.19" href="data:image/png;base64,${screenshot.toString("base64")}" clip-path="url(#recording)"/>
<text x="58" y="582" font-size="16" fill="#50583f">Built by Doruk at POPJAM</text>
<text x="1154" y="582" text-anchor="end" font-size="16" fill="#50583f">replay.popjam.io</text>
</svg>`;
const publicDirectory = new URL("../public/", import.meta.url);
await writeFile(new URL("social-preview.svg", publicDirectory), svg);
const browser = await chromium.launch({ headless: true });
try {
  const page = await browser.newPage({
    viewport: { width: 1200, height: 630 },
    deviceScaleFactor: 1,
  });
  await page.setContent(
    `<html><head><style>html,body{margin:0;width:1200px;height:630px;overflow:hidden}svg{display:block}</style></head><body>${svg}</body></html>`,
  );
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({
    path: new URL("social-preview.png", publicDirectory).pathname,
  });
} finally {
  await browser.close();
}
console.log(
  "Created web/public/social-preview.svg and social-preview.png from the approved synthetic screenshot.",
);
