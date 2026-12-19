// Shared by the offline viewer and Node. No filesystem, DOM or network access.
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.Turngap = api;
})(globalThis, function () {
  "use strict";

  const maxBytes = 4 * 1024 * 1024;
  const maxTurns = 1000;
  const labels = Object.freeze({
    last_active_read: "Last active virtual read",
    speech_end: "Speech ended",
    asr_final: "Final transcript",
    chat_send: "Chat sent",
    llm_request: "LLM request",
    first_token: "First token",
    first_text: "First text",
    sentence_ready: "Sentence ready",
    enqueued: "Enqueued",
    dequeued: "Dequeued",
    tts_dispatch: "TTS dispatch",
    tts_start: "TTS start",
    provider_start: "Provider start",
    connect_start: "Connection started",
    connect_open: "Connection open",
    text_sent: "Text sent",
    audio_ready: "First audio",
    virtual_write: "First virtual write",
    device_write_call: "First device write call",
    device_write: "First device write",
    playback_marker: "Playback marker",
    virtual_signal: "First virtual signal",
    signal_write_call: "First non-silent write call",
    signal_write: "First non-silent write",
    write_failed: "Signal write failed",
    audible: "Audible onset",
  });
  const order = Object.keys(labels);
  const isObject = value => value !== null && typeof value === "object" && !Array.isArray(value);
  const precision = ms => Math.round(ms * 1000) / 1000;

  // Work on one ordered path. A playback marker can fire before the first
  // write, or later if the device received silence first.
  function normalize(events, context) {
    if (!isObject(events)) throw new Error(context + " needs an events object.");
    if (Object.keys(events).some(key => !Object.hasOwn(labels, key))) {
      throw new Error(context + " contains an unknown event. Check the event names.");
    }
    const keys = order.filter(key => Object.hasOwn(events, key) && events[key] != null);
    if (keys.length < 2) throw new Error(context + " needs at least two recorded events.");
    if (keys.some(key => !Number.isFinite(events[key]) || events[key] < 0 || events[key] > 86400000)) {
      throw new Error(context + " needs numeric times from 0 to 86,400,000 ms.");
    }
    if (keys.includes("write_failed") && (keys.includes("signal_write") || keys.includes("audible"))) {
      throw new Error(context + " cannot have both a failed signal write and a successful output path.");
    }
    // If the very first buffer contains signal, both calls can precede
    // the first successful return. Keep call order and return order intact.
    if (keys.includes("signal_write_call") && keys.includes("device_write")
        && events.signal_write_call < events.device_write) {
      keys.splice(keys.indexOf("signal_write_call"), 1);
      keys.splice(keys.indexOf("device_write"), 0, "signal_write_call");
    }
    if (keys.includes("playback_marker")) {
      const before = keys.findIndex(key => ["virtual_write", "device_write_call", "device_write", "signal_write_call"].includes(key)
        && events.playback_marker < events[key]);
      if (before !== -1 && before < keys.indexOf("playback_marker")) {
        keys.splice(keys.indexOf("playback_marker"), 1);
        keys.splice(before, 0, "playback_marker");
      }
    }
    const result = {};
    let last;
    for (const key of keys) {
      const ms = events[key];
      if (!last && ms !== 0) throw new Error(context + " must start at 0 ms.");
      if (last && ms < events[last]) {
        throw new Error(context + " has " + labels[key] + " before " + labels[last] + ".");
      }
      result[key] = precision(ms);
      last = key;
    }
    return result;
  }

  function analyze(turn) {
    const events = normalize(turn?.events, "Turn");
    const keys = Object.keys(events);
    const spans = keys.slice(1).map((to, i) => {
      const from = keys[i];
      return { from, to, ms: precision(events[to] - events[from]) };
    });
    const start = keys[0];
    const end = keys[keys.length - 1];
    return { start, end, duration: events[end], spans };
  }

  // Compare the same observed interval only. Skip a turn if its outer clock
  // differs or a missing boundary would force us to split a larger interval.
  function compare(rows, index, span) {
    const current = rows[index];
    const matches = [];
    for (const [i, row] of rows.entries()) {
      if (row.start !== current.start || row.end !== current.end) continue;
      const same = row.spans.find(s => s.from === span.from && s.to === span.to);
      if (same) matches.push({ i, value: same.ms });
    }
    const peers = matches.filter(m => m.i !== index).map(m => m.value).sort((a, b) => a - b);
    const mid = Math.floor(peers.length / 2);
    const median = peers.length % 2 ? peers[mid] : (peers[mid - 1] + peers[mid]) / 2;
    return { matches, delta: peers.length ? precision(span.ms - median) : null };
  }

  function checkCount(count) {
    if (count > maxTurns) throw new Error("Split the file into batches of up to 1,000 turns.");
  }

  // Audio duration and write timestamps are different measurements. A single
  // write can hold both the entire quiet prefix and the first active sample.
  function quietAudio(info) {
    if (!isObject(info)) return;
    const { output_hz: hz, silent_frames: frames, offset_in_signal_block: offset } = info;
    if (![hz, frames, offset].every(Number.isSafeInteger) || hz < 8000 || hz > 96000
        || frames < 0 || offset < 0 || frames + offset > hz * 86400) return;
    return { totalMs: precision((frames + offset) * 1000 / hz), inBlockMs: precision(offset * 1000 / hz) };
  }

  function neutral(data) {
    if (data?.version !== 1 || !Array.isArray(data.turns) || !data.turns.length) {
      throw new Error("Expected Turngap JSON with version 1 and a non-empty turns array.");
    }
    checkCount(data.turns.length);
    const seen = new Set();
    const turns = data.turns.map((row, index) => {
      const context = "Turn " + (index + 1);
      const id = row?.id ?? String(index + 1);
      if (typeof id !== "string" || !/^[A-Za-z0-9][A-Za-z0-9_.-]{0,31}$/.test(id)) {
        throw new Error(context + " needs a short ID using letters, digits, dots, hyphens or underscores.");
      }
      if (seen.has(id)) throw new Error(context + " repeats an earlier ID.");
      seen.add(id);
      const events = normalize(row?.events, context);
      const audio = events.virtual_signal != null && events.virtual_write != null && quietAudio(row.virtual_audio);
      return audio ? { id, events, quietAudio: audio } : { id, events };
    });
    if (data.synthetic != null && typeof data.synthetic !== "boolean") {
      throw new Error("The optional synthetic flag must be true or false.");
    }
    return { format: "Turngap JSON", turns, synthetic: data.synthetic === true, warnings: [] };
  }

  // Only e2e.trials uses the chat.send origin. Standalone synthesis trials
  // use a different clock. quality_checks times ASR on the generated output.
  const fishFields = {
    first_local_sentence_seconds: "sentence_ready",
    fish_start_seconds: "tts_start",
    fish_first_audio_seconds: "audio_ready",
    first_device_write_seconds: "device_write_call",
    first_signal_write_seconds: "signal_write_call",
  };

  function fish(data) {
    if (!Array.isArray(data.e2e?.trials) || !data.e2e.trials.length) {
      throw new Error("No Amadeus e2e.trials found. Standalone TTS timings use a different clock.");
    }
    const { trials, clock } = data.e2e;
    checkCount(trials.length);
    if (clock != null && (typeof clock !== "string" || !clock.includes("chat.send"))) {
      throw new Error("Expected Amadeus trials timed from chat.send.");
    }
    const turns = trials.map((trial, i) => {
      const events = { chat_send: 0 };
      for (const [field, key] of Object.entries(fishFields)) {
        const seconds = trial?.[field];
        if (seconds == null) continue;
        if (!Number.isFinite(seconds)) throw new Error("Amadeus timings must be numbers in seconds.");
        events[key] = seconds * 1000;
      }
      return { id: String(i + 1), events: normalize(events, "Trial " + (i + 1)) };
    });
    const warnings = clock == null ? ["No clock description. Assuming the Amadeus chat.send origin."] : [];
    return { format: "Amadeus · Fish Audio", turns, warnings };
  }

  const stages = {
    first_sentence_enqueued: "enqueued",
    // Amadeus emits this after scheduler gates and grouping, later than the queue take.
    first_sentence_dequeued: "tts_dispatch",
    first_tts_enter: "tts_start",
    first_chunk_generated: "audio_ready",
    first_play: "playback_marker",
  };

  function latency(text) {
    const groups = new Map();
    let skipped = 0;
    let invalid = 0;
    let cached = false;
    for (const [line] of text.matchAll(/\[LATENCY\][^\r\n]*/g)) {
      const stage = /\sstage=(\S+)/.exec(line)?.[1];
      if (!Object.hasOwn(stages, stage)) continue;
      // turn_id is absent on later stages. Only the sentence id links them.
      const id = /\sid=(\S+)/.exec(line)?.[1];
      if (!id || id.length > 128 || /^sentence_(?!1_)\d+_/.test(id)
          || /\smode=s(?!1_)\d+_stream\b/.test(line)) {
        skipped++;
        continue;
      }
      if (!groups.has(id)) {
        checkCount(groups.size + 1);
        groups.set(id, { llm_request: 0 });
      }
      const events = groups.get(id);
      const key = stages[stage];
      // If an ID repeats a stage, do not combine two potentially unrelated turns.
      if (!events || Object.hasOwn(events, key)) {
        groups.set(id, null);
        continue;
      }
      const ms = /\sms=(\d+(?:\.\d+)?)(?=\s|$)/.exec(line)?.[1];
      events[key] = Number(ms);
      if (key === "audio_ready" && /\scache=1(?:\s|$)/.test(line)) cached = true;
    }
    const turns = [];
    for (const [id, events] of groups) {
      // A bare first_play can also refer to a later streaming sentence.
      if (!events || (Object.keys(events).length === 2 && "playback_marker" in events
          && !/^sentence_1_/.test(id))) {
        invalid++;
        continue;
      }
      try {
        turns.push({ id: String(turns.length + 1), events: normalize(events, "Log turn") });
      } catch {
        invalid++;
      }
    }
    if (!turns.length) {
      throw new Error("No valid first-sentence [LATENCY] groups. Check stage, ms and matching id fields.");
    }
    const warnings = ["Times start at the LLM request. A playback marker cannot confirm a successful write."];
    if (cached) warnings.push("A cache hit was logged. Audio readiness can include cached results.");
    if (skipped) warnings.push("Skipped " + skipped + " markers with missing IDs or later sentences.");
    if (invalid) warnings.push("Skipped " + invalid + " ambiguous, repeated or invalid groups.");
    const synthetic = text.split(/\r?\n/, 1)[0] === "# Turngap synthetic fixture";
    return { format: "Amadeus · LATENCY", turns, warnings, synthetic };
  }

  function parse(text) {
    if (typeof text !== "string" || !text.trim()) throw new Error("Choose a non-empty trace file.");
    if (text.length > maxBytes || new TextEncoder().encode(text).length > maxBytes) {
      throw new Error("Choose a trace file up to 4 MiB.");
    }
    const source = text.trim();
    if (!source.startsWith("{") && source.includes("[LATENCY]")) return latency(source);
    let data;
    try {
      data = JSON.parse(source);
    } catch {
      throw new Error("Expected valid JSON or an Amadeus [LATENCY] log.");
    }
    if (isObject(data) && ("e2e" in data || "tts_trials" in data)) return fish(data);
    return neutral(data);
  }

  function exportTrace(trace) {
    const turns = trace.turns.map((turn, i) => ({ id: String(i + 1), events: normalize(turn.events, "Turn") }));
    const data = trace.synthetic ? { version: 1, synthetic: true, turns } : { version: 1, turns };
    return JSON.stringify(data, null, 2) + "\n";
  }

  return Object.freeze({ labels, parse, analyze, compare, exportTrace, maxBytes });
});
