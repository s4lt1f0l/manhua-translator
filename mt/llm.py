"""llama.cpp server lifecycle + minimal OpenAI-compatible chat client (localhost only)."""
from __future__ import annotations

import logging
import os
import re
import socket
import subprocess
import time
from pathlib import Path

import requests

log = logging.getLogger(__name__)

# Reply format: {"<n>": "<text>", ...}. Plain JSON mode lets Qwen leak Chinese words into Vietnamese sentences
# (about 3 bubbles per chapter), so the grammar forbids CJK characters, fullwidth forms and \\u escapes.
REPLY_GRAMMAR = r"""
root ::= "{" ws pair ("," ws pair)* ws "}"
pair ::= "\"" [0-9]+ "\"" ":" ws str
str  ::= "\"" char* "\""
char ::= [^"\\\x00-\x1F\u2E80-\u9FFF\uF900-\uFAFF\uFF00-\uFFEF] | "\\" ["\\/n]
ws   ::= [ \n]{0,4}
"""


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def free_port(start: int) -> int:
    for p in range(start, start + 50):
        if port_free(p):
            return p
    raise RuntimeError(f"no free port in {start}-{start + 49}")


def parse_devices(text: str) -> list[str]:
    """Lines like '  CUDA0: Tesla T4 (14912 MiB, ...)' or '  Vulkan0: Intel(R) Arc(TM) ...'."""
    return [m.group(1) for m in re.finditer(r"^\s*((?:CUDA|Vulkan|SYCL|ROCm|Metal|OpenCL)\d+:.*)$", text, re.M)]


class LlamaServer:
    """Starts `llama-server`, waits for /health while watching the process, stops it on exit.
    Port 8080 is taken on Colab, so the default is 8091 (next free port is used if busy)."""

    def __init__(self, binary: Path, model: Path, port: int = 8091, ctx: int = 16384, parallel: int = 1,
                 ngl: int = 99, lib_dirs: list[str] | None = None, log_path: Path | None = None,
                 require_gpu: bool = True):
        self.binary, self.model = Path(binary), Path(model)
        self.port = free_port(port)
        self.ctx, self.parallel, self.ngl = ctx, parallel, ngl
        self.require_gpu = require_gpu
        self.log_path = Path(log_path) if log_path else Path("llama-server.log")
        env = dict(os.environ)
        if lib_dirs:
            var = "PATH" if os.name == "nt" else "LD_LIBRARY_PATH"
            env[var] = os.pathsep.join(list(lib_dirs) + [env.get(var, "")])
        self.env = env
        self.proc: subprocess.Popen | None = None
        self.devices: list[str] = []

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def list_devices(self) -> list[str]:
        r = subprocess.run([str(self.binary), "--list-devices"], env=self.env, capture_output=True, text=True, timeout=120)
        return parse_devices(r.stdout + r.stderr)

    def start(self, timeout: float = 600) -> "LlamaServer":
        # llama.cpp silently falls back to CPU when its GPU backend can't load (e.g. missing CUDA 12 libs)
        self.devices = self.list_devices()
        log.info("llama.cpp devices: %s", self.devices or "none (CPU only)")
        if self.require_gpu and not self.devices:
            raise RuntimeError("llama.cpp sees no GPU: GPU backend failed to load (missing CUDA/Vulkan runtime libs?). "
                               "Pass --cpu to run on CPU anyway.")
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [str(self.binary), "-m", str(self.model), "--port", str(self.port), "-c", str(self.ctx),
               "-np", str(self.parallel), "-ngl", str(self.ngl if self.devices else 0)]
        self._log = open(self.log_path, "w", encoding="utf-8")
        t0 = time.time()
        self.proc = subprocess.Popen(cmd, stdout=self._log, stderr=subprocess.STDOUT, env=self.env)
        while True:
            if self.proc.poll() is not None:
                raise RuntimeError(f"llama-server exited ({self.proc.returncode}):\n{self.tail()}")
            try:
                if requests.get(self.url + "/health", timeout=2).status_code == 200:
                    break
            except requests.RequestException:
                pass
            if time.time() - t0 > timeout:
                self.stop()
                raise RuntimeError(f"llama-server not ready after {timeout:.0f}s:\n{self.tail()}")
            time.sleep(2)
        self.load_s = round(time.time() - t0, 1)
        log.info("llama-server ready on %s in %.0fs", self.url, self.load_s)
        return self

    def tail(self, n: int = 3000) -> str:
        try:
            return self.log_path.read_text(encoding="utf-8", errors="replace")[-n:]
        except OSError:
            return ""

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(20)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()


class LlmClient:
    def __init__(self, url: str, temperature: float = 0.3, max_tokens: int = 4000, timeout: float = 900,
                 think_max_tokens: int = 12000):
        self.url = url.rstrip("/")
        self.temperature, self.max_tokens, self.timeout = temperature, max_tokens, timeout
        self.think_max_tokens = think_max_tokens

    def chat(self, system: str, user: str, think: bool = False) -> tuple[str, dict]:
        """think=False: grammar-constrained translation reply. think=True: Qwen3 reasons first (speaker pass);
        no grammar, the caller extracts the JSON from the answer."""
        body = {
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0.6 if think else self.temperature,
            "max_tokens": self.think_max_tokens if think else self.max_tokens,
            "chat_template_kwargs": {"enable_thinking": think},
        }
        if not think:
            body["grammar"] = REPLY_GRAMMAR
        r = requests.post(self.url + "/v1/chat/completions", timeout=self.timeout, json=body)
        r.raise_for_status()
        j = r.json()
        content = j["choices"][0]["message"]["content"] or ""
        return re.sub(r"<think>.*?</think>", "", content, flags=re.S).strip(), j.get("timings", {})
