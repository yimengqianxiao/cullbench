#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查可选的 CLIP / 审美模型是否就位，缺失时打印下载命令。

本脚本 **不会自动下载任何东西**，也不会把权重放进仓库。
模型只是主题分类和审美分的可选增强；不装也能正常选片。

用法:
    python setup_models.py
    PHOTO_MODELS_DIR=/path/to/models python setup_models.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cull  # noqa: E402

HEAD_NAME = "aesthetic_head.pth"
HEAD_URL = (
    "https://raw.githubusercontent.com/christophschuhmann/"
    "improved-aesthetic-predictor/main/sac+logos+ava1-l14-linearMSE.pth"
)
PROXY_HEAD_URL = "https://gh-proxy.com/" + HEAD_URL

ITEMS = [
    ("clip-vit-base-patch32/config.json", "openai/clip-vit-base-patch32",
     "主题分类 → themes.json"),
    ("clip-vit-large-patch14/config.json", "openai/clip-vit-large-patch14",
     "审美分 → aesthetics.json"),
    (HEAD_NAME, None, "LAION 审美头（约 3.5 MB）"),
]


def main():
    root = cull.default_model_root()
    print(f"模型目录：{root}")
    print("（可用环境变量 PHOTO_MODELS_DIR 指向别处）\n")

    missing = []
    for rel, repo, label in ITEMS:
        p = root / rel
        if p.exists():
            print(f"  [ok]   {p}  — {label}")
        else:
            print(f"  [缺失] {p}  — {label}")
            missing.append((rel, repo, label))

    if not missing:
        print("\n全部就位，可以运行 classify_themes.py / aesthetic.py。")
        return 0

    print("\n缺少 %d 项。全部权重约 2.2 GB，不随仓库分发。" % len(missing))
    print("下载后保持上面的目录结构即可，不需要改代码。\n")
    print("国内网络建议先设置 HuggingFace 镜像：")
    print("  Linux/macOS:  export HF_ENDPOINT=https://hf-mirror.com")
    print("  Windows cmd:  set HF_ENDPOINT=https://hf-mirror.com")
    print("  Windows PS :  $env:HF_ENDPOINT = \"https://hf-mirror.com\"\n")
    print("需要 huggingface_hub：pip install -U huggingface_hub")
    print("新版也提供等价的 `hf download`；Windows PowerShell 请写 `curl.exe -L`。\n")

    for rel, repo, label in missing:
        dest = root / Path(rel).parent
        print(f"# {label}")
        if repo:
            print(f"huggingface-cli download {repo} --local-dir \"{dest}\"")
        else:
            print(f"curl -L \"{PROXY_HEAD_URL}\" -o \"{root / HEAD_NAME}\"")
            print(f"# 直连 GitHub 时把 URL 换成：{HEAD_URL}")
        print()

    print("下载完再跑一次 `python setup_models.py` 确认。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
