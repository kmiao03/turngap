'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const { experiment } = require('../tools/experiment.js');
const { parse, analyze } = require('../src/core.js');

test('the CLI produces two equally long turns with distinct delayed spans', () => {
  const output = execFileSync(process.execPath, [require.resolve('../tools/experiment.js')], {
    encoding: 'utf8'
  });
  const [a, b] = parse(output).turns.map(analyze);
  assert.equal(a.duration, 360);
  assert.equal(b.duration, 360);
  assert.deepEqual(a.spans.map(span => span.ms), [10, 240, 10, 100]);
  assert.deepEqual(b.spans.map(span => span.ms), [10, 40, 10, 300]);
});

test('removing the intermediate events hides where the delay occurred', () => {
  for (const delay of [0, 5, 200, 1500]) {
    const trace = experiment({ delay, coarse: true });
    const [a, b] = parse(JSON.stringify(trace)).turns;
    assert.deepEqual(a.events, b.events);
    const result = analyze(a);
    assert.equal(result.duration, 160 + delay);
    assert.equal(result.spans.length, 1);
    assert.equal(result.start, 'tts_start');
    assert.equal(result.end, 'audio_ready');
  }
});

test('zero injection produces identical traces and invalid delays are rejected', () => {
  const [a, b] = experiment({ delay: 0 }).turns;
  assert.deepEqual(a.events, b.events);
  for (const delay of [-1, 0.5, Infinity, NaN, Number.MAX_SAFE_INTEGER, 86399841]) {
    assert.throws(() => experiment({ delay }), /delay/);
  }
});
