'use strict';

// Synthetic peer on a virtual monotonic clock. Shared by the CLI and viewer.
function measure(id, connectLag, responseLag, coarse) {
  let now = 0;
  const peer = {
    connect() { now += 40 + connectLag; },
    sendText() { now += 10; },
    readFirstAudio() { now += 100 + responseLag; }
  };

  // Keep observation separate from the injected fault. The tracer can only
  // report what was visible at the selected call boundaries.
  const events = { tts_start: now };
  now += 10; // Local request preparation.
  if (!coarse) events.connect_start = now;
  peer.connect();
  if (!coarse) events.connect_open = now;
  peer.sendText();
  if (!coarse) events.text_sent = now;
  peer.readFirstAudio();
  events.audio_ready = now;
  return { id, events };
}

function experiment({ delay = 200, coarse = false } = {}) {
  if (delay < 0 || !Number.isSafeInteger(delay) || delay > 86400000 - 160) {
    throw new Error('Expected an integer delay from 0 to 86399840 milliseconds.');
  }
  return {
    version: 1,
    synthetic: true,
    turns: [
      measure('Synthetic-A', delay, 0, coarse),
      measure('Synthetic-B', 0, delay, coarse)
    ]
  };
}

if (typeof module === 'object') module.exports = { experiment };
