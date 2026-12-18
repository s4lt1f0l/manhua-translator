"""One output file per chapter: self-contained HTML with the pages embedded (WebP by default), seamless vertical
scroll, read in any browser. The page remembers how far you scrolled (localStorage, per chapter title).
(A single long image is impossible: chapters exceed JPEG's 65,535 px / WebP's 16,383 px height limits.)"""
from __future__ import annotations

import base64
import html as html_lib
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image

WEBP_MAX = 16383
FORMATS = {"webp": ("WEBP", "image/webp", {"method": 4}), "jpeg": ("JPEG", "image/jpeg", {"optimize": True})}

TEMPLATE = """<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
<style>body{{margin:0;background:#111}}main{{max-width:800px;margin:0 auto}}img{{display:block;width:100%;height:auto}}
h1{{color:#ddd;font:16px sans-serif;text-align:center;padding:12px;margin:0}}
#bar{{position:fixed;top:0;left:0;height:3px;background:#4a9;width:0;z-index:9}}
#top{{position:fixed;right:12px;bottom:12px;border:0;border-radius:20px;padding:8px 12px;background:#333c;color:#ddd;
font:14px sans-serif;cursor:pointer}}</style></head>
<body><div id="bar"></div><h1>{title}</h1><main>
{imgs}
</main><h1>Hết chương</h1><button id="top" title="Lên đầu">▲</button>
<script>
(function () {{
  var key = "mt-pos:" + {key}, bar = document.getElementById("bar"), t = 0;
  function frac() {{ var h = document.documentElement.scrollHeight - innerHeight; return h > 0 ? scrollY / h : 0; }}
  addEventListener("load", function () {{
    var f = parseFloat(localStorage.getItem(key) || "0");
    if (f > 0.01 && f < 0.99) scrollTo(0, f * (document.documentElement.scrollHeight - innerHeight));
  }});
  addEventListener("scroll", function () {{
    bar.style.width = (frac() * 100) + "%";
    clearTimeout(t); t = setTimeout(function () {{ try {{ localStorage.setItem(key, frac()); }} catch (e) {{}} }}, 300);
  }}, {{passive: true}});
  document.getElementById("top").onclick = function () {{ scrollTo(0, 0); }};
}})();
</script></body></html>
"""


def write_html(pages: list[np.ndarray], title: str, dest: Path, quality: int = 80, fmt: str = "webp") -> Path:
    imgs = []
    for i, p in enumerate(pages):
        # WebP caps each side at 16,383 px; very tall source pages fall back to JPEG (65,535 px)
        pil_fmt, mime, extra = FORMATS["jpeg" if fmt == "webp" and max(p.shape[:2]) > WEBP_MAX else fmt]
        buf = io.BytesIO()
        Image.fromarray(p).save(buf, pil_fmt, quality=quality, **extra)
        imgs.append(f'<img src="data:{mime};base64,{base64.b64encode(buf.getvalue()).decode()}" '
                    f'alt="{i + 1}" decoding="async">')
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    key = json.dumps(title).replace("<", "\\u003c")  # safe inside <script>
    tmp.write_text(TEMPLATE.format(title=html_lib.escape(title), key=key, imgs="\n".join(imgs)), encoding="utf-8")
    tmp.replace(dest)
    return dest
