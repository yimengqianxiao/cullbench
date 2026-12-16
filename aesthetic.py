#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LAION 审美分：CLIP-L/14 特征 + 人类评分头，输出 aesthetics.json。

既可以单独运行，也由桌面版（selection_desk.py）通过子进程调用。
torch / transformers 在真正打分时才导入，方便桌面版在未安装模型依赖的环境下
调用 `--help` 或探测缓存状态。
"""

import argparse
import csv
import hashlib
import json
import os
import sys
import time
from pathlib import Path

if sys.stdout is not None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def default_model_root():
    """可选模型的根目录：优先 PHOTO_MODELS_DIR，否则 ~/.cache/cullbench。"""
    env = os.environ.get("PHOTO_MODELS_DIR")
    if env:
        return Path(env)
    return Path.home() / ".cache" / "cullbench"


def model_dir(root=None):
    return Path(root) if root else default_model_root()


def _build_head(torch):
    import torch.nn as nn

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

    return MLP()


def score_output(output, batch=8, limit=0, force=False, root=None,
                 progress=None, log=None):
    """给 <output>/thumbs 里的缩略图打审美分，写入 <output>/aesthetics.json。

    progress 回调签名 progress(done, total)；log 回调签名 log(line)。
    返回 {"new": 本次新打分数量, "total": 缓存中的总数量}。
    """
    out = Path(output).resolve()
    report = out / "report.csv"
    if not report.exists():
        raise FileNotFoundError(f"找不到 {report}")
    log = log or (lambda line: None)
    progress = progress or (lambda done, total: None)

    rows = list(csv.DictReader(open(report, encoding="utf-8-sig")))
    cache_path = out / "aesthetics.json"
    cache = {}
    if cache_path.exists() and not force:
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except ValueError:
            cache = {}

    todo = []
    for r in rows:
        path = r.get("路径") or ""
        if not path:
            continue
        key = hashlib.md5(path.encode("utf-8")).hexdigest()[:16] + ".jpg"
        tp = out / "thumbs" / key
        if not tp.exists():
            continue
        if not force and path in cache:
            continue
        todo.append((path, tp))
    if limit:
        todo = todo[:limit]

    total = len(todo)
    progress(0, total)
    log(f"待打分 {total} 张")
    if not todo:
        log("全部已打分，无需运行")
        progress(0, 0)
        return {"new": 0, "total": len(cache)}

    root = model_dir(root)
    weights = root / "clip-vit-large-patch14"
    head_path = root / "aesthetic_head.pth"
    if not weights.is_dir() or not head_path.is_file():
        raise FileNotFoundError(
            f"模型文件不完整：需要 {weights} 和 {head_path}")
    try:
        import torch
        from PIL import Image
        from transformers import CLIPModel, CLIPProcessor
    except ImportError as e:
        raise RuntimeError(
            f"缺少可选模型依赖（{e}）。请先安装 requirements-models.txt") from e

    log("加载 CLIP-L/14…")
    model = CLIPModel.from_pretrained(str(weights))
    proc = CLIPProcessor.from_pretrained(str(weights))
    model.eval()

    head = _build_head(torch)
    state = torch.load(str(head_path), map_location="cpu")
    head.load_state_dict(state)
    head.eval()

    newly = 0
    t0 = time.time()
    for start in range(0, total, batch):
        chunk = todo[start:start + batch]
        imgs = []
        for _, tp in chunk:
            try:
                imgs.append(Image.open(tp).convert("RGB"))
            except Exception:
                imgs.append(None)
        valid = [(i, im) for i, im in enumerate(imgs) if im is not None]
        if valid:
            batch_imgs = [im for _, im in valid]
            with torch.no_grad():
                inputs = proc(images=batch_imgs, return_tensors="pt")
                feats = model.get_image_features(**inputs)
                if hasattr(feats, "pooler_output"):
                    feats = feats.pooler_output
                feats = feats / feats.norm(dim=-1, keepdim=True)
                scores = head(feats).squeeze(-1).tolist()
            for (idx, _), score in zip(valid, scores):
                path = chunk[idx][0]
                if path not in cache:
                    newly += 1
                cache[path] = round(float(score), 3)

        done = min(start + len(chunk), total)
        if start % (batch * 8) == 0 or done == total:
            log(f"{done}/{total}  {time.time() - t0:.0f}s")
        progress(done, total)
        cache_path.write_text(json.dumps(cache, ensure_ascii=False),
                              encoding="utf-8")

    vals = sorted(cache.values())
    n = len(vals)
    if n:
        def q(p):
            return vals[min(n - 1, int(p * n))]
        log(f"完成 {n} 张：min={vals[0]:.2f} p10={q(.1):.2f} "
            f"median={q(.5):.2f} p90={q(.9):.2f} max={vals[-1]:.2f}")
    log(f"输出 {cache_path}")
    return {"new": newly, "total": len(cache)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("output")
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--model-dir", default=None,
                    help="模型根目录（默认 PHOTO_MODELS_DIR 或 ~/.cache/cullbench）")
    ap.add_argument("--progress-json", action="store_true",
                    help="输出机器可读的进度行，供桌面版解析")
    args = ap.parse_args()

    def log(line):
        print(line, flush=True)

    def progress(done, total):
        if args.progress_json:
            print(f"@@PROGRESS {done} {total}", flush=True)

    result = score_output(args.output, batch=args.batch, limit=args.limit,
                          force=args.force, root=args.model_dir,
                          progress=progress, log=log)
    if args.progress_json:
        print(f"@@DONE {result['new']} {result['total']}", flush=True)


if __name__ == "__main__":
    main()
