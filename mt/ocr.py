"""OCR over the stitched strip (RapidOCR / PP-OCR, ONNX). Device order: CUDA, Intel NPU, Intel iGPU, CPU."""
from __future__ import annotations

import logging
from typing import Callable

import numpy as np

from .models import Line
from .strip import windows

log = logging.getLogger(__name__)

Detection = tuple[list[list[float]], str, float]  # box (4 pts, tile coords), text, score
Recognizer = Callable[[np.ndarray], list[Detection]]


def ocr_strip(strip: np.ndarray, recognize: Recognizer, win: int = 1600, overlap: int = 400) -> list[Line]:
    lines = []
    for y0, y1, lo, hi in windows(strip.shape[0], win, overlap):
        for box, text, score in recognize(np.ascontiguousarray(strip[y0:y1])):
            pts = [[float(x), float(y) + y0] for x, y in box]
            cy = sum(p[1] for p in pts) / 4
            if lo <= cy < hi:
                lines.append(Line(box=pts, text=str(text).strip(), score=float(score)))
    return lines


def _cuda_ready() -> bool:
    try:
        import onnxruntime as ort
        if hasattr(ort, "preload_dlls"):
            ort.preload_dlls()
        return "CUDAExecutionProvider" in ort.get_available_providers()
    except Exception as e:  # pragma: no cover - environment dependent
        log.info("onnxruntime CUDA not usable: %s", e)
        return False


class RapidOcrEngine:
    """Callable recognizer: RGB tile -> detections."""

    def __init__(self, lang: str = "en", device: str = "auto"):
        from rapidocr import RapidOCR
        params: dict = {}
        try:
            from rapidocr import LangRec
            params["Rec.lang_type"] = LangRec.EN if lang == "en" else LangRec.CH
        except Exception as e:  # pragma: no cover
            log.warning("rapidocr LangRec unavailable (%s); using default recognizer", e)
        self.device = "cuda" if device in ("auto", "cuda") and _cuda_ready() else "cpu"
        if device == "cuda" and self.device != "cuda":
            log.warning("CUDA is not usable for OCR; falling back to CPU")
        if self.device == "cuda":
            params.update({"EngineConfig.onnxruntime.use_cuda": True})
        try:
            self.engine = RapidOCR(params=params)
        except Exception as e:
            if self.device != "cuda":
                raise
            log.warning("RapidOCR on GPU failed (%s); falling back to CPU", e)
            params.pop("EngineConfig.onnxruntime.use_cuda", None)
            self.device = "cpu"
            self.engine = RapidOCR(params=params)
        if self.device == "cpu" and device != "cpu":
            self._use_openvino(device)
        log.info("OCR: rapidocr lang=%s device=%s", lang, self.device)

    def _use_openvino(self, device: str) -> None:
        from . import ocr_openvino, runtime
        found = ocr_openvino.available()
        if device in ocr_openvino.DEVICES and device not in found:
            log.warning("OCR device %s not found (needs `pip install openvino` and the Intel driver); using CPU", device)
        for name in found if device == "auto" else [d for d in found if d == device]:
            try:
                ocr_openvino.attach(self.engine, name, runtime.home() / "ov_cache")
                self.device = name
                return
            except Exception as e:
                log.warning("OCR on %s failed (%s)", name, e)

    def __call__(self, tile_rgb: np.ndarray) -> list[Detection]:
        r = self.engine(np.ascontiguousarray(tile_rgb[:, :, ::-1]))  # rapidocr expects BGR
        if r is None or getattr(r, "boxes", None) is None:
            return []
        return [(np.asarray(b).tolist(), t, s) for b, t, s in zip(r.boxes, r.txts, r.scores)]
