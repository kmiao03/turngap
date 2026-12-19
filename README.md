<div align="center">

# Turngap

**Latency profiler for Python voice apps**

[Quickstart](#quickstart) · [Usage](#usage) · [Docs](#documentation) · [Agent guide](AGENTS.md)

</div>

## About

Turngap feeds synthetic speech to a PyAudio app and times its **first write** and **first non-silent block**.

Compare builds without a microphone, code changes or audio configuration.

## Demo

![Two runs with nearly identical response times. The second writes audio earlier but sends more silence.](docs/demo.gif)

The second run wrote audio **321 ms earlier**, but the first non-silent block arrived only **2 ms earlier**.

## Quickstart

Clone Turngap alongside your app.

```sh
git clone https://github.com/kmiao03/turngap.git
cd turngap
python turngap.pyz --demo --out demo.json
```

Open `turngap.html` in a browser and drop in `demo.json`. Use a new filename for each run.

## Installation

The repository includes both tools. No build or package installation is required.

- **CLI** — `turngap.pyz` uses the Python standard library. Tested on Python 3.12.
- **Viewer** — `turngap.html` runs offline in a browser.

## Usage

From `turngap/`, run a trusted client with its usual Python environment.

```sh
python turngap.pyz --out turn.json ../my-app/app.py
```

Turngap measures one turn. The client must listen on startup and use blocking mono PyAudio for input and output.

## Documentation

- [CLI options and compatibility](docs/pyaudio.md)
- [Trace format and measurements](docs/traces.md)
- [Integrations](docs/integrations.md)
- [Validation and benchmarks](docs/validation.md)
- [Development](docs/development.md)

## License

[MIT](LICENSE) · [Sample sources](docs/validation.md#sample-sources)
