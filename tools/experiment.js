#!/usr/bin/env node
'use strict';

// Synthetic timing experiment. The peer advances a virtual monotonic clock.
// No network, audio device, credentials or wall-clock sleeps are involved.
const { writeFileSync } = require('node:fs');
const { parseArgs } = require('node:util');

const { experiment } = require('../src/experiment.js');

function main() {
  const { values } = parseArgs({
    options: {
      coarse: { type: 'boolean' },
      delay: { type: 'string', default: '200' },
      out: { type: 'string' },
      help: { type: 'boolean', short: 'h' }
    }
  });
  if (values.help) {
    console.log('node tools/experiment.js [--coarse] [--delay MS] [--out FILE]');
    console.log('Inject a synthetic delay during connection (A) or after text submission (B).');
    console.log('The default is 200 ms. --coarse hides the intermediate timing events.');
    console.log('Print JSON to stdout or create a new file with --out.');
    return;
  }
  const trace = experiment({ delay: Number(values.delay || NaN), coarse: values.coarse });
  const json = JSON.stringify(trace, null, 2) + '\n';
  if (values.out !== undefined) writeFileSync(values.out, json, { flag: 'wx' });
  else process.stdout.write(json);
}

if (require.main === module) {
  try {
    main();
  } catch (error) {
    console.error(error.message);
    process.exitCode = 1;
  }
}

module.exports = { experiment };
