#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用“纹理块锐度”复核已有 blur 标记，去掉场景纹理造成的假阳性。"""

import csv
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cull  # noqa: E402


def tex_sharp(img):
    g = img.convert("L")
    w, h = g.size
    s = 1600 / max(w, h)
    if s < 1:
        g = g.resize((round(w * s), round(h * s)), Image.LANCZOS)
    a = np.asarray(g, dtype=np.float64)
    H, W = a.shape
    grid = 4
    vals = []
    for i in range(grid):
        for j in range(grid):
            t = a[i * H // grid:(i + 1) * H // grid,
                  j * W // grid:(j + 1) * W // grid]
            tx = ndimage.sobel(t, axis=1)
            ty = ndimage.sobel(t, axis=0)
            energy = float((tx * tx + ty * ty).mean())
            if energy > 100:
                vals.append(float(ndimage.laplace(t).var()))
    vals.sort()
    return vals[len(vals) // 2] if vals else 0.0


def main():
    out = Path(sys.argv[1]).resolve()
    csv_path = out / "report.csv"
    rows = list(csv.DictReader(open(csv_path, encoding="utf-8-sig")))
    fields = list(rows[0].keys())

    before = Counter()
    after = Counter()
    changed = 0
    for idx, r in enumerate(rows, 1):
        flags = (r.get("标记") or "").split()
        for f in flags:
            before[f] += 1
        if not any(f in flags for f in ("疑似动态模糊", "疑似虚焦", "浅景深")):
            for f in flags:
                after[f] += 1
            continue

        p = Path(r.get("路径") or "")
        ts = 0.0
        if p.exists():
            try:
                ext = p.suffix.lower()
                if ext == ".dng":
                    img = cull.dng_preview(p)
                elif ext in cull.HEIF_EXTS:
                    cull._ensure_heif()
                    img = Image.open(p)
                    img.load()
                else:
                    img = cull.extract_preview_image(p)
                if img is not None:
                    ex = cull.read_exif(p) or {}
                    img = cull.apply_orientation(
                        img, cull.orientation_of(img, ex.get("orientation", 1)))
                    ts = tex_sharp(img)
            except Exception as e:  # noqa: BLE001
                print("ERR", p.name, e, flush=True)

        new = []
        for f in flags:
            if f == "疑似动态模糊":
                if ts < 80:
                    new.append(f)
            elif f == "疑似虚焦":
                if ts < 30:
                    new.append(f)
            elif f == "浅景深":
                pass
            else:
                new.append(f)
        if new != flags:
            changed += 1
        r["标记"] = " ".join(new)
        for f in new:
            after[f] += 1
        if idx % 50 == 0:
            print(f"复核 {idx}/{len(rows)}", flush=True)

    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    print("变更行数", changed, flush=True)
    for k in ("疑似动态模糊", "疑似虚焦", "浅景深"):
        print(f"{k}: {before[k]} -> {after[k]}", flush=True)


if __name__ == "__main__":
    main()
