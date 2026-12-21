"""Run the RapidOCR models on an Intel NPU / iGPU through OpenVINO (optional: `pip install openvino`).

The NPU only takes fixed input shapes, while RapidOCR feeds dynamic ones, so StaticSession replaces the
onnxruntime session of the detector and the recognizer: it compiles one model per shape (cached on disk) and
leaves rare shapes to the original CPU session.
Measured on a Core Ultra 7 155H, 14,000 px of a real chapter: onnxruntime CPU 14.2 s, NPU 2.6 s, iGPU 2.1 s, same text.
The NPU is preferred over the iGPU because llama.cpp uses the iGPU."""
from __future__ import annotations

import logging
from collections import Counter
from pathlib import Path
from typing import Callable

import numpy as np

log = logging.getLogger(__name__)

DEVICES = {"npu": "NPU", "igpu": "GPU"}  # our name -> OpenVINO name
REC_STEP, REC_MIN, REC_MAX = 160, 320, 1920  # recognizer width buckets (px)


def available() -> list[str]:
    """Usable accelerators, preferred first."""
    try:
        import openvino as ov
        found = ov.Core().available_devices
    except Exception as e:
        log.debug("OpenVINO not usable: %s", e)
        return []
    return [k for k, v in DEVICES.items() if any(d.split(".")[0] == v for d in found)]


class StaticSession:
    """Drop-in for a RapidOCR inference session. `compile_shape(shape)` returns a callable: input -> output array."""

    def __init__(self, fallback, compile_shape: Callable[[tuple], Callable], rec: bool):
        self.fallback, self.compile_shape, self.rec = fallback, compile_shape, rec
        self.models: dict[tuple, Callable] = {}
        self.seen: Counter = Counter()

    def __getattr__(self, name):  # character list etc.
        return getattr(self.fallback, name)

    def _model(self, shape: tuple) -> Callable:
        if shape not in self.models:
            self.models[shape] = self.compile_shape(shape)
        return self.models[shape]

    def __call__(self, x: np.ndarray) -> np.ndarray:
        x = np.ascontiguousarray(x, dtype=np.float32)
        return self._recognize(x) if self.rec else self._detect(x)

    def _detect(self, x: np.ndarray) -> np.ndarray:
        self.seen[x.shape] += 1
        if self.seen[x.shape] < 2:  # e.g. the last, shorter window of a chapter: not worth compiling
            return self.fallback(x)
        return self._model(x.shape)(x)

    def _recognize(self, x: np.ndarray) -> np.ndarray:
        n, c, h, w = x.shape
        width = max(REC_MIN, -(-w // REC_STEP) * REC_STEP)
        if width > REC_MAX:
            return self.fallback(x)
        out = []
        for row in x:  # one line at a time; RapidOCR itself pads narrower lines with zeros
            padded = np.zeros((1, c, h, width), np.float32)
            padded[0, :, :, :w] = row
            y = self._model(padded.shape)(padded)
            out.append(y[:, :-(-y.shape[1] * w // width)])  # drop the time steps of the extra padding
        return np.concatenate(out)

    def infer_argmax(self, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        y = self(x)
        return y.argmax(axis=-1), y.max(axis=-1)


def attach(engine, device: str, cache_dir: Path) -> None:
    """Move a RapidOCR engine's detector and recognizer to `device` ("npu" | "igpu")."""
    import openvino as ov
    core = ov.Core()
    Path(cache_dir).mkdir(parents=True, exist_ok=True)
    core.set_property({"CACHE_DIR": str(cache_dir)})  # first compile takes ~10 s per shape on the NPU

    def compiler(model_path: str):
        def compile_shape(shape: tuple) -> Callable:
            model = core.read_model(model_path)
            model.reshape(list(shape))
            request = core.compile_model(model, DEVICES[device], {"PERFORMANCE_HINT": "LATENCY"}).create_infer_request()
            return lambda x: request.infer({0: x})[0].copy()
        return compile_shape

    for part, rec in ((engine._load_det_model(), False), (engine._load_rec_model(), True)):
        compile_shape = compiler(part.session.session._model_path)
        part.session = StaticSession(part.session, compile_shape, rec)
