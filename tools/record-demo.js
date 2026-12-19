'use strict';

// Optional README recording. Uses the real viewer, a separate offline browser and
// a visible pointer. Stepping the browser clock keeps Replay smooth on slow hosts.
const { chromium } = require('playwright');
const sharp = require('sharp');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '..');

async function record(browser) {
  const page = await browser.newPage({ offline: true, viewport: { width: 940, height: 900 } });
  const frames = [], delay = [];
  const start = new Date('2026-01-01T12:00:00Z');
  await page.clock.install({ time: start });
  await page.clock.pauseAt(new Date(start.getTime() + 10000));
  await page.goto(pathToFileURL(path.join(root, 'turngap.html')).href);
  const chart = await page.locator('.chart').boundingBox();
  const clip = { x: 0, y: 0, width: 940, height: Math.ceil(chart.y + chart.height) + 14 };
  await page.evaluate(() => {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.id = 'pointer';
    svg.setAttribute('viewBox', '0 0 40 40');
    svg.style.cssText = 'position:fixed;width:40px;height:40px;pointer-events:none;z-index:10';
    const cursor = document.createElementNS(svg.namespaceURI, 'path');
    cursor.setAttribute('d', 'M9 8 L10 29 L15 24 L19 33 L23 31 L19 22 L26 22 Z');
    cursor.style.cssText = 'fill:#13213b;stroke:white;stroke-width:1.7;stroke-linejoin:round';
    svg.append(cursor);
    document.body.append(svg);
  });
  let x = 805, y = 306;
  async function capture(ms) {
    await page.mouse.move(x, y);
    await page.evaluate(([x, y]) => {
      const style = document.getElementById('pointer').style;
      style.left = (x - 9) + 'px';
      style.top = (y - 8) + 'px';
    }, [x, y]);
    frames.push(await page.screenshot({ clip }));
    delay.push(ms);
    await page.clock.runFor(ms);
  }
  async function click(locator, fraction = 0.5) {
    const box = await locator.boundingBox();
    const a = x, b = y;
    for (let i = 1; i <= 10; i++) {
      const t = (1 - Math.cos(Math.PI * i / 10)) / 2;
      x = a + t * (box.x + box.width * fraction - a);
      y = b + t * (box.y + box.height / 2 - b);
      await capture(i === 10 ? 210 : 50);
    }
    await page.mouse.click(x, y);
  }
  await capture(1500);
  await click(page.locator('#replay'));
  assert.equal(await page.locator('#replay').innerText(), 'Stop');
  for (let i = 0; i < 32; i++) await capture(60);
  await capture(800);
  await click(page.locator('#tracks .plot-row').nth(1).locator('.band').last(), 0.69);
  assert.match(await page.locator('#demo-tip').innerText(), /wrote silence/);
  await capture(3100);
  const output = path.join(root, 'docs/demo.gif');
  await sharp(frames, { join: { animated: true } })
    .gif({ loop: 0, delay, dither: 0, effort: 7, interFrameMaxError: 2 })
    .toFile(output);
  const info = await sharp(output, { animated: true }).metadata();
  console.log(info.pages, 'frames,', info.delay.reduce((a, b) => a + b, 0), 'ms');
}

(async () => {
  const browser = await chromium.launch({ channel: process.env.CHROME_CHANNEL || 'chrome' });
  try { await record(browser); } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
