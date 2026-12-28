"""Khmer speech-to-text on this server: Whisper base trained on Khmer, run with ONNX Runtime.

sherpa-onnx can't load this model's files, so the few steps around it are written out here."""

import json
from pathlib import Path

import numpy as np

RATE = 16_000
WINDOW_SECONDS = 30
_FFT, _HOP, _MELS, _FRAMES = 400, 160, 80, 3000
_START, _KHMER, _TRANSCRIBE, _PLAIN, _END = 50258, 50323, 50359, 50363, 50257

# The vocabulary writes every byte as one printable character, as GPT-2 did.
_PRINTABLE = [*range(33, 127), *range(161, 173), *range(174, 256)]
_BYTES = {chr(b): b for b in _PRINTABLE} | {
    chr(256 + n): b for n, b in enumerate(b for b in range(256) if b not in _PRINTABLE)
}


def _mel_filters() -> np.ndarray:
    """Whisper's 80 mel bands: the Slaney scale, each band with the same area."""

    def to_mel(hz):
        hz = np.asarray(hz, float)
        return np.where(hz < 1000, hz * 3 / 200, 15 + np.log(np.maximum(hz, 1e-9) / 1000) * 27 / np.log(6.4))

    def to_hz(mel):
        return np.where(mel < 15, mel * 200 / 3, 1000 * np.exp((mel - 15) * np.log(6.4) / 27))

    freqs = np.fft.rfftfreq(_FFT, 1 / RATE)
    edges = to_hz(np.linspace(0, to_mel(RATE / 2), _MELS + 2))
    rising = (freqs - edges[:-2, None]) / (edges[1:-1] - edges[:-2])[:, None]
    falling = (edges[2:, None] - freqs) / (edges[2:] - edges[1:-1])[:, None]
    return (np.maximum(0, np.minimum(rising, falling)) * (2 / (edges[2:] - edges[:-2]))[:, None]).astype(np.float32)


def log_mel(samples: np.ndarray) -> np.ndarray:
    x = np.zeros(WINDOW_SECONDS * RATE, np.float32)
    x[: min(len(samples), len(x))] = samples[: len(x)]
    x = np.pad(x, _FFT // 2, mode="reflect")
    frames = np.lib.stride_tricks.sliding_window_view(x, _FFT)[::_HOP][:_FRAMES]
    window = np.hanning(_FFT + 1)[:-1].astype(np.float32)
    power = np.abs(np.fft.rfft(frames * window, axis=1)) ** 2
    mel = np.log10(np.maximum(_mel_filters() @ power.T.astype(np.float32), 1e-10))
    return ((np.maximum(mel, mel.max() - 8) + 4) / 4)[None].astype(np.float32)


class KhmerWhisper:
    def __init__(self, folder: Path, threads: int):
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.log_severity_level = 3

        def load(name: str):
            return ort.InferenceSession(str(folder / name), options, providers=["CPUExecutionProvider"])

        self._encoder, self._decoder = load("encoder_model.onnx"), load("decoder_model_merged.onnx")
        vocabulary = json.loads((folder / "tokenizer.json").read_text(encoding="utf-8"))["model"]["vocab"]
        self._pieces = {number: piece for piece, number in vocabulary.items() if number < _END}
        self._past = [i.name for i in self._decoder.get_inputs() if i.name.startswith("past_key_values")]
        self._outputs = [o.name for o in self._decoder.get_outputs()]
        self._heads = next(i.shape[1] for i in self._decoder.get_inputs() if i.name == self._past[0])

    def transcribe(self, samples: np.ndarray) -> str:
        """Up to 30 seconds of mono float32 at 16 kHz."""
        hidden = self._encoder.run(None, {"input_features": log_mel(samples)})[0]
        size = hidden.shape[2] // self._heads
        cache = {name: np.zeros((1, self._heads, 0, size), np.float32) for name in self._past}
        tokens = [_START, _KHMER, _TRANSCRIBE, _PLAIN]
        feed, out = tokens, []
        # Khmer needs several tokens for a letter. The limit stops the model from repeating itself on unclear sound.
        for _ in range(min(440, int(40 + len(samples) / RATE * 60))):
            result = dict(zip(self._outputs, self._decoder.run(None, {
                "input_ids": np.array([feed], np.int64), "encoder_hidden_states": hidden,
                "use_cache_branch": np.array([bool(out)]), **cache,
            }), strict=True))  # fmt: skip
            scores = result["logits"][0, -1]
            scores[_START:] = -np.inf  # languages, tasks and times
            if not out:
                scores[[220, _END]] = -np.inf
            best = int(scores.argmax())
            if best == _END:
                break
            out.append(best)
            feed = [best]
            for name in self._past:
                new = result[name.replace("past_key_values", "present")]
                # What was heard doesn't change, so its part of the memory is only returned the first time.
                if new.shape[2] and (len(out) == 1 or ".decoder." in name):
                    cache[name] = new
        data = bytes(_BYTES[c] for n in out for c in self._pieces.get(n, ""))
        return data.decode("utf-8", errors="ignore").strip()
