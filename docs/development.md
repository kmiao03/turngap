# Development

The [launcher](../tools/probe.py) uses [virtual PyAudio streams](../tools/virtual_audio.py). The HTML viewer bundles the files in [src/](../src) with the [sample traces](../examples).

## Build

Run from the Turngap root with Node.js 22+ and Python 3.12. The build scripts use only their standard libraries.

```sh
node tools/build.js
python tools/build_probe.py
```

Edit the sources and rebuild the corresponding `turngap.html` or `turngap.pyz` before committing changes.

## Tests

```sh
node --test "tests/*.test.js"
python -B -m unittest discover -s tests
```

## Browser checks

`node tools/check-browser.js` requires Playwright and Chrome. `node tools/record-demo.js` also requires Sharp to regenerate the [demo GIF](demo.gif).

See [validation](validation.md) for the offline client experiments.
