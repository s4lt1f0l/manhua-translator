"""Download and cache the binaries, models and font the pipeline needs (one-time per machine/session).

Cache dir: $MT_HOME, else %LOCALAPPDATA%/mt (Windows) or ~/.cache/mt. On Colab point MT_HOME at Drive
to avoid re-downloading ~10 GB every session."""
from __future__ import annotations

import logging
import os
import platform
import shutil
import subprocess
import tarfile
import zipfile
from pathlib import Path

import requests

log = logging.getLogger(__name__)

LLAMA_TAG = "b13435"
GH = f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA_TAG}/"
LLAMA_BUILDS = {
    "win-vulkan": [f"llama-{LLAMA_TAG}-bin-win-vulkan-x64.zip"],
    # prebuilt CUDA build needs the matching CUDA 12 runtime bundle, or it silently runs on CPU
    "linux-cuda": [f"llama-{LLAMA_TAG}-bin-ubuntu-cuda-12.8-x64.tar.gz",
                   f"cudart-llama-{LLAMA_TAG}-bin-ubuntu-cuda-12.8-x64.tar.gz"],
    "linux-vulkan": [f"llama-{LLAMA_TAG}-bin-ubuntu-vulkan-x64.tar.gz"],
}
MODELS = {
    "qwen3-14b": "https://huggingface.co/Qwen/Qwen3-14B-GGUF/resolve/main/Qwen3-14B-Q4_K_M.gguf",
    "qwen3-8b": "https://huggingface.co/Qwen/Qwen3-8B-GGUF/resolve/main/Qwen3-8B-Q4_K_M.gguf",
}
FONT_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/patrickhand/PatrickHand-Regular.ttf"
NVIDIA_DRIVER_DIRS = ["/usr/lib64-nvidia", "/usr/lib/x86_64-linux-gnu"]


def home() -> Path:
    if os.environ.get("MT_HOME"):
        p = Path(os.environ["MT_HOME"])
    elif os.name == "nt":
        p = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "mt"
    else:
        p = Path.home() / ".cache" / "mt"
    p.mkdir(parents=True, exist_ok=True)
    return p


def has_nvidia() -> bool:
    if not shutil.which("nvidia-smi"):
        return False
    return subprocess.run(["nvidia-smi", "-L"], capture_output=True).returncode == 0


def platform_build() -> str:
    if os.name == "nt":
        return "win-vulkan"
    if platform.system() == "Linux":
        return "linux-cuda" if has_nvidia() else "linux-vulkan"
    raise RuntimeError(f"unsupported platform {platform.system()}")


def default_model() -> str:
    return "qwen3-14b" if has_nvidia() else "qwen3-8b"


def download(url: str, dest: Path) -> Path:
    dest = Path(dest)
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    log.info("downloading %s", url)
    with requests.get(url, stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    tmp.replace(dest)
    return dest


def _extract(archive: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            z.extractall(dest)
    else:
        with tarfile.open(archive) as t:
            try:
                t.extractall(dest, filter="data")
            except TypeError:  # Python without extraction filters
                t.extractall(dest)


def ensure_llama(build: str | None = None) -> tuple[Path, list[str]]:
    """Returns (llama-server path, extra library dirs for PATH/LD_LIBRARY_PATH)."""
    build = build or platform_build()
    root = home() / "llama" / f"{LLAMA_TAG}-{build}"
    exe = "llama-server.exe" if os.name == "nt" else "llama-server"
    if not list(root.rglob(exe)):
        for name in LLAMA_BUILDS[build]:
            archive = download(GH + name, home() / "downloads" / name)
            _extract(archive, root)
    server = next(root.rglob(exe))
    if os.name != "nt":
        server.chmod(0o755)
    lib_dirs = sorted({str(p.parent) for p in root.rglob("*.so*")} | {str(server.parent)})
    lib_dirs += [d for d in NVIDIA_DRIVER_DIRS if Path(d, "libcuda.so.1").exists()]
    return server, lib_dirs


def ensure_model(name: str) -> Path:
    if name not in MODELS:
        p = Path(name)
        if p.exists():
            return p
        raise ValueError(f"unknown model {name!r}: use one of {list(MODELS)} or a .gguf path")
    url = MODELS[name]
    return download(url, home() / "models" / url.rsplit("/", 1)[-1])


def ensure_font() -> Path:
    return download(FONT_URL, home() / "fonts" / "PatrickHand-Regular.ttf")


def resolve_font(name: str | None) -> Path:
    """A font path, or a file name in ./fonts or $MT_HOME/fonts; the default font when unset or not found."""
    if name:
        for p in (Path(name), Path("fonts") / name, home() / "fonts" / name):
            if p.is_file():
                return p
        log.warning("font %s not found in ./fonts or %s; using the default font", name, home() / "fonts")
    return ensure_font()
