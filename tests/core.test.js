"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { parse, analyze, compare, exportTrace, labels, maxBytes } = require("../src/core.js");
const benchmark = require("../examples/amadeus-fish.json");

const trace = (...turns) => parse(JSON.stringify({ version: 1, turns }));
const marker = (stage, ms, id) => "INFO [LATENCY] stage=" + stage + " ms=" + ms + " id=" + id;

test("stage comparisons exclude the selected turn, unmatched boundaries and different endpoints", () => {
  const rows = parse(JSON.stringify(benchmark)).turns.map(analyze);
  const gap = rows[0].spans[1];
  rows.push(analyze({ events: { chat_send: 0, sentence_ready: 1, tts_start: 50 } }));
  rows.push(analyze({ events: { chat_send: 0, sentence_ready: 1, signal_write: 100 } }));
  const result = compare(rows, 0, gap);
  assert.equal(result.matches.length, 3);
  assert.equal(result.delta, 522.527);
  assert.equal(compare([rows[0]], 0, gap).delta, null);
  assert.equal(compare(rows.slice(0, 2), 0, gap).delta, 522.399);
});

test("the Amadeus adapter uses the chat clock and ignores unrelated or identifying data", () => {
  // The downloadable upstream file also has other clock domains and prose.
  const data = {
    tts_trials: [{ first_audio_seconds: 1.2044915 }],
    quality_checks: [{ asr_seconds: 5.6334 }],
    e2e: { ...benchmark.e2e, prompt: "secret" },
  };
  const result = parse("\uFEFF" + JSON.stringify(data));
  assert.equal(result.format, "Amadeus · Fish Audio");
  assert.deepEqual(result.turns.map(turn => analyze(turn).duration), [3697.288, 3507.505, 3742.808]);
  assert.deepEqual(trace(...result.turns).turns, result.turns);
  assert.deepEqual(parse(exportTrace(result)).turns, result.turns);
  assert.doesNotMatch(JSON.stringify(result), /secret|asr|audible|driver/);
  assert.deepEqual(analyze(result.turns[0]), {
    start: "chat_send",
    end: "signal_write_call",
    duration: 3697.288,
    spans: [
      { from: "chat_send", to: "sentence_ready", ms: 1910.055 },
      { from: "sentence_ready", to: "tts_start", ms: 526.681 },
      { from: "tts_start", to: "audio_ready", ms: 1089.643 },
      { from: "audio_ready", to: "device_write_call", ms: 53.122 },
      { from: "device_write_call", to: "signal_write_call", ms: 117.787 },
    ],
  });
});

test("a first non-silent call can precede device return, follow silence, or fail", () => {
  const base = { audio_ready: 0, playback_marker: 1, device_write_call: 2 };
  for (const at of [2, 8]) {
    const events = { ...base, device_write: 5, signal_write_call: at, signal_write: 10 };
    const [turn] = trace({ events }).turns;
    assert.deepEqual(Object.values(turn.events), [0, 1, 2, Math.min(5, at), Math.max(5, at), 10]);
    assert.equal(analyze(turn).end, "signal_write");
  }
  const failed = trace({ events: { ...base, signal_write_call: 2, write_failed: 3 } });
  assert.equal(analyze(failed.turns[0]).end, "write_failed");
  assert.throws(() => trace({ events: { ...base, signal_write_call: 1 } }), /before/);
  assert.throws(() => trace({ events: { ...base, signal_write_call: 7, signal_write: 6 } }), /before/);
});

test("missing points remain unknown and adjacent observations still bound the gap", () => {
  const trial = { first_local_sentence_seconds: 0.9, fish_start_seconds: null, fish_first_audio_seconds: 1.2 };
  const result = parse(JSON.stringify({ e2e: { trials: [trial] } }));
  assert.match(result.warnings[0], /clock/);
  const turn = result.turns[0];
  assert.deepEqual(turn.events, { chat_send: 0, sentence_ready: 900, audio_ready: 1200 });
  assert.deepEqual(analyze(turn).spans.at(-1), { from: "sentence_ready", to: "audio_ready", ms: 300 });
});

test("standalone trials and incompatible clocks cannot be silently treated as chat turns", () => {
  assert.throws(() => parse('{"tts_trials":[{"first_audio_seconds":1.3}]}'), /different clock/);
  assert.throws(() => parse('{"e2e":{"clock":"Other","trials":[{}]}}'), /chat.send/);
  assert.throws(() => parse('{"e2e":{"trials":[{"fish_start_seconds":"0.1"}]}}'), /numbers/);
  assert.throws(() => parse('{"e2e":{"trials":[{}]}}'), /two/);
});

test("interleaved Amadeus markers are grouped by sentence, never exposing raw identifiers", () => {
  const a = "sentence_1_secretA";
  const b = "sentence_1_secretB";
  const result = parse([
    "unrelated message",
    marker("first_sentence_enqueued", 110.8, a) + " turn_id=secretC",
    marker("first_sentence_enqueued", 234, b) + " turn_id=secretD",
    marker("first_sentence_dequeued", 120, a),
    marker("first_tts_enter", 130, a) + " stream=1",
    marker("first_chunk_generated", 150, a) + " samples=444 cache=1",
    marker("first_play", 258.1, b) + " lead_ms=10",
    marker("first_play", 205, a) + " mode=s1_stream",
    marker("first_play", 350, "sentence_2_secretE") + " mode=s2_stream",
    "[LATENCY] stage=first_chunk_generated ms=100.0 turn_id=secret",
    "[LATENCY] stage=first_sentence_early_cut ms=10.0",
  ].join("\r\n"));
  assert.equal(result.format, "Amadeus · LATENCY");
  assert.deepEqual(result.turns, [
    { id: "1", events: { llm_request: 0, enqueued: 110.8, tts_dispatch: 120, tts_start: 130, audio_ready: 150, playback_marker: 205 } },
    { id: "2", events: { llm_request: 0, enqueued: 234, playback_marker: 258.1 } },
  ]);
  assert.doesNotMatch(JSON.stringify(result), /secret/);
  assert.match(result.warnings.join(" "), /cache/);
  assert.match(result.warnings.join(" "), /Skipped 2/);
});

test("an Amadeus dispatch marker alone cannot isolate queue wait", () => {
  const log = parse([
    marker("first_sentence_enqueued", 10, "sentence_1_a"),
    marker("first_sentence_dequeued", 75, "sentence_1_a"),
  ].join("\n"));
  const row = analyze(log.turns[0]);
  assert.deepEqual(row.spans.at(-1), { from: "enqueued", to: "tts_dispatch", ms: 65 });
  assert.equal(log.turns[0].events.dequeued, undefined);
});

test("synthetic log fixtures stay labeled through export", () => {
  const text = require("node:fs").readFileSync(require.resolve("../examples/amadeus-markers.txt"), "utf8");
  assert.equal(parse(exportTrace(parse(text))).synthetic, true);
  assert.equal(parse(text.slice(text.indexOf("[LATENCY]"))).synthetic, false);
});

test("a zero write gap can contain quiet samples, kept separate from elapsed time", () => {
  const events = { last_active_read: 0, virtual_write: 70, virtual_signal: 70 };
  const virtual_audio = { output_hz: 16000, silent_frames: 0, offset_in_signal_block: 4000, text: "private" };
  const result = trace({ events, virtual_audio });
  assert.deepEqual(result.turns[0].quietAudio, { totalMs: 250, inBlockMs: 250 });
  assert.equal(analyze(result.turns[0]).spans[1].ms, 0);
  assert.doesNotMatch(JSON.stringify(result), /private/);
  assert.deepEqual(parse(exportTrace(result)).turns, [{ id: "1", events }]);
  const other = trace({ events: { ...events, virtual_signal: 600 },
    virtual_audio: { output_hz: 44100, silent_frames: 22528, offset_in_signal_block: 70 } });
  assert.deepEqual(other.turns[0].quietAudio, { totalMs: 512.426, inBlockMs: 1.587 });
  for (const bad of [{ output_hz: 0 }, { silent_frames: -1 }, { offset_in_signal_block: "secret" },
                     { silent_frames: 1e12 }, { output_hz: 48000.5 }, { offset_in_signal_block: null }]) {
    const [row] = trace({ events, virtual_audio: { ...virtual_audio, ...bad } }).turns;
    assert.equal(row.quietAudio, undefined);
  }
  assert.equal(trace({ events: { tts_start: 0, audio_ready: 1 }, virtual_audio }).turns[0].quietAudio, undefined);
});

test("virtual audio stays separate from speech, physical delivery and acoustic onset", () => {
  const events = { last_active_read: 0, virtual_write: 260.001, virtual_signal: 300.004 };
  const data = parse(JSON.stringify({ version: 1, synthetic: true, turns: [{ id: "control-1", events }] }));
  assert.equal(data.turns[0].id, "control-1");
  for (const key of Object.keys(events)) assert.match(labels[key], /virtual/i);
  const exported = parse(exportTrace(data));
  assert.equal(exported.synthetic, true);
  assert.deepEqual(exported.turns, [{ id: "1", events }]);
  const row = analyze(exported.turns[0]);
  assert.deepEqual(row, {
    start: "last_active_read", end: "virtual_signal", duration: 300.004,
    spans: [
      { from: "last_active_read", to: "virtual_write", ms: 260.001 },
      { from: "virtual_write", to: "virtual_signal", ms: 40.003 },
    ],
  });
  const physical = analyze({ events: { speech_end: 0, device_write: 260.001, signal_write: 300.004 } });
  assert.equal(compare([row, physical], 0, row.spans[0]).delta, null);
});

test("the virtual sink can receive a signal on its first write or after silence", () => {
  for (const events of [
    { last_active_read: 0, playback_marker: 95, virtual_write: 100, virtual_signal: 100 },
    { last_active_read: 0, virtual_write: 95, playback_marker: 99, virtual_signal: 100 },
    { last_active_read: 0, virtual_signal: 100 },
  ]) {
    const row = analyze(trace({ events }).turns[0]);
    assert.deepEqual(row.spans.map(s => s.to), Object.keys(events).slice(1));
    assert.equal(row.duration, 100);
  }
});

test("a full provider trace preserves tiny intervals and separates all measured boundaries", () => {
  const events = {
    llm_request: 0, first_text: 10.073, sentence_ready: 12.005,
    enqueued: 12.007, dequeued: 12.033, tts_dispatch: 15.05, tts_start: 15.061,
    provider_start: 16, connect_start: 16.003, connect_open: 33.334,
    text_sent: 33.344, audio_ready: 40, device_write: 40.039,
    playback_marker: 51.001, signal_write: 51.008,
  };
  const observed = parse(exportTrace(trace({ events }))).turns[0];
  assert.deepEqual(observed.events, events);
  assert.equal(observed.events.first_token, undefined);
  const row = analyze(observed);
  assert.equal(row.spans.length, Object.keys(events).length - 1);
  assert.deepEqual(row.spans.slice(2, 5), [
    { from: "sentence_ready", to: "enqueued", ms: 0.002 },
    { from: "enqueued", to: "dequeued", ms: 0.026 },
    { from: "dequeued", to: "tts_dispatch", ms: 3.017 },
  ]);
  assert.equal(row.spans.at(-1).ms, 0.007);
  assert.equal(row.duration, 51.008);
});

test("failure after submitted silence is distinct from a successful signal write", () => {
  const base = { llm_request: 0, audio_ready: 80, device_write: 90, playback_marker: 130 };
  const data = trace(
    { events: { ...base, write_failed: 130.035 } },
    { events: { ...base, signal_write: 130.035 } }
  );
  const rows = parse(exportTrace(data)).turns.map(analyze);
  assert.equal(rows[0].end, "write_failed");
  assert.equal(rows[1].end, "signal_write");
  assert.equal(compare(rows, 0, rows[0].spans[0]).delta, null);
  assert.deepEqual(rows[0].spans.at(-1), { from: "playback_marker", to: "write_failed", ms: 0.035 });
  assert.throws(() => trace({ events: { ...base, write_failed: 135, signal_write: 135 } }), /failed/);
  assert.throws(() => trace({ events: { ...base, write_failed: 135, audible: 140 } }), /failed/);
});

test("ambiguous or malformed log groups are skipped, never spliced into valid turns", () => {
  const bad = [
    marker("first_tts_enter", 10, "dup"),
    marker("first_tts_enter", 10, "dup"),
    marker("first_play", 100, "orphan"),
    marker("first_tts_enter", "120ms", "malformed"),
    marker("first_tts_enter", 40, "reverse"),
    marker("first_chunk_generated", 30, "reverse"),
  ].join("\n");
  assert.throws(() => parse(bad), /No valid/);
  const result = parse(bad + "\n" + marker("first_play", 105, "sentence_1_valid"));
  assert.deepEqual(result.turns, [{ id: "1", events: { llm_request: 0, playback_marker: 105 } }]);
  assert.match(result.warnings.join(" "), /Skipped 4/);
});

test("event order comes from the clock path, including ties and explicitly measured onset", () => {
  const { turns } = trace({ id: "Turn-1", events: {
    audible: 789.001, playback_marker: 620, signal_write: 620,
    asr_final: 150, chat_send: 150, speech_end: 0, audio_ready: null,
  } });
  const out = analyze(turns[0]);
  assert.equal(out.start, "speech_end");
  assert.equal(out.end, "audible");
  assert.deepEqual(out.spans.map(span => span.ms), [150, 0, 470, 0, 169.001]);
});

test("first voiced marker can precede a device write or follow submitted silence", () => {
  for (const markerTime of [190, 210]) {
    const events = { tts_start: 0, playback_marker: markerTime, device_write: 200 };
    const out = analyze(trace({ events }).turns[0]);
    assert.equal(out.spans[1].ms, 10);
    assert.equal(out.end, markerTime > 200 ? "playback_marker" : "device_write");
  }
});

test("invalid or incomplete clocks are rejected", () => {
  for (const events of [
    {}, { speech_end: 0 }, { tts_start: 10, audio_ready: 20 },
    { chat_send: 0, tts_start: 10, audio_ready: 5 },
    { last_active_read: 0, virtual_write: 80, virtual_signal: 75 },
    { last_active_read: 0, playback_marker: 90, virtual_signal: 80 },
    { llm_request: 0, first_token: 2, first_text: 1 },
    { enqueued: 0, dequeued: 20, tts_dispatch: 10 },
    { tts_start: 0, provider_start: 10, connect_start: 5 },
    { audio_ready: 0, playback_marker: 10, write_failed: 5 },
    { chat_send: 0, asr_final: 3 }, { audio_ready: 0, device_write: -1 },
    { chat_send: 0, audio_ready: "10" }, { chat_send: 0, first_token: 86400001 },
    { chat_send: 0, first_token: true }, { chat_send: 0, first_tokn: 123 },
  ]) assert.throws(() => trace({ events }));
  assert.throws(() => analyze({ events: { speech_end: 0, asr_final: Infinity } }));
  assert.throws(() => parse('{"version":1,"turns":[{"events":{"chat_send":0,"audio_ready":1e400}}]}'));
});

test("bad or oversized input produces safe errors without trace excerpts", () => {
  const events = { llm_request: 0, first_token: 22 };
  assert.throws(() => parse(""), /non-empty/);
  assert.throws(() => parse('{"secret":'), error => !error.message.includes("secret"));
  assert.throws(() => parse('{"version":2,"turns":[]}'), /version/);
  assert.throws(() => trace({ id: "<secret>", events }), error => !error.message.includes("secret"));
  assert.throws(() => trace({ id: "1", events }, { id: "1", events }), /repeats/);
  assert.throws(() => trace(...Array(1001).fill({ events })), /batches/);
  assert.throws(() => parse("é".repeat(maxBytes / 2 + 1)), /4 MiB/);
});
