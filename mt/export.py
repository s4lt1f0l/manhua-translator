"""One output file per chapter: self-contained HTML with the pages embedded as JPEG, seamless vertical scroll.
(A single long JPEG is impossible: chapters exceed JPEG's 65,535 px height limit.)"""
from __future__ import annotations

import base64
import html as html_lib
import io
from pathlib import Path

import numpy as np
from PIL import Image

TEMPLATE = """<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
<style>body{{margin:0;background:#111}}main{{max-width:800px;margin:0 auto}}img{{display:block;width:100%;height:auto}}
h1{{color:#ddd;font:16px sans-serif;text-align:center;padding:12px;margin:0}}</style></head>
<body><h1>{title}</h1><main>
{imgs}
</main></body></html>
"""


def write_html(pages: list[np.ndarray], title: str, dest: Path, quality: int = 85) -> Path:
    imgs = []
    for i, p in enumerate(pages):
        buf = io.BytesIO()
        Image.fromarray(p).save(buf, "JPEG", quality=quality, optimize=True)
        imgs.append(f'<img src="data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode()}" alt="{i + 1}">')
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    tmp.write_text(TEMPLATE.format(title=html_lib.escape(title), imgs="\n".join(imgs)), encoding="utf-8")
    tmp.replace(dest)
    return dest
