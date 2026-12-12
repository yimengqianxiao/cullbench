#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
选片台分析引擎 — 通用相机 RAW / JPEG / HEIF 预览提取与锐度、曝光评估。

支持主流厂商 RAW：Sony ARW/SR2、Canon CR2/CR3/CRW、Nikon NEF/NRW、
Fujifilm RAF、Olympus ORF、Panasonic RW2、Pentax PEF、Samsung SRW、
Leica RWL、Hasselblad 3FR、Sigma X3F、通用 DNG，以及 JPEG、TIFF、
iPhone/Android 的 HEIC。

用法:
    python cull.py "D:\Photos\2026-12-12" -r
    python cull.py "D:\Photos\2026-12-12" -r --ext arw,dng
    python cull.py "D:\Photos\2026-12-12" -r --limit 20

指标说明:
    锐度 = 拉普拉斯方差（缩放到 1600px 长边后计算），场次内相对比较，
           主要用来在一组照片里找虚焦/手抖的废片。
    高光 / 暗部 = 预览图中接近纯白 / 纯黑的像素百分比。
"""

import argparse
import contextlib
import csv
import hashlib
import io
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

try:
    import exifread
except ImportError:
    exifread = None

try:
    import rawpy
except ImportError:
    rawpy = None

if sys.stdout is not None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if sys.stderr is not None:
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# 常见相机 RAW 扩展名（LibRaw 支持的范围，由 rawpy 兜底解码）
RAW_EXTS = {
    ".3fr", ".arw", ".cap", ".cr2", ".cr3", ".crw", ".dcr", ".dcs", ".dng",
    ".drf", ".eip", ".erf", ".fff", ".iiq", ".k25", ".kdc", ".mdc", ".mef",
    ".mos", ".mrw", ".nef", ".nrw", ".orf", ".pef", ".raf", ".raw", ".rw2",
    ".rwl", ".rwz", ".sr2", ".srf", ".srw", ".x3f",
}
JPEG_EXTS = {".jpg", ".jpeg", ".jpe"}
TIFF_EXTS = {".tif", ".tiff"}
HEIF_EXTS = {".hif", ".heic", ".heif"}


def default_out_root():
    """输出根目录：优先 PHOTO_OUT_DIR，否则 ~/Pictures/SelectionDesk。"""
    env = os.environ.get("PHOTO_OUT_DIR")
    if env:
        return Path(env)
    return Path.home() / "Pictures" / "SelectionDesk"


def default_model_root():
    """可选模型的根目录：优先 PHOTO_MODELS_DIR，否则 ~/.cache/cullbench。"""
    env = os.environ.get("PHOTO_MODELS_DIR")
    if env:
        return Path(env)
    return Path.home() / ".cache" / "cullbench"


ALL_EXTS = RAW_EXTS | JPEG_EXTS | TIFF_EXTS | HEIF_EXTS

PREVIEW_READ = 6 * 1024 * 1024  # 内嵌全尺寸预览通常在文件前几 MB
PREVIEW_AREA = (400_000, 5_000_000)  # DNG 预览面积范围，避开主图和缩略图


# ---------------------------------------------------------------- EXIF

def _num(v):
    """把 exifread 的 Ratio 字符串 / rawpy 数值转 float，失败返回 None。"""
    if v is None:
        return None
    s = str(v).strip()
    try:
        if "/" in s:
            n, d = s.split("/", 1)
            return float(n) / float(d)
        return float(s)
    except (ValueError, ZeroDivisionError):
        return None


def _fmt_exposure(v):
    if v is None:
        return None
    if isinstance(v, str):
        return v
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    if v <= 0:
        return None
    if v < 1:
        return f"1/{round(1 / v)}"
    return f"{v:g}"


def read_exif(path):
    """用 exifread 读 TIFF 系 RAW / JPEG 的 EXIF；失败返回空字段表。"""
    tags = {}
    if exifread is not None:
        try:
            # exifread 遇到 CR3 等不支持的格式会往 stderr 打 "File format not
            # recognized."，这里吞掉，避免污染命令行/日志。
            with open(path, "rb") as f, \
                    contextlib.redirect_stderr(io.StringIO()):
                tags = exifread.process_file(f, details=False)
        except Exception:
            tags = {}

    def g(*keys):
        for k in keys:
            if k in tags:
                return str(tags[k]).strip()
        return None

    info = {
        "datetime": None,
        "model": g("Image Model", "Image ModelName"),
        "make": g("Image Make"),
        "lens": g("EXIF LensModel", "EXIF LensID", "MakerNote LensModel"),
        "focal": _num(g("EXIF FocalLength")),
        "fnum": _num(g("EXIF FNumber")),
        "exposure": g("EXIF ExposureTime"),
        "iso": _num(g("EXIF ISOSpeedRatings", "EXIF PhotographicSensitivity")),
        "bias": _num(g("EXIF ExposureBiasValue")),
        "orientation": _num(g("Image Orientation")) or 1,
    }

    raw_dt = g("EXIF DateTimeOriginal", "Image DateTime")
    if raw_dt:
        try:
            info["datetime"] = datetime.strptime(raw_dt, "%Y:%m:%d %H:%M:%S")
        except ValueError:
            pass
    return info


def read_raw_meta(path):
    """用 rawpy(LibRaw) 读所有 RAW 的通用元数据；CR3 等 exifread 不支持的格式靠它。"""
    if rawpy is None:
        return {}
    try:
        with rawpy.imread(str(path)) as raw:
            o = raw.other
            lens = ""
            try:
                lens = raw.lens.model or ""
            except Exception:
                pass
            dt = o.timestamp
            if not isinstance(dt, datetime):
                dt = None
            return {
                "datetime": dt,
                "lens": lens or None,
                "focal": float(o.focal_length) if o.focal_length else None,
                "fnum": float(o.aperture) if o.aperture else None,
                "exposure": _fmt_exposure(o.shutter_speed),
                "iso": float(o.iso_speed) if o.iso_speed else None,
                "bias": None,
                "orientation": 1,
                "flip": int(raw.sizes.flip),
            }
    except Exception:
        return {}


def _merge_exif(base, extra):
    """extra 只补齐 base 里缺的字段，不覆盖更可靠的 exifread 值。"""
    for k, v in extra.items():
        if v in (None, "") or k == "flip":
            continue
        if not base.get(k):
            base[k] = v
    if "flip" in extra:
        base.setdefault("flip", extra["flip"])
    return base


def read_exif_pil(img):
    """HEIF 没有 exifread 支持，从 PIL 的 EXIF 里取同样的字段。"""
    try:
        ex = img.getexif()
        sub = ex.get_ifd(0x8769)
    except Exception:
        return {}

    def g(tag):
        v = sub.get(tag)
        return v if v is not None else ex.get(tag)

    raw_dt = g(36867) or ex.get(306)
    dt = None
    if raw_dt:
        try:
            dt = datetime.strptime(str(raw_dt), "%Y:%m:%d %H:%M:%S")
        except ValueError:
            pass

    orient = g(274)
    bias = g(37380)
    return {
        "datetime": dt,
        "model": ex.get(272),
        "make": ex.get(271),
        "lens": g(42036) or g(42035),
        "focal": _num(g(37386)),
        "fnum": _num(g(33437)),
        "exposure": _fmt_exposure(g(33434)),
        "iso": _num(g(34855)),
        "bias": _num(bias) if bias is not None else None,
        "orientation": int(orient) if orient else 1,
    }


# ---------------------------------------------------------- 预览图提取

def _largest_jpeg(data):
    """在字节流里找面积最大的内嵌 JPEG，返回字节。"""
    best = None
    best_area = 0
    i = 0
    while True:
        s = data.find(b"\xff\xd8\xff", i)
        if s < 0:
            break
        e = data.find(b"\xff\xd9", s)
        if e < 0:
            break
        if e + 2 - s > 20_000:
            try:
                probe = Image.open(io.BytesIO(data[s:e + 2]))
                area = probe.size[0] * probe.size[1]
                if area > best_area:
                    best_area = area
                    best = data[s:e + 2]
            except Exception:
                pass
        i = e + 2
    return best


def extract_preview_image(path):
    """读文件头部找内嵌预览；找不到再整读兜底。返回 PIL Image。"""
    with open(path, "rb") as f:
        head = f.read(PREVIEW_READ)
    blob = _largest_jpeg(head)
    if blob is None and path.stat().st_size > PREVIEW_READ:
        blob = _largest_jpeg(path.read_bytes())
    if blob is None:
        return None
    img = Image.open(io.BytesIO(blob))
    img.load()
    return img


def _tag_ints(tag):
    v = tag.values
    return [int(x) for x in (v if isinstance(v, list) else [v])]


def dng_preview(path):
    """从 DNG 的 SubIFD 里拼出中等尺寸预览（约 1900px），只读需要的块。"""
    if exifread is None:
        return None
    try:
        with open(path, "rb") as f:
            tags = exifread.process_file(f, details=True)
    except Exception:
        return None

    indices = []
    i = 0
    while f"EXIF SubIFD{i} ImageWidth" in tags:
        indices.append(i)
        i += 1

    # 优先用标准 JPEG 预览（Photometric=YCbCr/RGB）。
    # DNG 的 Lossy JPEG 分块（34892）颜色变换非标准，PIL 直接解会偏色，
    # 只在没有标准预览时才退而求其次。
    best = None  # (area, ifd_index, W, H, tiled)
    for allow_lossy in (False, True):
        for i in indices:
            pre = f"EXIF SubIFD{i} "
            try:
                W = _tag_ints(tags[pre + "ImageWidth"])[0]
                H = _tag_ints(tags[pre + "ImageLength"])[0]
            except Exception:
                continue
            area = W * H
            comp = str(tags.get(pre + "Compression", ""))
            photo = str(tags.get(pre + "PhotometricInterpretation", ""))
            if allow_lossy:
                looks_jpeg = ("JPEG" in comp) or (comp == "34892")
            else:
                looks_jpeg = (comp in ("JPEG", "7")) and photo != "34892"
            if (looks_jpeg and PREVIEW_AREA[0] <= area <= PREVIEW_AREA[1]
                    and (best is None or area > best[0])):
                tiled = pre + "TileOffsets" in tags
                best = (area, i, W, H, tiled)
        if best is not None:
            break

    if best is None:
        return None

    _, i, W, H, tiled = best
    pre = f"EXIF SubIFD{i} "
    try:
        with open(path, "rb") as f:
            if tiled:
                tw = _tag_ints(tags[pre + "TileWidth"])[0]
                th = _tag_ints(tags[pre + "TileLength"])[0]
                offs = _tag_ints(tags[pre + "TileOffsets"])
                cnts = _tag_ints(tags[pre + "TileByteCounts"])
                cols = (W + tw - 1) // tw
                rows = (H + th - 1) // th
                need = cols * rows
                canvas = Image.new("RGB", (cols * tw, rows * th))
                for idx, (o, c) in enumerate(zip(offs[:need], cnts[:need])):
                    f.seek(o)
                    tile = Image.open(io.BytesIO(f.read(c)))
                    tile.load()
                    canvas.paste(tile.convert("RGB"),
                                 ((idx % cols) * tw, (idx // cols) * th))
                return canvas.crop((0, 0, W, H))
            else:
                offs = _tag_ints(tags[pre + "StripOffsets"])
                cnts = _tag_ints(tags[pre + "StripByteCounts"])
                buf = b""
                for o, c in zip(offs, cnts):
                    f.seek(o)
                    buf += f.read(c)
                img = Image.open(io.BytesIO(buf))
                img.load()
                return img
    except Exception:
        return None


_heif_ready = False


def _ensure_heif():
    global _heif_ready
    if not _heif_ready:
        try:
            from pillow_heif import register_heif_opener
            register_heif_opener()
        except ImportError:
            pass
        _heif_ready = True


# LibRaw 的 sizes.flip 与 Exif Orientation 编码一致：3=180°，5=90°CCW，6=90°CW
def _flip_orientation(flip):
    return {0: 1, 3: 3, 5: 8, 6: 6}.get(int(flip or 0), 1)


def raw_preview(path, meta=None):
    """用 rawpy 取预览：内嵌缩略图优先，没有就半尺寸解拜耳。

    返回的图片已经按方向摆正（内嵌图按 EXIF/翻转标记，解拜耳由 LibRaw 处理）。
    """
    if rawpy is None:
        return None
    meta = meta or read_raw_meta(path)
    try:
        with rawpy.imread(str(path)) as raw:
            try:
                thumb = raw.extract_thumb()
            except Exception:
                thumb = None
            small = None
            if thumb is not None:
                if thumb.format == rawpy.ThumbFormat.JPEG:
                    img = Image.open(io.BytesIO(thumb.data))
                    img.load()
                else:
                    img = Image.fromarray(thumb.data)
                orient = orientation_of(
                    img, _flip_orientation(meta.get("flip")))
                # 早期机型的内嵌缩略图可能只有一两百像素（例如 Olympus
                # C5050 的 160×120），拿来判断锐度没有意义，改走解拜耳。
                if max(img.size) >= 1000:
                    return apply_orientation(img, orient)
                small = apply_orientation(img, orient)

            # 没有内嵌缩略图（部分手机 DNG / 软件导出的 DNG）才解拜耳。
            # half_size 已够判断锐度，速度约为全尺寸的 1/4。
            try:
                arr = raw.postprocess(half_size=True, use_camera_wb=True,
                                      no_auto_bright=False)
                return Image.fromarray(arr)
            except Exception:
                return small  # 文件损坏/截断时退回小缩略图
    except Exception:
        return None


def orientation_of(img, fallback):
    try:
        o = img.getexif().get(274)
        if o:
            return int(o)
    except Exception:
        pass
    return int(fallback or 1)


def apply_orientation(img, orientation):
    if orientation == 3:
        return img.rotate(180, expand=True)
    if orientation == 6:
        return img.rotate(90, expand=True)
    if orientation == 8:
        return img.rotate(-90, expand=True)
    return img


def load_photo(path):
    """读取一张照片的预览（已摆正）和 EXIF；返回 (PIL Image | None, dict)。"""
    path = Path(path)
    ext = path.suffix.lower()

    if ext in HEIF_EXTS:
        _ensure_heif()
        img = Image.open(path)
        img.load()
        exif = read_exif_pil(img)
        return apply_orientation(
            img, orientation_of(img, exif.get("orientation", 1))), exif

    if ext in JPEG_EXTS or ext in TIFF_EXTS:
        img = Image.open(path)
        img.load()
        exif = read_exif(path) or {}
        return apply_orientation(
            img, orientation_of(img, exif.get("orientation", 1))), exif

    # ---- RAW ----
    exif = read_exif(path) or {}
    meta = read_raw_meta(path)
    _merge_exif(exif, meta)

    img = None
    if ext == ".dng":
        # DNG 的自定义 SubIFD 预览分辨率最高（约 1900px），优先。
        img = dng_preview(path)
        if img is not None:
            img = apply_orientation(
                img, _flip_orientation(meta.get("flip")))
    if img is None:
        img = raw_preview(path, meta)
    if img is None:
        img = extract_preview_image(path)
        if img is not None:
            img = apply_orientation(
                img, orientation_of(img, exif.get("orientation", 1)))
    return img, exif


# ------------------------------------------------------------ 指标计算

def analyze(img):
    rgb = img.convert("RGB")
    w, h = rgb.size
    scale = 1600.0 / max(w, h)
    if scale < 1:
        rgb = rgb.resize((max(1, round(w * scale)), max(1, round(h * scale))),
                         Image.LANCZOS)

    a = np.asarray(rgb, dtype=np.float32)
    gray = a[..., 0] * 0.299 + a[..., 1] * 0.587 + a[..., 2] * 0.114

    lap = ndimage.laplace(gray)
    sharp = float(lap.var())

    gx, gy = np.gradient(gray)
    ten = float((gx * gx + gy * gy).mean())

    # 结构张量：动态模糊有方向性，虚焦各向同性
    sx = ndimage.sobel(gray, axis=1)
    sy = ndimage.sobel(gray, axis=0)
    jxx = float((sx * sx).mean())
    jyy = float((sy * sy).mean())
    jxy = float((sx * sy).mean())
    tr = jxx + jyy
    det = jxx * jyy - jxy * jxy
    disc = float(np.sqrt(max(0.0, tr * tr / 4.0 - det)))
    l1 = tr / 2.0 + disc
    l2 = tr / 2.0 - disc
    aniso = float((l1 - l2) / (l1 + l2 + 1e-9))
    contrast = float(gray.std())

    H, W = gray.shape
    cy0, cy1 = int(H * 0.2), int(H * 0.8)
    cx0, cx1 = int(W * 0.2), int(W * 0.8)
    center = ndimage.laplace(gray[cy0:cy1, cx0:cx1])
    sharp_center = float(center.var())

    hi = float((a.max(axis=2) >= 253).mean() * 100)
    lo = float((a.max(axis=2) <= 5).mean() * 100)
    mean = float(gray.mean())

    return {
        "sharp": sharp,
        "ten": ten,
        "sharp_center": sharp_center,
        "hi": hi,
        "lo": lo,
        "mean": mean,
        "aniso": aniso,
        "contrast": contrast,
    }


def thumb_key(path):
    return hashlib.md5(str(path).encode("utf-8")).hexdigest()[:16] + ".jpg"


def make_thumb(img, width=480, quality=85):
    w, h = img.size
    scale = width / w
    t = img.resize((width, max(1, round(h * scale))), Image.LANCZOS)
    buf = io.BytesIO()
    t.save(buf, "JPEG", quality=quality, optimize=True)
    return buf.getvalue()


# -------------------------------------------------------------- 主流程

def normalize_exts(exts):
    """把 'arw,dng' / {'arw'} / None 规范成 {'.arw', '.dng'}。"""
    if exts is None or exts == "all" or exts == ["all"]:
        return set(ALL_EXTS)
    if isinstance(exts, str):
        exts = exts.split(",")
    out = set()
    for e in exts:
        e = str(e).strip().lower()
        if not e or e == "all":
            continue
        out.add(e if e.startswith(".") else "." + e)
    return out or set(ALL_EXTS)


def collect(folder, recursive, exts):
    files = []
    it = folder.rglob("*") if recursive else folder.glob("*")
    for p in it:
        if not p.is_file():
            continue
        if p.name.startswith(".") or p.name.startswith("._"):
            continue  # 跳过隐藏文件和 macOS 的 AppleDouble 资源文件
        if p.suffix.lower() in exts:
            files.append(p)
    return sorted(files, key=lambda p: str(p).lower())


def fmt_setting(exif):
    parts = []
    if exif.get("focal"):
        parts.append(f"{exif['focal']:g}mm")
    if exif.get("fnum"):
        parts.append(f"f/{exif['fnum']:g}")
    if exif.get("exposure"):
        parts.append(f"{exif['exposure']}s")
    if exif.get("iso"):
        parts.append(f"ISO {exif['iso']:g}")
    if exif.get("bias"):
        parts.append(f"{exif['bias']:+g}EV")
    return " · ".join(parts)


def evaluate(records, session_gap=30):
    """按场次分组并在组内评级；就地写入 session/ratio/pct/level/flags。"""
    # 锐度受场景纹理影响很大（纯天空、烟花、夜景），跨场景直接比毫无意义，
    # 所以先按拍摄时间间隔切场次，只在同一场次内比较。
    def dt_key(r):
        return (r["exif"].get("datetime") or datetime(1900, 1, 1),
                str(r["file"]).lower())

    records.sort(key=dt_key)

    gap = timedelta(minutes=session_gap)
    sessions = []
    cur = []
    prev = None
    for r in records:
        dt = r["exif"].get("datetime")
        parent = r["file"].parent
        kind = r["file"].suffix.lower()
        if cur and (dt is None or prev is None or prev[0] is None
                    or parent != prev[1] or kind != prev[2]
                    or (dt - prev[0]) > gap):
            sessions.append(cur)
            cur = []
        cur.append(r)
        prev = (dt, parent, kind)
    if cur:
        sessions.append(cur)

    for si, sess in enumerate(sessions, 1):
        vals = np.array([r["sharp"] for r in sess], dtype=float)
        sess_med = float(np.median(vals)) if len(vals) else 1.0
        order = np.argsort(vals)
        for rank, idx in enumerate(order):
            r = sess[idx]
            r["session"] = si
            r["ratio"] = r["sharp"] / sess_med if sess_med > 0 else 1.0
            r["pct"] = (float(rank / max(1, len(vals) - 1) * 100)
                        if len(vals) > 1 else 100.0)

        dts = [r["exif"]["datetime"] for r in sess if r["exif"].get("datetime")]
        if dts:
            label = (f"{min(dts):%m-%d %H:%M}–{max(dts):%H:%M}"
                     if len(dts) > 1 else f"{dts[0]:%m-%d %H:%M}")
        else:
            label = sess[0]["file"].parent.name
        for r in sess:
            r["session_label"] = label

    for r in records:
        ratio = r["ratio"]
        if ratio < 0.40:
            r["level"] = "bad"
            r["flags"] = ["场次最软"]
        elif ratio < 0.65:
            r["level"] = "warn"
            r["flags"] = ["偏软"]
        else:
            r["level"] = "ok"
            r["flags"] = []

        center_ratio = (r["sharp_center"] / r["sharp"]) if r["sharp"] > 0 else 0.0
        if ratio < 0.65:
            if r["aniso"] >= 0.50:
                r["flags"].append("疑似动态模糊")
            elif (r["aniso"] <= 0.20 and r["mean"] >= 60
                  and r["contrast"] >= 18 and center_ratio < 1.8):
                r["flags"].append("疑似虚焦")

        if r["hi"] > 3:
            r["flags"].append("高光溢出")
            if r["level"] == "ok":
                r["level"] = "warn"
        elif r["hi"] > 1:
            r["flags"].append("高光偏多")
        if r["lo"] > 3:
            r["flags"].append("暗部死黑")
            if r["level"] == "ok":
                r["level"] = "warn"
        if r["mean"] < 40:
            r["flags"].append("整体偏暗")
        elif r["mean"] > 210:
            r["flags"].append("整体偏亮")
    return sessions


def write_report(records, out_dir):
    csv_path = Path(out_dir) / "report.csv"
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["文件", "路径", "拍摄时间", "场次", "镜头", "焦距mm", "光圈",
                    "快门", "ISO", "锐度", "组内百分位", "相对组内中位数",
                    "中心锐度", "方向性", "对比度", "中心占比",
                    "高光%", "暗部%", "平均亮度", "评级", "标记"])
        for r in records:
            e = r["exif"]
            w.writerow([
                r["name"],
                str(r["file"]),
                e.get("datetime").strftime("%Y-%m-%d %H:%M:%S")
                if e.get("datetime") else "",
                r.get("session_label", ""),
                e.get("lens") or "",
                f"{e['focal']:g}" if e.get("focal") else "",
                f"{e['fnum']:g}" if e.get("fnum") else "",
                e.get("exposure") or "",
                f"{e['iso']:g}" if e.get("iso") else "",
                f"{r['sharp']:.1f}", f"{r['pct']:.0f}", f"{r['ratio']:.2f}",
                f"{r['sharp_center']:.1f}",
                f"{r['aniso']:.3f}", f"{r['contrast']:.1f}",
                f"{(r['sharp_center'] / r['sharp']) if r['sharp'] > 0 else 0:.2f}",
                f"{r['hi']:.1f}", f"{r['lo']:.1f}", f"{r['mean']:.0f}",
                r["level"], " ".join(r["flags"]),
            ])
    return csv_path


def scan(folder, exts=None, recursive=True, session_gap=30, limit=0,
         out_dir=None, progress=None, should_cancel=None):
    """扫描一个目录并写 report.csv + thumbs。

    progress(i, total, name, detail)：detail 是 "ok" / 跳过原因字符串。
    should_cancel() 返回 True 时尽快停止。
    返回 dict：out_dir / records / skipped / sessions / cancelled。
    """
    folder = Path(folder).resolve()
    if not folder.is_dir():
        raise ValueError(f"目录不存在: {folder}")

    exts = normalize_exts(exts)
    files = collect(folder, recursive, exts)
    if limit and limit > 0:
        files = files[:limit]
    if not files:
        raise ValueError(f"{folder} 下没有可处理的照片")

    if out_dir is None:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_dir = default_out_root() / f"{folder.name}_{stamp}"
    out_dir = Path(out_dir)
    thumbs_dir = out_dir / "thumbs"
    thumbs_dir.mkdir(parents=True, exist_ok=True)

    records, skipped = [], []
    cancelled = False
    total = len(files)

    for idx, p in enumerate(files, 1):
        if should_cancel is not None and should_cancel():
            cancelled = True
            break
        detail = "ok"
        try:
            img, exif = load_photo(p)
            if img is None:
                detail = "找不到可用的预览"
                skipped.append((p, detail))
                if progress:
                    progress(idx, total, p.name, detail)
                continue

            m = analyze(img)
            thumb = make_thumb(img)
            thumb_name = thumb_key(p)
            (thumbs_dir / thumb_name).write_bytes(thumb)

            records.append({
                "file": p,
                "name": p.name,
                "thumb": thumb_name,
                "exif": exif,
                **m,
            })
            if progress:
                progress(idx, total, p.name, {
                    "sharp": m["sharp"], "hi": m["hi"], "lo": m["lo"],
                })
        except Exception as e:  # 单张失败不中断整批
            detail = str(e)
            skipped.append((p, detail))
            if progress:
                progress(idx, total, p.name, detail)

    if not records:
        return {
            "out_dir": out_dir, "records": [], "skipped": skipped,
            "sessions": [], "cancelled": cancelled,
            "error": "没有可分析的文件",
        }

    sessions = evaluate(records, session_gap)
    write_report(records, out_dir)
    return {
        "out_dir": out_dir, "records": records, "skipped": skipped,
        "sessions": sessions, "cancelled": cancelled,
    }


def main():
    ap = argparse.ArgumentParser(description="选片台命令行分析")
    ap.add_argument("folder", nargs="?", default=".", help="照片目录")
    ap.add_argument("-r", "--recursive", action="store_true", help="包含子目录")
    ap.add_argument("-o", "--out", default=None, help="输出目录")
    ap.add_argument("--ext", default="all",
                    help="扩展名，逗号分隔，默认 all（支持 JPEG/HEIF/各厂 RAW）")
    ap.add_argument("--session-gap", type=int, default=30,
                    help="间隔超过多少分钟算新场次，默认 30")
    ap.add_argument("--limit", type=int, default=0,
                    help="只处理排序后的前 N 个文件（抽样测试用）")
    args = ap.parse_args()

    folder = Path(args.folder).resolve()
    if not folder.is_dir():
        sys.exit(f"目录不存在: {folder}")

    exts = normalize_exts(args.ext)
    print(f"扫描: {folder}")
    print(f"格式: {', '.join(sorted(exts))}")
    print()

    last = {"i": 0}

    def prog(i, total, name, detail):
        last["i"] = i
        if isinstance(detail, dict):
            print(f"[{i}/{total}] {name}  锐度 {detail['sharp']:6.1f}  "
                  f"高光 {detail['hi']:4.1f}%  暗部 {detail['lo']:4.1f}%")
        else:
            print(f"[{i}/{total}] {detail} {name}")

    result = scan(folder, exts=exts, recursive=args.recursive,
                  session_gap=args.session_gap, limit=args.limit,
                  out_dir=args.out, progress=prog)
    if result.get("error"):
        sys.exit(result["error"])

    total = len(result["records"])
    bad = sum(1 for r in result["records"] if r["level"] == "bad")
    warn = sum(1 for r in result["records"] if r["level"] == "warn")
    ok = total - bad - warn
    print()
    print("=" * 56)
    print(f"共 {total} 张 | {len(result['sessions'])} 个场次 | 正常 {ok} | "
          f"留意 {warn} | 可疑 {bad}")
    for si, sess in enumerate(result["sessions"], 1):
        best = max(sess, key=lambda r: r["sharp"])
        worst = min(sess, key=lambda r: r["sharp"])
        print(f"  场次 {si} {sess[0].get('session_label', '')}: {len(sess)} 张 | "
              f"最清晰 {best['name']} ({best['sharp']:.0f}) | "
              f"最软 {worst['name']} ({worst['sharp']:.0f})")
    print(f"明细表: {result['out_dir'] / 'report.csv'}")
    if result["skipped"]:
        print(f"跳过 {len(result['skipped'])} 个文件")
    print("=" * 56)


if __name__ == "__main__":
    main()
