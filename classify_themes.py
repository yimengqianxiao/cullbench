#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CLIP 零样本主题分类：读 report.csv 的缩略图，输出 themes.json。"""

import argparse
import csv
import hashlib
import json
import sys
import time
from pathlib import Path

import torch
from PIL import Image
from transformers import CLIPModel, CLIPProcessor

if sys.stdout is not None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import cull  # noqa: E402

MODEL_ROOT = cull.default_model_root()
MODEL = str(MODEL_ROOT / "clip-vit-base-patch32")

# 英文提示词给 CLIP，中文标签给界面
THEMES = {
    "人像": [
        "a portrait photo of a person",
        "a close-up photo of a person's face",
        "a group of people posing for a photo",
        "a selfie photo",
    ],
    "建筑": [
        "a photo of a building",
        "architectural photography of a building",
        "a photo of a city skyline",
        "a photo of the interior of a building",
    ],
    "汽车": [
        "a photo of a car",
        "a sports car on a road",
        "a close-up photo of a car",
        "a race car on a track",
    ],
    "飞机": [
        "a photo of an airplane",
        "an aircraft flying in the sky",
        "an airplane on the airport runway",
    ],
    "火车": [
        "a photo of a train",
        "a railway train on tracks",
        "a high-speed train",
    ],
    "艺术/展览": [
        "an art exhibition in a gallery",
        "a painting hanging on a wall",
        "a museum interior with artworks",
        "a calligraphy artwork",
    ],
    "雕塑/纪念物": [
        "a photo of a sculpture",
        "a statue on a pedestal",
        "a public monument",
        "a bronze statue",
    ],
    "自然风景": [
        "a landscape photo of mountains and fields",
        "a nature scene with trees and water",
        "a sunset over a landscape",
        "a photo of a river or lake",
    ],
    "夜景/星空": [
        "a night photo of a city",
        "fireworks in the night sky",
        "astrophotography of the starry sky",
        "a long exposure night landscape",
    ],
    "动物/鸟类": [
        "a photo of a bird",
        "a photo of an animal",
        "wildlife photography",
    ],
    "美食": [
        "a photo of food",
        "food photography of a dish",
        "a meal on a table",
    ],
    "活动/街拍": [
        "street photography of people",
        "a festival or event with a crowd",
        "a stage performance with performers",
        "a ceremony",
        "people at a market or street",
    ],
    "静物/物件": [
        "a still life photo of objects",
        "a photo of an object on a table",
        "a product photo",
    ],
    "其他/日常": [
        "a casual snapshot photo",
        "an everyday scene",
        "a random photo of daily life",
        "a photo that does not fit a specific category",
    ],
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("output", help="结果目录（含 report.csv 和 thumbs/）")
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    out = Path(args.output).resolve()
    rows = list(csv.DictReader(open(out / "report.csv", encoding="utf-8-sig")))
    cache_path = out / "themes.json"
    cache = {}
    if cache_path.exists() and not args.force:
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except ValueError:
            cache = {}

    print("加载 CLIP 模型…", flush=True)
    model = CLIPModel.from_pretrained(MODEL)
    proc = CLIPProcessor.from_pretrained(MODEL)
    model.eval()

    labels = list(THEMES)
    prompts, owner = [], []
    for label, ps in THEMES.items():
        for p in ps:
            prompts.append(p)
            owner.append(label)

    with torch.no_grad():
        text_inputs = proc(text=prompts, return_tensors="pt", padding=True)
        tf = model.get_text_features(**text_inputs)
        if hasattr(tf, "pooler_output"):
            tf = tf.pooler_output
        tf = tf / tf.norm(dim=-1, keepdim=True)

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
    print(f"待分类 {len(todo)} 张", flush=True)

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
            sims = feats @ tf.T

        for j, (idx, _) in enumerate(valid):
            path = chunk[idx][0]
            sim = sims[j]
            theme_scores = {}
            for k, label in enumerate(owner):
                v = float(sim[k])
                if v > theme_scores.get(label, -1.0):
                    theme_scores[label] = v
            vals = torch.tensor(list(theme_scores.values()))
            probs = (vals * 100).softmax(dim=0)
            ranked = sorted(zip(theme_scores.keys(), probs.tolist()),
                            key=lambda x: -x[1])
            cache[path] = {
                "theme": ranked[0][0],
                "score": round(ranked[0][1], 3),
                "top": [[l, round(s, 3)] for l, s in ranked[:3]],
            }

        done = min(start + len(chunk), len(todo))
        if start % (args.batch * 8) == 0 or done == len(todo):
            print(f"{done}/{len(todo)}  {time.time()-t0:.0f}s", flush=True)
        cache_path.write_text(json.dumps(cache, ensure_ascii=False),
                              encoding="utf-8")

    # 汇总
    from collections import Counter
    cnt = Counter(v["theme"] for v in cache.values())
    print("完成，主题分布：", flush=True)
    for k, v in cnt.most_common():
        print(f"  {k}: {v}", flush=True)
    print(f"输出 {cache_path}", flush=True)


if __name__ == "__main__":
    main()
