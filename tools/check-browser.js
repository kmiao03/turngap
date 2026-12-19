'use strict';

// Optional smoke check. Playwright is only needed to drive the test browser.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const { pathToFileURL } = require('node:url');
const { readFile } = require('node:fs/promises');
const path = require('node:path');
const file = name => path.resolve(__dirname, '..', name);

async function check(browser) {
  const page = await browser.newPage({ offline: true, viewport: { width: 1280, height: 900 } });
  const errors = [];
  const requests = [];
  page.setDefaultTimeout(5000);
  page.on('pageerror', e => errors.push(e.message));
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
  page.on('request', request => { if (!request.url().startsWith('file:')) requests.push(request.url()); });
  // Keep this check separate from the operator's real clipboard.
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'clipboard', { value: { writeText: async s => { window.copied = s; } } });
  });
  await page.goto(pathToFileURL(file('turngap.html')).href);
  const text = selector => page.locator(selector).innerText();
  const demo = require('../examples/first-signal.json').turns;
  assert.equal(await text('#total'), demo[0].events.virtual_signal.toFixed(1));
  assert.match(await text('#demo-tip'), /first write/);
  assert.match(await text('#quiet-audio'), /40\.0 ms/);
  await page.locator('#tracks .plot-row').nth(1).locator('.band').last().click();
  assert.equal(await text('#total'), demo[1].events.virtual_signal.toFixed(1));
  assert.match(await text('#demo-tip'), /wrote silence/);
  assert.match(await text('#quiet-audio'), /360\.0 ms/);
  assert.match(await text('#focus'), /Wait for signal/);
  assert.match(await text('#unknown'), /Device signal write.*Audible onset/);
  await page.click('#benchmark');
  assert.equal(await page.isVisible('#demo-tip'), false);
  assert.equal(await text('#total'), '3,697.3');
  assert.equal(await page.isVisible('#quiet-audio'), false);
  assert.match(await text('#route'), /First non-silent write call/);
  assert.match(await text('#unknown'), /Write completion.*Audible onset/);
  await page.click('#copy');
  assert.match(await page.evaluate(() => window.copied), /First device write call.*First non-silent write call/);
  const [fish] = await Promise.all([page.waitForEvent('download'), page.click('#export')]);
  const trial = JSON.parse(await readFile(await fish.path(), 'utf8')).turns[0].events;
  assert.equal(trial.signal_write_call, 3697.288);
  assert.equal(trial.signal_write, undefined);
  assert.match(await text('#focus'), /522.5 ms longer/);
  await page.click('#replay');
  assert.equal(await text('#replay'), 'Stop');
  await page.waitForFunction(() => document.querySelector('#plot').style.getPropertyValue('--progress') !== '');
  await page.click('#replay');
  await page.locator('#tracks .row-label').nth(1).click();
  assert.equal(await text('#total'), '3,507.5');
  await page.locator('#breakdown button').nth(2).click();
  assert.match(await text('#focus'), /2,070.4/);
  await page.click('#lab');
  assert.equal(await text('#total'), '360.0');
  await page.uncheck('#boundaries');
  assert.equal(await page.locator('#breakdown button').count(), 1);
  await page.check('#boundaries');
  await page.locator('#delay').fill('0');
  assert.match(await text('h1'), /Control/);
  await page.locator('#delay').fill('500');
  assert.equal(await text('#total'), '660.0');
  await page.click('#open');
  await page.fill('#paste', '{"private":"invalid"}');
  await page.click('#inspect');
  assert.equal(await page.isVisible('#error'), true);
  assert.doesNotMatch(await text('#error'), /private/);
  await page.setInputFiles('#file', file('examples/amadeus-markers.txt'));
  await page.waitForSelector('#importer', { state: 'hidden' });
  assert.equal(await text('#total'), '1,012.1');
  assert.match(await text('#meta'), /Synthetic/);
  assert.match(await text('#route'), /LLM request.*Playback marker/);
  assert.match(await text('#unknown'), /Signal write.*Audible onset/);

  await page.click('#open');
  await page.setInputFiles('#file', file('examples/first-signal.json'));
  await page.waitForSelector('#importer', { state: 'hidden' });
  assert.equal(await text('#total'), demo[0].events.virtual_signal.toFixed(1));
  assert.equal(await page.isVisible('#demo-tip'), false);
  await page.locator('#tracks .plot-row').nth(1).locator('.band').last().click();
  assert.match(await text('#focus'), /Wait for signal/);
  assert.match(await text('#unknown'), /Device signal write.*Audible onset/);

  await page.click('#open');
  await page.fill('#paste', JSON.stringify({ version: 1, turns: [{
    events: { last_active_read: 0, virtual_write: 70, virtual_signal: 70 },
    virtual_audio: { output_hz: 16000, silent_frames: 0, offset_in_signal_block: 4000, comment: 'private' }
  }] }));
  await page.click('#inspect');
  assert.equal(await text('#total'), '70.0');
  assert.match(await text('#quiet-audio'), /250\.0 ms of that audio is inside/);
  await page.click('#copy');
  assert.match(await page.evaluate(() => window.copied), /Leading quiet audio · 250\.0 ms/);
  assert.doesNotMatch(await page.evaluate(() => window.copied), /private/);

  const events = { speech_end: 0, asr_final: 200, playback_marker: 850 };
  await page.click('#open');
  await page.fill('#paste', JSON.stringify({
    version: 1, synthetic: true, turns: [{ id: 'private_id', events, prompt: 'private_text' }]
  }));
  await page.click('#inspect');
  await page.click('#copy');
  const copied = await page.evaluate(() => window.copied);
  assert.equal(await page.isVisible('#quiet-audio'), false);
  assert.doesNotMatch(copied, /quiet audio/);
  assert.match(copied, /850 ms/);
  assert.doesNotMatch(copied, /private/);
  const [download] = await Promise.all([page.waitForEvent('download'), page.click('#export')]);
  const saved = JSON.parse(await readFile(await download.path(), 'utf8'));
  assert.deepEqual(saved, { version: 1, synthetic: true, turns: [{ id: '1', events }] });

  for (const width of [320, 390, 768, 1024, 1440]) {
    await page.setViewportSize({ width, height: 840 });
    for (const id of ['custom', 'lab', 'benchmark', 'demo']) {
      await page.click('#' + id);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      assert.equal(overflow, 0, id + ' overflows at ' + width);
    }
  }
  assert.deepEqual(requests, []);
  assert.deepEqual(errors, []);
  console.log('Offline browser checks passed. No external requests.');
}

(async function main() {
  const browser = await chromium.launch({ channel: process.env.CHROME_CHANNEL || 'chrome' });
  try {
    await check(browser);
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
