"""Process-local blocking PyAudio subset for a single synthetic turn.

Only import this from a fresh test interpreter. No dependency on PortAudio.
"""
from array import array
from importlib.machinery import ModuleSpec
from math import isfinite, sin, tau
import sys
from threading import Event, Lock
import time
from types import ModuleType
import wave

paFloat32, paInt16 = 1, 8
WIDTH = {paInt16: 2, paFloat32: 4}
THRESHOLD = 0.01


def get_format_from_width(width, unsigned=True):
    if width != 2:
        raise ValueError("Only 16-bit PCM WAV samples are supported")
    return paInt16


def stimulus(path=None):
    """Mono PCM16. A voiced test signal by default, or a synthetic WAV."""
    if path is not None:
        with wave.open(str(path), "rb") as f:
            rate, count = f.getframerate(), f.getnframes()
            if (f.getnchannels(), f.getsampwidth()) != (1, 2) or not 8000 <= rate <= 96000:
                raise ValueError("Use a synthetic mono 16-bit PCM WAV at 8–96 kHz")
            if not 0 < count <= 10 * rate:
                raise ValueError("Use a single synthetic utterance of up to ten seconds")
            samples = array("h", f.readframes(count))
            if len(samples) != count:
                raise ValueError("Truncated WAV file")
            if sys.byteorder != "little":
                samples.byteswap()
    else:
        rate = 16000
        samples = array("h")
        for i in range(11200):
            phase = tau * 130 * i / rate
            envelope = min(1, i / 160, (11199 - i) / 160)
            samples.append(round(envelope * (4500 * sin(phase) + 2500 * sin(6 * phase)
                                             + 1500 * sin(9 * phase))))
    if not any(abs(x) > 32768 * THRESHOLD for x in samples):
        raise ValueError("Input has no signal above the threshold")
    return rate, bytes((rate // 2) * 2) + samples.tobytes()


def _adapt_stimulus(fixture, source_hz, target_hz):
    """Linearly interpolate mono PCM16, keeping the half-second lead silent."""
    if source_hz == target_hz:
        return fixture
    samples = memoryview(fixture).cast("h")[source_hz // 2:]
    output = array("h", [0]) * (target_hz // 2)
    count = max(1, round(len(samples) * target_hz / source_hz))
    for frame in range(count):
        # Locate each sample from the absolute frame number to avoid drift.
        index, fraction = divmod(frame * source_hz, target_hz)
        left = samples[index]
        right = samples[min(index + 1, len(samples) - 1)]
        output.append(round(left + (right - left) * fraction / target_hz))
    return output.tobytes()


def first_signal(data, fmt):
    """Index of the first above-threshold sample in a mono block."""
    samples = memoryview(data).cast("h" if fmt == paInt16 else "f")
    if fmt == paFloat32 and not all(map(isfinite, samples)):
        raise ValueError("Invalid floating-point PCM")
    limit = THRESHOLD * (32768 if fmt == paInt16 else 1)
    return next((i for i, sample in enumerate(samples) if abs(sample) > limit), None)


class Probe:
    """One input utterance and one reply. Never keep output samples."""

    def __init__(self, wav=None, clock=time.perf_counter_ns, sleep=time.sleep):
        self.rate, self.fixture = stimulus(wav)
        self.clock, self.sleep = clock, sleep
        self.signal = Event()
        self.lock = Lock()
        self.reader = self.writer = None
        self.read_ns = self.write_ns = self.signal_ns = None
        self.read_frames = self.silent_frames = self.signal_offset = 0
        self.invalid = False

    def on_read(self, stream, frames):
        with self.lock:
            if self.reader is not None and self.reader is not stream:
                self.invalid = True
            self.reader = stream
            self.read_frames = frames
            self.read_ns = self.clock()

    def on_write(self, stream, offset, frames):
        with self.lock:
            if self.signal.is_set():
                return
            if self.reader is None or self.reader.cursor < self.reader.active_end:
                # Some clients keep the sink warm by writing zeros during capture.
                # An actual greeting or overlapping signal is ambiguous.
                if offset is None:
                    return
                self.invalid = True
            if self.writer is None:
                self.writer = stream
                self.write_ns = self.clock()
            elif self.writer is not stream:
                self.invalid = True
            if offset is None:
                self.silent_frames += frames
            else:
                self.signal_offset = offset
                self.signal_ns = self.write_ns if not self.silent_frames else self.clock()
                self.signal.set()

    def result(self):
        with self.lock:
            if self.read_ns is None or self.signal_ns is None:
                raise RuntimeError("Missing an active input read or output signal")
            if self.invalid or self.write_ns < self.read_ns or self.reader.cursor < self.reader.active_end:
                raise RuntimeError("Ambiguous, incomplete or overlapping turn")
            events = {
                "last_active_read": 0,
                "virtual_write": round((self.write_ns - self.read_ns) / 1e6, 3),
                "virtual_signal": round((self.signal_ns - self.read_ns) / 1e6, 3),
            }
            details = {
                "input_hz": self.reader.rate, "last_read_frames": self.read_frames,
                "output_hz": self.writer.rate,
                "output_format": "int16" if self.writer.fmt == paInt16 else "float32",
                "silent_frames": self.silent_frames, "offset_in_signal_block": self.signal_offset,
            }
            return {"events": events, "virtual_audio": details}

    def install(self):
        if any(name in sys.modules for name in ("pyaudio", "_portaudio", "pyaudio._portaudio")):
            raise RuntimeError("Install virtual audio before importing PyAudio")
        module = ModuleType("pyaudio")
        module.__spec__ = ModuleSpec("pyaudio", loader=None)
        probe = self

        class PyAudio(_Owner):
            def __init__(self):
                super().__init__(probe)

        PyAudio.Stream = Stream
        module.PyAudio = PyAudio
        module.Stream = Stream
        module.paInt16, module.paFloat32 = paInt16, paFloat32
        module.paDirectSound = 1
        module.get_sample_size = WIDTH.__getitem__
        module.get_format_from_width = get_format_from_width
        module.TURNGAP_VIRTUAL = True
        module.TURNGAP_SIGNAL = self.signal
        sys.modules["pyaudio"] = module


class _Owner:
    """Expose only the two synthetic endpoints to device enumeration."""

    get_format_from_width = staticmethod(get_format_from_width)

    def __init__(self, probe):
        self.probe = probe
        self.streams = set()
        self.terminated = False

    def get_host_api_count(self):
        return 1

    def get_host_api_info_by_index(self, index):
        if index != 0:
            raise OSError("No such host")
        return dict(index=0, type=0, name="Turngap", deviceCount=2,
                    defaultInputDevice=0, defaultOutputDevice=1)

    def get_device_count(self):
        return 2

    def get_device_info_by_index(self, index):
        if index not in (0, 1):
            raise OSError("No such device")
        return dict(index=index, name=("Test microphone", "Test output")[index], hostApi=0,
                    maxInputChannels=1 - index, maxOutputChannels=index,
                    defaultSampleRate=float(self.probe.rate if index == 0 else 24000))

    def get_default_input_device_info(self):
        return self.get_device_info_by_index(0)

    def get_default_output_device_info(self):
        return self.get_device_info_by_index(1)

    def get_sample_size(self, format):
        return WIDTH[format]

    def open(self, rate, channels, format, input=False, output=False, input_device_index=None,
             output_device_index=None, frames_per_buffer=1024, start=True, stream_callback=None):
        if self.terminated:
            raise OSError("PyAudio has been terminated")
        if stream_callback is not None or channels != 1 or bool(input) == bool(output):
            raise ValueError("Expected a blocking mono stream in one direction")
        if input_device_index not in (None, 0) or output_device_index not in (None, 1):
            raise OSError("No such device")
        if format not in WIDTH or not isinstance(rate, int) or not 8000 <= rate <= 96000:
            raise ValueError("Unsupported PCM format or rate")
        if input and format != paInt16:
            raise ValueError("Input requires int16 PCM")
        stream = Stream(self, rate, format, input, start)
        self.streams.add(stream)
        return stream

    def terminate(self):
        self.terminated = True
        for stream in list(self.streams):
            stream.close()


class Stream:
    def __init__(self, owner, rate, fmt, reading, start):
        self.owner, self.probe = owner, owner.probe
        self.rate, self.fmt, self.reading = rate, fmt, reading
        self.running, self.closed = start, False
        self.cursor = 0
        if reading:
            # Each open plays the same fixture. A short calibration read only gets zeros.
            self.fixture = _adapt_stimulus(self.probe.fixture, self.probe.rate, rate)
            samples = memoryview(self.fixture).cast("h")
            self.active_end = next((i + 1 for i in reversed(range(len(samples)))
                                    if abs(samples[i]) > THRESHOLD * 32768), None)
            if self.active_end is None:
                raise ValueError("No input signal above the threshold at the requested rate")

    def is_active(self):
        return self.running

    def is_stopped(self):
        return not self.running

    def start_stream(self):
        if self.closed:
            raise OSError("Closed stream")
        self.running = True

    def stop_stream(self):
        self.running = False

    def close(self):
        self.running = False
        self.closed = True
        self.owner.streams.discard(self)

    def read(self, num_frames, exception_on_overflow=True):
        if not self.reading or not self.running:
            raise OSError("Inactive input")
        if not isinstance(num_frames, int) or not 0 <= num_frames <= self.rate * 10:
            raise ValueError("Invalid input size")
        end = self.cursor + num_frames
        block = self.fixture[2 * self.cursor:2 * end].ljust(2 * num_frames, b"\0")
        active = first_signal(block, self.fmt) is not None
        self.probe.sleep(num_frames / self.rate)
        if not self.running:
            raise OSError("Input stopped")
        self.cursor = end
        if active:
            self.probe.on_read(self, num_frames)
        return block

    def write(self, frames, num_frames=None, exception_on_underflow=False):
        if self.reading or not self.running:
            raise OSError("Inactive output")
        data = memoryview(frames).cast("B")
        width = WIDTH[self.fmt]
        if num_frames is None:
            if len(data) % width:
                raise ValueError("Partial PCM frame")
            num_frames = len(data) // width
        if not isinstance(num_frames, int) or not 0 <= num_frames * width <= len(data):
            raise ValueError("Invalid output size")
        if num_frames:
            offset = first_signal(data[:num_frames * width], self.fmt)
            # Timestamp acceptance, then apply one block of backpressure.
            self.probe.on_write(self, offset, num_frames)
            self.probe.sleep(num_frames / self.rate)
