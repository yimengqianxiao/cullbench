"""三个合成图测试：只依赖 Pillow / numpy / scipy，不需要相机文件或模型。"""

from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage

import cull


def _texture(size=(800, 1200), seed=7):
    """高频合成纹理，模拟“清晰且有细节”的画面。"""
    rng = np.random.default_rng(seed)
    return Image.fromarray(rng.integers(0, 256, (*size, 3), dtype=np.uint8))


def test_sharpness_ranks_clear_above_blurred():
    sharp = _texture()
    blurred = sharp.filter(ImageFilter.GaussianBlur(3))
    assert cull.analyze(sharp)["sharp"] > 10 * cull.analyze(blurred)["sharp"]


def test_horizontal_motion_blur_is_anisotropic():
    arr = np.asarray(_texture(), dtype=np.float32)
    smeared = ndimage.uniform_filter1d(arr, size=40, axis=1)
    img = Image.fromarray(np.clip(smeared, 0, 255).astype(np.uint8))
    assert cull.analyze(img)["aniso"] >= 0.5


def test_overexposed_image_is_flagged():
    arr = np.full((800, 1200, 3), 128, dtype=np.uint8)
    arr[:80] = 255  # 顶部 10% 纯白
    img = Image.fromarray(arr)
    m = cull.analyze(img)
    assert m["hi"] > 3

    rec = {"file": Path("overexposed.jpg"), "exif": {"datetime": None}, **m}
    cull.evaluate([rec])
    assert "高光溢出" in rec["flags"]
