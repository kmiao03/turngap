'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { createHash } = require('node:crypto');
const { build } = require('../tools/build.js');
const { parse, exportTrace } = require('../src/core.js');
const { experiment } = require('../src/experiment.js');

test('standalone viewer matches source and allows only the bundled script', () => {
  const html = readFileSync(require.resolve('../turngap.html'), 'utf8');
  assert.equal(html === build(), true, 'Run node tools/build.js to update turngap.html');
  const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];
  assert.equal(scripts.length, 1);
  const hash = createHash('sha256').update(scripts[0][1]).digest('base64');
  assert.ok(html.includes("script-src 'sha256-" + hash + "';"));
  assert.ok(html.includes("default-src 'none'"));
  assert.ok(html.includes("connect-src 'none'"));
  assert.doesNotMatch(html, /<(?:script|img|link|iframe|video|audio)\b[^>]+(?:src|href)=/i);
});

test('export removes free text and source IDs and retains the synthetic flag', () => {
  const input = experiment();
  input.turns[0].id = 'private_id';
  input.turns[0].prompt = 'private_text';
  const exported = exportTrace(parse(JSON.stringify(input)));
  assert.doesNotMatch(exported, /private|Synthetic-A|Synthetic-B/);
  const result = parse(exported);
  assert.equal(result.synthetic, true);
  assert.deepEqual(result.turns[0], { id: '1', events: input.turns[0].events });
  assert.throws(() => parse(JSON.stringify({ ...input, synthetic: 'no' })), /synthetic/);
});
