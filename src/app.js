// The viewer receives only normalized timings. Never render source lines or imported markup.
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const node = (tag, cls, value) => {
    const element = document.createElement(tag);
    if (cls) element.className = cls;
    if (value != null) element.textContent = value;
    return element;
  };
  const fmt = new Intl.NumberFormat('en-US', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const fine = new Intl.NumberFormat('en-US', { minimumFractionDigits: 1, maximumFractionDigits: 3 });
  const ms = x => (x < 1 ? fine : fmt).format(x);
  const label = { ...Turngap.labels, chat_send: 'chat.send' };
  const colors = [
    '#87a9ff', '#ffc477', '#54d9bc', '#ba9afe', '#ff99ab', '#82dcff', '#dbdf8c', '#bacce8',
    '#efb3fa', '#a4d6a7', '#ffad86', '#7ec8dc', '#f6e188', '#fa8595', '#adb8ff', '#b2e3d8'
  ];
  // Labels describe the measured interval, never infer unseen sub-stages.
  const known = {
    'last_active_read:virtual_write': ['Time to first write', 0, 'From the last active input block to the first block accepted by the virtual output. The first block can contain silence. Intermediate work is unmeasured.'],
    'last_active_read:virtual_signal': ['Virtual response', 2, 'Time between the last active virtual read and the first accepted virtual output above 1% of full scale. This measures activity at the software boundary only.'],
    'last_active_read:llm_request': ['Input to model', 15, 'Time from the last active virtual read until the model request. This interval cannot isolate endpoint detection or recognition.'],
    'audio_ready:virtual_write': ['Virtual output', 15, 'The virtual output accepted its first block after audio became available. The block can contain silence.'],
    'virtual_write:virtual_signal': ['Wait for signal', 4, 'Time from the first virtual write to the first block with a sample above 1% of full scale. This measures when the app submitted those blocks. Speaker output remains unknown.'],
    'virtual_write:playback_marker': ['Playback marker', 11, 'The software marker followed an accepted virtual write, which may have contained silence.'],
    'playback_marker:virtual_write': ['Virtual output', 15, 'The software marker preceded acceptance of the first block by the virtual output.'],
    'playback_marker:virtual_signal': ['Virtual signal', 12, 'Time from the software marker until the virtual output accepted a block exceeding 1% of full scale. Physical playback remains unmeasured.'],
    'speech_end:asr_final': ['Transcript wait', 5, 'Includes any endpoint detection and recognition work after the recorded end of speech.'],
    'llm_request:first_token': ['First token', 0, 'Time until the first observed token. Sentence completion can take longer.'],
    'llm_request:first_text': ['First text', 0, 'Time to the first nonempty model text delta. One delta can contain multiple tokens.'],
    'first_token:first_text': ['Text arrival', 7, 'Time between observing the first token and receiving nonempty model text.'],
    'first_text:sentence_ready': ['Sentence completion', 5, 'The application received some text and then identified the first speakable sentence.'],
    'first_token:tts_start': ['Text to TTS', 1, 'Includes any remaining text generation, queueing and scheduling before TTS.'],
    'chat_send:sentence_ready': ['Sentence preparation', 0, 'Includes everything from sending the chat request to the first local sentence. Token generation is not timed separately.'],
    'sentence_ready:tts_start': ['Wait for TTS', 1, 'Time from sentence readiness to the start of local synthesis work. Queue and translation timings are missing.'],
    'sentence_ready:enqueued': ['Queue submission', 6, 'Time from the first speakable sentence until it entered the TTS queue.'],
    'enqueued:dequeued': ['Queue wait', 10, 'Time from queue entry until the scheduler took the sentence.'],
    'enqueued:tts_dispatch': ['Wait to dispatch', 1, 'The Amadeus dispatch marker follows scheduler checks and grouping. Without a queue take timestamp, this interval cannot isolate queue wait.'],
    'dequeued:tts_dispatch': ['Scheduling', 8, 'Time after the scheduler took the sentence and before dispatch. This can include waiting for a gate or grouping sentences.'],
    'tts_dispatch:tts_start': ['Dispatch to TTS', 7, 'Time from dispatch until the local TTS worker entered synthesis.'],
    'dequeued:tts_start': ['TTS preparation', 3, 'Time between leaving the queue and entering synthesis.'],
    'tts_start:provider_start': ['Local TTS setup', 9, 'Time from local synthesis entry until the application invoked the provider stream.'],
    'provider_start:connect_start': ['Stream setup', 14, 'Time from invoking the provider stream until the client began opening a connection.'],
    'provider_start:audio_ready': ['Provider stream', 2, 'Time from invoking the stream until the first decoded chunk returned. This can include client work and transport.'],
    'tts_start:audio_ready': ['Time to first audio', 2, 'Time from local TTS start to the first audio chunk. More timestamps are needed to separate setup from provider work.'],
    'audio_ready:device_write_call': ['First write call', 3, 'Time from the first audio chunk until the app called the device with its first block. That block can contain silence.'],
    'device_write_call:signal_write_call': ['Signal gap', 4, 'Time between the first write call and the first call with signal. Neither timestamp confirms a successful write or audible playback.'],
    'audio_ready:device_write': ['First write', 3, 'Time from the first audio chunk to the first device write. That write can contain silence.'],
    'device_write:signal_write': ['Signal gap', 4, 'Time between the first write and the first write containing signal. This measures write timing, not a waveform offset.'],
    'device_write:playback_marker': ['Playback marker', 11, 'The software marker followed a device write. A successful first write may contain silence.'],
    'playback_marker:device_write': ['First write return', 3, 'The application marked playback before the first write returned. The marker alone cannot establish write success.'],
    'playback_marker:signal_write': ['Signal write', 12, 'Time from the software marker until the first successful non-silent write. Acoustic onset requires a separate measurement.'],
    'playback_marker:write_failed': ['Signal write failed', 13, 'The write of the first voiced window raised an exception after the playback marker. The marker did not establish write success.'],
    'tts_start:connect_start': ['Request setup', 0, 'Time before starting the connection.'],
    'connect_start:connect_open': ['Connection', 1, 'Time spent opening the connection. The trace does not split transport and authentication.'],
    'connect_open:text_sent': ['Text submission', 3, 'Time between the connection opening and the client sending text.'],
    'text_sent:audio_ready': ['Response wait', 2, 'Elapsed time from text submission to first audio, including any transport delay.'],
    'audio_ready:playback_marker': ['Playback marker', 4, 'The application signaled playback. A write can still fail afterward.'],
    'signal_write:audible': ['Acoustic delay', 5, 'The trace supplies an explicit acoustic onset. Both events must share the same time origin.']
  };
  const key = s => s.from + ':' + s.to;
  const path = s => label[s.from] + ' → ' + label[s.to];
  const color = s => colors[known[key(s)]?.[1] ?? (Object.keys(label).indexOf(s.to) % colors.length)];
  const title = s => known[key(s)]?.[0] ?? path(s);
  function dot(span) {
    const d = node('span', 'dot');
    d.style.setProperty('--color', color(span));
    return d;
  }
  const radio = (button, selected) => button.setAttribute('aria-pressed', String(selected));

  const benchmark = Turngap.parse(JSON.stringify(BENCHMARK));
  const demo = Turngap.parse(JSON.stringify(DEMO));
  const tabs = ['demo', 'benchmark', 'lab', 'custom'];
  let source = 'demo';
  let custom;
  let trace;
  let rows;
  let index = 0;
  let focusKey;
  let scale;
  let frame;
  let timer;
  const name = i => source === 'lab' ? 'Turn ' + (i ? 'B' : 'A') : 'Turn ' + String(i + 1).padStart(2, '0');
  const active = () => rows[index];
  const isFish = () => trace.format === 'Amadeus · Fish Audio';
  const spanByKey = row => row.spans.find(s => key(s) === focusKey);
  const largest = row => row.spans.reduce((best, s) => s.ms > best.ms ? s : best);
  function labTrace() {
    const delay = Number($('delay').value);
    $('amount').value = delay + ' ms';
    return Turngap.parse(JSON.stringify(experiment({ delay, coarse: !$('boundaries').checked })));
  }

  function load(which, keepSelection = false) {
    stop();
    source = which;
    trace = which === 'demo' ? demo : which === 'benchmark' ? benchmark : which === 'lab' ? labTrace() : custom;
    rows = trace.turns.map(Turngap.analyze);
    if (!keepSelection) index = 0;
    for (const id of tabs) radio($(id), id === source);
    $('demo-tip').hidden = source !== 'demo';
    $('controls').hidden = source !== 'lab';
    $('custom').hidden = !custom;
    $('title').textContent = source === 'demo' ? 'The first audio block can be silent'
      : source === 'lab' ? 'Same total, different delays' : trace.format;
    if (source === 'lab') {
      const control = Number($('delay').value) === 0;
      if (control) $('title').textContent = 'Control run, identical timings';
      $('controls').querySelector('p').textContent = control
        ? 'No added delay. Move the slider to inject a wait at different stages.'
        : 'Turn A waits while connecting. Turn B waits after sending text.';
    }
    const suffix = source === 'demo' ? 'Virtual PyAudio  ·  Synthetic speech' : trace.synthetic ? 'Synthetic data' : source === 'benchmark'
      ? 'Public benchmark  ·  17 Sep 2026' : 'Local import';
    $('meta').textContent = rows.length + (rows.length === 1 ? ' turn' : ' turns') + '  ·  ' + suffix + '  ·  Timing only';
    const warnings = [...trace.warnings];
    if (rows.some(r => r.start !== rows[0].start || r.end !== rows[0].end)) {
      warnings.push('These turns have different endpoints. Compare only matching intervals.');
    }
    $('warning').hidden = !warnings.length;
    $('warning').textContent = warnings.join(' ');
    $('footnote').textContent = source === 'demo'
      ? 'Recorded with python turngap.pyz --demo. Replay shows timing only. No sound will play.'
      : source === 'benchmark'
      ? 'Amadeus public timings from chat.send to a PortAudio write call. Write completion and audible playback are unknown.'
      : source === 'lab' ? 'Synthetic delays on a virtual clock. No network or audio device involved.'
      : 'Local trace. Export includes only numbered turns and their event times.';
    $('turn').replaceChildren(...trace.turns.map((turn, i) => {
      const option = node('option', '', name(i) + (source === 'custom' && turn.id !== String(i + 1) ? ' · ' + turn.id : ''));
      option.value = i;
      return option;
    }));
    focusKey = isFish() ? 'sentence_ready:tts_start'
      : source === 'lab' ? (index ? 'text_sent:audio_ready' : 'connect_start:connect_open') : '';
    if (!keepSelection) $('tracks').scrollTop = 0;
    plot();
    select(index, focusKey);
  }

  function plot() {
    const longest = Math.max(1, ...rows.map(row => row.duration));
    const power = 10 ** Math.floor(Math.log10(longest / 4));
    const step = [1, 1.25, 1.5, 2, 2.5, 3, 4, 5, 6, 7.5, 8, 10].find(n => n * power * 4 >= longest) * power;
    scale = step * 4;
    $('axis').replaceChildren();
    for (let i = 0; i <= 4; i++) {
      const tick = node('span', 'tick', Number((step * i / (scale >= 2000 ? 1000 : 1)).toFixed(4)) + (scale >= 2000 ? ' s' : ' ms'));
      tick.style.left = i * 25 + '%';
      $('axis').append(tick);
    }
    const tracks = document.createDocumentFragment();
    rows.forEach((row, i) => {
      const track = node('div', 'plot-row');
      const choose = node('button', 'row-label');
      choose.title = name(i) + ' · ' + label[row.start] + ' → ' + label[row.end];
      choose.append(node('span', '', name(i)));
      choose.onclick = () => select(i, focusKey);
      const lane = node('div', 'lane');
      for (let j = 0; j <= 4; j++) {
        const grid = node('div', 'grid');
        grid.style.left = j * 25 + '%';
        lane.append(grid);
      }
      const bands = node('div', 'bands');
      for (const s of row.spans) {
        const share = 100 * s.ms / scale;
        const band = node('span', 'band', share >= 12 ? ms(s.ms) : '');
        band.title = name(i) + ' · ' + path(s) + ' · ' + s.ms + ' ms';
        band.style.setProperty('--color', color(s));
        band.style.width = share + '%';
        if (share < 0.4) band.style.border = 'none';
        band.dataset.span = key(s);
        band.onclick = () => select(i, key(s));
        bands.append(band);
      }
      lane.append(bands);
      const time = node('button', 'duration', ms(row.duration) + ' ms');
      time.title = choose.title;
      time.onclick = choose.onclick;
      time.tabIndex = -1;
      track.append(choose, lane, time);
      tracks.append(track);
    });
    $('tracks').replaceChildren(tracks);
  }

  function select(i, requested) {
    index = i;
    const row = active();
    focusKey = requested;
    const target = spanByKey(row) ?? (row.end === 'write_failed' ? row.spans.at(-1) : largest(row));
    focusKey = key(target);
    if (source === 'demo') {
      const signal = target.to === 'virtual_signal';
      const tip = $('demo-tip');
      tip.style.setProperty('--color', color(target));
      if (signal) {
        const first = ms(trace.turns[i].events.virtual_write);
        tip.replaceChildren(name(i) + ' wrote silence at ' + first + ' ms. The first signal came ',
          node('b', '', ms(target.ms) + ' ms later.'));
      } else {
        tip.replaceChildren(name(i) + ' waited ', node('b', '', ms(target.ms) + ' ms'),
          ' before its first write. Select the pink bar in Turn 02 to compare.');
      }
    }
    $('turn').value = i;
    $('route').textContent = name(i) + '   ·   ' + label[row.start] + ' → ' + label[row.end];
    $('total').textContent = ms(row.duration);
    const audio = trace.turns[i].quietAudio;
    const note = $('quiet-audio');
    note.hidden = !audio;
    if (audio) {
      const detail = audio.inBlockMs
        ? ms(audio.inBlockMs) + ' ms of that audio is inside the first block with signal.'
        : 'The first block with signal starts above the activity threshold.';
      note.replaceChildren(node('strong', '', 'Leading quiet audio · ' + ms(audio.totalMs) + ' ms'),
        node('p', '', detail + ' Sample duration is separate from elapsed time.'));
    }
    for (const [j, track] of Array.from($('tracks').children).entries()) {
      track.classList.toggle('active', i === j);
      radio(track.firstElementChild, i === j);
      track.querySelector('.band.active')?.classList.remove('active');
      if (i === j) track.querySelector('[data-span="' + focusKey + '"]')?.classList.add('active');
    }
    const keep = document.activeElement;
    $('legend').replaceChildren();
    $('breakdown').replaceChildren();
    for (const s of row.spans) {
      const legend = node('button');
      legend.append(dot(s), title(s));
      legend.title = path(s);
      const line = node('button', 'table-row');
      const interval = node('span', 'interval');
      interval.append(dot(s), path(s));
      line.append(interval, node('span', 'time', ms(trace.turns[i].events[s.to]) + ' ms'), node('b', '', ms(s.ms) + ' ms'));
      line.title = s.ms + ' ms · End time ' + trace.turns[i].events[s.to] + ' ms';
      for (const button of [legend, line]) {
        radio(button, key(s) === focusKey);
        button.onclick = () => select(i, key(s));
        button.dataset.span = key(s);
      }
      $('legend').append(legend);
      $('breakdown').append(line);
    }
    if (keep?.dataset.span && keep.tagName === 'BUTTON' && !keep.isConnected) {
      const container = keep.classList.contains('table-row') ? 'breakdown' : 'legend';
      $(container).querySelector('[aria-pressed=true]')?.focus({ preventScroll: true });
    }
    focusPanel(target);
  }

  function explain(s) {
    if (source === 'lab') {
      if (Number($('delay').value) === 0) return 'No delay was added. The two turns share the same 160 ms baseline.';
      if (!$('boundaries').checked) return 'Both totals match. With just these two timestamps, you cannot tell where the delay occurred. Turn on network events to see the difference.';
      if (key(s) === 'connect_start:connect_open') return 'Turn A adds ' + $('delay').value + ' ms to a 40 ms connection. Turn B adds the same delay after sending text. Both totals stay equal.';
      if (key(s) === 'text_sent:audio_ready') return 'Turn B waits an extra ' + $('delay').value + ' ms for audio after sending text. Turn A spends that time opening the connection.';
    }
    if (isFish() && key(s) === 'sentence_ready:tts_start') {
      return 'The first sentence was ready. Check queue and translation timestamps to explain the wait before Fish started. The trace does not time text submission.';
    }
    if (key(s) === 'tts_start:audio_ready' && isFish()) {
      return 'Fish returned the first audio chunk after ' + ms(s.ms) + ' ms. The trace cannot separate connection setup, transport and synthesis.';
    }
    if (s.to === 'playback_marker' && !known[key(s)]) {
      return 'A software marker was recorded. This alone cannot confirm a successful write or sound reaching the listener.';
    }
    if (s.to === 'write_failed' && !known[key(s)]) {
      return 'The write of the first voiced window raised an exception. Earlier successful writes can contain silence. Acoustic onset remains unknown.';
    }
    if (key(s) === 'tts_start:audio_ready' && trace.format.includes('LATENCY')) {
      return 'This gap starts at local TTS entry. The first chunk can come from a cache, so this does not isolate provider latency.';
    }
    return known[key(s)]?.[2] ?? 'These timestamps bound the interval. Without intermediate observations, Turngap cannot attribute it to an individual component.';
  }

  function focusPanel(s) {
    const panel = $('focus');
    const heading = node('h3');
    heading.append(dot(s), title(s));
    panel.replaceChildren(heading);
    const { matches: comparisons, delta } = Turngap.compare(rows, index, s);
    const maximum = Math.max(0.001, ...comparisons.map(c => c.value));
    const subset = comparisons.length <= 4 ? comparisons
      : [comparisons.find(c => c.i === index), ...comparisons.filter(c => c.i !== index).sort((a,b) => b.value - a.value).slice(0, 2)];
    const info = node('p');
    if (delta !== null && source !== 'lab') {
      const reference = comparisons.length === 2 ? 'the other turn' : 'the median of ' + (comparisons.length - 1) + ' other matching turns';
      const change = delta === 0 ? 'Same duration as ' : ms(Math.abs(delta)) + ' ms ' + (delta > 0 ? 'longer' : 'shorter') + ' than ';
      info.append(node('strong', '', change + reference + '. '));
    }
    info.append(explain(s));
    panel.append(info);
    for (const { i, value } of subset) {
      const entry = node('div', 'comparison' + (index === i ? ' active' : ''));
      const bar = node('div');
      const fill = node('i');
      fill.style.setProperty('--color', color(s));
      fill.style.width = value / maximum * 100 + '%';
      bar.append(fill);
      entry.append(node('span', '', name(i)), bar, node('strong', '', ms(value) + ' ms'));
      panel.append(entry);
    }
    if (comparisons.length > 4) panel.append(node('p', '', 'Selected turn and two longest other matches out of ' + comparisons.length + '.'));
    const events = trace.turns[index].events;
    const unknown = [];
    if (events.asr_final == null || events.speech_end == null) unknown.push('Input ASR');
    if (events.tts_start == null || events.audio_ready == null) unknown.push('TTS wait');
    if (events.signal_write == null && events.write_failed == null) {
      const virtual = events.virtual_write != null || events.virtual_signal != null;
      unknown.push(events.signal_write_call != null ? 'Write completion' : virtual ? 'Device signal write' : 'Signal write');
    }
    if (events.audible == null) unknown.push('Audible onset');
    $('unknown').hidden = !unknown.length;
    $('unknown').replaceChildren(node('b', '', 'Unknown'), node('span', '', unknown.join('  ·  ')));
  }

  function stop() {
    cancelAnimationFrame(frame);
    frame = null;
    $('plot').classList.remove('playing');
    $('plot').style.removeProperty('--progress');
    $('replay').firstElementChild.firstElementChild.setAttribute('href', '#i-play');
    $('replay').lastChild.textContent = 'Replay';
    $('replay').setAttribute('aria-label', 'Replay timings');
  }
  function replay() {
    if (frame != null) return stop();
    $('plot').classList.add('playing');
    $('replay').firstElementChild.firstElementChild.setAttribute('href', '#i-stop');
    $('replay').lastChild.textContent = 'Stop';
    $('replay').setAttribute('aria-label', 'Stop replay');
    let last = performance.now();
    let elapsed = 0;
    const end = Math.max(...rows.map(row => row.duration));
    function advance(now) {
      elapsed += Math.max(0, now - last) * Number($('speed').value);
      if (elapsed >= end) return stop();
      $('plot').style.setProperty('--progress', 100 * elapsed / scale + '%');
      last = now;
      frame = requestAnimationFrame(advance);
    }
    advance(last);
  }

  function notify(text) {
    clearTimeout(timer);
    $('notice').textContent = text;
    timer = setTimeout(() => { $('notice').textContent = ''; }, 2700);
  }
  function report() {
    const row = active();
    return [
      'Turngap · ' + (trace.synthetic ? 'Synthetic data' : trace.format) + ' · ' + name(index),
      label[row.start] + ' → ' + label[row.end] + ' = ' + row.duration + ' ms',
      ...row.spans.map(s => path(s) + '  ' + s.ms + ' ms'),
      ...($('quiet-audio').hidden ? [] : [$('quiet-audio').innerText]),
      ...($('unknown').hidden ? [] : ['Unknown · ' + $('unknown').lastElementChild.textContent]),
      ...trace.warnings
    ].join('\n');
  }
  $('copy').onclick = async () => {
    const text = report();
    try {
      await navigator.clipboard.writeText(text);
      notify('Selected turn copied without source IDs');
    } catch {
      $('report').value = text;
      $('clipboard').showModal();
      $('report').select();
    }
  };
  $('export').onclick = () => {
    const content = Turngap.exportTrace(trace);
    const url = URL.createObjectURL(new Blob([content], { type: 'application/json' }));
    const link = node('a');
    link.href = url;
    link.download = 'turngap-' + (trace.synthetic ? 'synthetic' : source) + '.json';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
    notify('Exported numbered turns and event times');
  };

  const importer = $('importer');
  function showImport(guide = false) {
    stop();
    $('format').open = guide;
    $('error').hidden = true;
    if (!importer.open) importer.showModal();
  }
  function fail(message) {
    if (!importer.open) showImport();
    $('error').textContent = message;
    $('error').hidden = false;
    $('error').scrollIntoView({ block: 'nearest' });
  }
  function inspect(text) {
    try {
      custom = Turngap.parse(text);
    } catch (err) {
      return fail(err.message);
    }
    importer.close();
    load('custom');
  }
  async function read(file) {
    if (!file) return;
    if (file.size > Turngap.maxBytes) return fail('Choose a trace file up to 4 MiB.');
    try {
      inspect(await file.text());
    } catch {
      fail('Could not read this file as text.');
    }
  }
  $('open').onclick = () => showImport();
  $('help').onclick = () => showImport(true);
  $('choose').onclick = () => $('file').click();
  $('file').onchange = event => {
    read(event.target.files[0]);
    event.target.value = '';
  };
  $('paste').oninput = () => { $('error').hidden = true; };
  $('inspect').onclick = () => inspect($('paste').value);
  $('keys').textContent = Object.keys(label).join(', ');
  $('example').textContent = JSON.stringify({ version: 1, synthetic: true, turns: [{ events: {
    speech_end: 0, asr_final: 170, llm_request: 210, first_token: 480,
    tts_start: 755, audio_ready: 1090, playback_marker: 1140
  } }] }, null, 2);
  $('use-example').onclick = () => {
    $('paste').value = $('example').textContent;
    $('format').open = false;
    $('paste').focus();
  };
  for (const close of document.querySelectorAll('[data-close]')) close.onclick = () => close.closest('dialog').close();
  importer.onclose = () => {
    $('paste').value = '';
    $('file').value = '';
  };
  document.addEventListener('dragover', e => {
    e.preventDefault();
    if (e.dataTransfer.types.includes('Files') && !importer.open) $('drop').hidden = false;
  });
  document.addEventListener('dragleave', e => { if (!e.relatedTarget) $('drop').hidden = true; });
  document.addEventListener('drop', e => {
    e.preventDefault();
    $('drop').hidden = true;
    if (e.dataTransfer.files.length) read(e.dataTransfer.files[0]);
  });
  for (const tab of tabs) $(tab).onclick = () => {
    $('speed').value = tab === 'lab' || tab === 'demo' ? '0.25' : '1';
    load(tab);
  };
  $('delay').oninput = $('boundaries').onchange = () => load('lab', true);
  $('turn').onchange = event => {
    const i = Number(event.target.value);
    select(i, focusKey);
    const track = $('tracks').children[i];
    if (track.offsetTop < $('tracks').scrollTop || rows.length > 6) {
      $('tracks').scrollTop = (i - 2) * track.offsetHeight;
    }
  };
  $('replay').onclick = replay;
  $('speed').value = '0.25';
  load('demo');
})();
