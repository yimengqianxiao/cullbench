#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LAION 审美分：CLIP-L/14 特征 + 人类评分头，输出 aesthetics.json。"""

import argparse
import csv
import hashlib
import json
import sys
import time
from pathlib import Path

import torch
import torch.nn as nn
from PIL import Image
from transformers import CLIPModel, CLIPProcessor

if sys.stdout is not None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import cull  # noqa: E402

MODEL_ROOT = cull.default_model_root()
MODEL_DIR = MODEL_ROOT / "clip-vit-large-patch14"
HEAD_PATH = MODEL_ROOT / "aesthetic_head.pth"


class MLP(nn.Module):
    def __init__(self):
        super().__init__()
        self.layers = nn.Sequential(
            nn.Linear(768, 1024), nn.Dropout(0.2),
            nn.Linear(1024, 128), nn.Dropout(0.2),
            nn.Linear(128, 64), nn.Dropout(0.1),
            nn.Linear(64, 16), nn.Linear(16, 1),
        )

    def forward(self, x):
        return self.layers(x)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("output")
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    out = Path(args.output).resolve()
    rows = list(csv.DictReader(open(out / "report.csv", encoding="utf-8-sig")))
    cache_path = out / "aesthetics.json"
    cache = {}
    if cache_path.exists() and not args.force:
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except ValueError:
            cache = {}

    print("加载 CLIP-L/14…", flush=True)
    model = CLIPModel.from_pretrained(str(MODEL_DIR))
    proc = CLIPProcessor.from_pretrained(str(MODEL_DIR))
    model.eval()

    head = MLP()
    state = torch.load(str(HEAD_PATH), map_location="cpu")
    head.load_state_dict(state)
    head.eval()

    todo = []
    for r in rows:
        path = r.get("路径") or ""
        if not path:
            continue
        key = hashlib.md5(path.encode("utf-8")).hexdigest()[:16] + ".jpg"
        tp = out / "thumbs" / key
        if not tp.exists():
            continue
        if not args.force and path in cache:
            continue
        todo.append((path, tp))
    if args.limit:
        todo = todo[:args.limit]
    print(f"待打分 {len(todo)} 张", flush=True)

    t0 = time.time()
    for start in range(0, len(todo), args.batch):
        chunk = todo[start:start + args.batch]
        imgs = []
        for _, tp in chunk:
            try:
                imgs.append(Image.open(tp).convert("RGB"))
            except Exception:
                imgs.append(None)
        valid = [(i, im) for i, im in enumerate(imgs) if im is not None]
        if not valid:
            continue
        batch = [im for _, im in valid]
        with torch.no_grad():
            inputs = proc(images=batch, return_tensors="pt")
            feats = model.get_image_features(**inputs)
            if hasattr(feats, "pooler_output"):
                feats = feats.pooler_output
            feats = feats / feats.norm(dim=-1, keepdim=True)
            scores = head(feats).squeeze(-1).tolist()
        for (idx, _), score in zip(valid, scores):
            cache[chunk[idx][0]] = round(float(score), 3)

        done = min(start + len(chunk), len(todo))
        if start % (args.batch * 8) == 0 or done == len(todo):
            print(f"{done}/{len(todo)}  {time.time()-t0:.0f}s", flush=True)
        cache_path.write_text(json.dumps(cache, ensure_ascii=False),
                              encoding="utf-8")

    vals = sorted(cache.values())
    n = len(vals)
    if n:
        def q(p):
            return vals[min(n - 1, int(p * n))]
        print(f"完成 {n} 张：min={vals[0]:.2f} p10={q(.1):.2f} "
              f"median={q(.5):.2f} p90={q(.9):.2f} max={vals[-1]:.2f}",
              flush=True)
    print(f"输出 {cache_path}", flush=True)


if __name__ == "__main__":
    main()
