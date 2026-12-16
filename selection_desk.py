#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CullBench — standalone desktop app (PySide6), no browser required.

UI is bilingual (English / 简体中文). The language follows the system locale by
default, can be switched live from the status bar, and can be forced with
`--lang en` / `--lang zh` or the CULLBENCH_LANG environment variable.

- Native window + system folder picker
- Scans RAW / JPEG / HEIF from any camera brand, extracts previews, scores
  sharpness and exposure
- Keep / reject, duplicate detection, batch move to system trash (never a
  permanent delete)
- No rename feature by design
"""

import csv
import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (QAbstractListModel, QEvent, QItemSelection,
                            QItemSelectionModel, QLocale, QModelIndex, QPoint,
                            QRectF, QSettings,
                            QSize, Qt, QThread, QTimer, Signal)
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QIcon, QImage,
                           QKeySequence, QPainter, QPen, QPixmap, QPixmapCache,
                           QShortcut)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup,
                               QCheckBox, QComboBox, QDialog, QFileDialog,
                               QHBoxLayout, QLabel, QLineEdit, QListView,
                               QMainWindow, QMessageBox, QProgressBar,
                               QPushButton, QSpinBox, QStyle,
                               QStyledItemDelegate, QVBoxLayout, QWidget)

BASE = Path(__file__).resolve().parent
if getattr(sys, "frozen", False):
    BASE = Path(sys.executable).resolve().parent

APP_NAME = "CullBench"
CACHE_V = "3"

sys.path.insert(0, str(BASE))
import cull  # noqa: E402
import i18n  # noqa: E402


def ui_font(size, weight=QFont.Normal):
    """Language-aware UI font. QFont falls back through the family list."""
    if i18n.LANG == "zh":
        families = ["Microsoft YaHei UI", "Segoe UI", "PingFang SC",
                    "Noto Sans CJK SC", "sans-serif"]
    else:
        families = ["Segoe UI", "Microsoft YaHei UI", "Helvetica Neue",
                    "Arial", "sans-serif"]
    f = QFont()
    f.setFamilies(families)
    f.setPointSize(size)
    f.setWeight(weight)
    return f


OUT_ROOT = cull.default_out_root()

# ---------------------------------------------------------------- 日志

def _log_dir():
    if getattr(sys, "frozen", False):
        d = Path(os.environ.get("LOCALAPPDATA",
                                str(Path.home()))) / "SelectionDesk"
    else:
        d = BASE
    d.mkdir(parents=True, exist_ok=True)
    return d


logging.basicConfig(
    filename=str(_log_dir() / "SelectionDesk.log"), level=logging.INFO,
    encoding="utf-8", format="%(asctime)s %(levelname)s %(message)s")


def _excepthook(etype, v, tb):
    text = "".join(traceback.format_exception(etype, v, tb))
    logging.error("unhandled: %s", text)
    try:
        QMessageBox.critical(None, i18n.t("app_name"),
                             i18n.t("crash", v=v))
    except Exception:
        pass


sys.excepthook = _excepthook


# ------------------------------------------------------------ 数据函数

def _num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def load_results(outdir):
    csv_path = Path(outdir) / "report.csv"
    if not csv_path.exists():
        return None
    rows = []
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            path = row.get("路径") or ""
            name = row.get("文件") or Path(path).name
            rows.append({
                "name": name,
                "path": path,
                "time": row.get("拍摄时间") or "",
                "session": row.get("场次") or "",
                "lens": row.get("镜头") or "",
                "focal": _num(row.get("焦距mm"), None),
                "fnum": _num(row.get("光圈"), None),
                "exposure": row.get("快门") or "",
                "iso": _num(row.get("ISO"), None),
                "sharp": _num(row.get("锐度")),
                "pct": _num(row.get("组内百分位")),
                "ratio": _num(row.get("相对组内中位数")),
                "center": _num(row.get("中心锐度")),
                "aniso": _num(row.get("方向性")),
                "contrast": _num(row.get("对比度")),
                "hi": _num(row.get("高光%")),
                "lo": _num(row.get("暗部%")),
                "mean": _num(row.get("平均亮度")),
                "level": row.get("评级") or "ok",
                "flags": (row.get("标记") or "").split(),
                "thumb": (hashlib.md5(path.encode("utf-8")).hexdigest()[:16]
                          + ".jpg") if path else "",
            })
    return rows


def _load_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save_json(path, data):
    path = Path(path)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    os.replace(tmp, path)


def load_decisions(outdir):
    return _load_json(Path(outdir) / "decisions.json", {})


def save_decisions(outdir, dec):
    _save_json(Path(outdir) / "decisions.json", dec)


def load_dup_groups(outdir):
    dj = _load_json(Path(outdir) / "duplicates.json", {})
    dup_map, groups = {}, []
    for g in dj.get("groups", []):
        members = [m.get("path") for m in g.get("members", [])
                   if m.get("path")]
        dup_map[g.get("keep")] = "keep"
        for p in members:
            if p != g.get("keep"):
                dup_map.setdefault(p, "dup")
        groups.append({"keep": g.get("keep"), "members": members})
    return groups, dup_map


def list_outputs():
    items = []
    if OUT_ROOT.exists():
        for p in OUT_ROOT.iterdir():
            rep = p / "report.csv"
            if not (p.is_dir() and rep.exists()):
                continue
            try:
                with open(rep, encoding="utf-8-sig") as f:
                    n = max(0, sum(1 for _ in f) - 1)
            except OSError:
                n = 0
            items.append({"output": p.name, "records": n,
                          "mtime": rep.stat().st_mtime})
    items.sort(key=lambda x: x["mtime"], reverse=True)
    return items


def latest_output():
    items = list_outputs()
    return OUT_ROOT / items[0]["output"] if items else None


def thumb_path(outdir, rec):
    return Path(outdir) / "thumbs" / rec.get("thumb", "")


def preview_path(outdir, src_path):
    key = hashlib.md5(str(src_path).encode("utf-8")).hexdigest()[:16]
    return Path(outdir) / "previews" / (key + ".jpg")


def ensure_preview(outdir, src_path):
    """生成/复用 1600px 预览缓存（所有格式统一走 cull.load_photo）。"""
    src = Path(src_path)
    cache = preview_path(outdir, src)
    if cache.exists():
        return cache
    cache.parent.mkdir(parents=True, exist_ok=True)
    img, _ = cull.load_photo(src)
    if img is None:
        raise ValueError(i18n.t("preview_cannot"))
    img.thumbnail((1600, 1600))
    img.convert("RGB").save(cache, "JPEG", quality=88)
    return cache


def _dhash(img_path):
    try:
        from PIL import Image
        with Image.open(img_path) as im:
            im = im.convert("L").resize((9, 8), Image.LANCZOS)
            px = list(im.getdata())
    except Exception:
        return None
    bits = 0
    for y in range(8):
        row = px[y * 9:(y + 1) * 9]
        for x in range(8):
            bits = (bits << 1) | (1 if row[x] > row[x + 1] else 0)
    return bits


def find_duplicates(outdir, records, threshold=8, window=30):
    """同一时间窗内的相似照片分组；组内最锐利的标记保留。"""
    items = []
    for r in records:
        tp = thumb_path(outdir, r)
        if not tp.exists():
            continue
        try:
            dt = datetime.strptime(r["time"], "%Y-%m-%d %H:%M:%S")
        except (ValueError, TypeError):
            dt = None
        items.append((r, tp, dt))

    with ThreadPoolExecutor(max_workers=8) as ex:
        hashes = list(ex.map(_dhash, [tp for _, tp, _ in items]))

    entries = [(r, dt, h) for (r, _, dt), h in zip(items, hashes)
               if h is not None]
    parent = list(range(len(entries)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    order = [i for i, (_, dt, _) in enumerate(entries) if dt is not None]
    order.sort(key=lambda i: entries[i][1])
    for a in range(len(order)):
        ia = order[a]
        da, ha = entries[ia][1], entries[ia][2]
        for b in range(a + 1, len(order)):
            ib = order[b]
            db, hb = entries[ib][1], entries[ib][2]
            if (db - da).total_seconds() > window:
                break
            if bin(ha ^ hb).count("1") <= threshold:
                union(ia, ib)

    buckets = {}
    for i, (_, dt, _) in enumerate(entries):
        if dt is None:
            continue
        buckets.setdefault(find(i), []).append(i)

    groups = []
    for idxs in buckets.values():
        if len(idxs) < 2:
            continue
        members = [entries[i][0] for i in idxs]
        members.sort(key=lambda r: r["time"])
        keeper = max(members, key=lambda r: (r["sharp"], r["pct"]))
        groups.append((members, keeper))
    groups.sort(key=lambda g: g[0][0]["time"])

    old = _load_json(Path(outdir) / "duplicates.json", {})
    dec = load_decisions(outdir)
    for pth in old.get("marked", []):
        if dec.get(pth) == "reject":
            dec.pop(pth, None)

    marked, payload_groups = [], []
    for members, keeper in groups:
        names = []
        for r in members:
            if r is not keeper and dec.get(r["path"]) != "keep":
                dec[r["path"]] = "reject"
                marked.append(r["path"])
            names.append({"path": r["path"], "name": r["name"],
                          "sharp": r["sharp"], "pct": r["pct"]})
        payload_groups.append({"keep": keeper["path"],
                               "keep_name": keeper["name"],
                               "members": names})
    save_decisions(outdir, dec)
    _save_json(Path(outdir) / "duplicates.json", {
        "threshold": threshold, "window": window,
        "groups": payload_groups, "marked": marked,
    })
    return {"groups": len(payload_groups), "marked": len(marked)}


def trash_files(outdir, paths, records):
    """移到回收站，并同步 report.csv / decisions / 缩略图 / 重复组。"""
    from send2trash import send2trash

    gone, errors = [], []
    for p in paths:
        if not Path(p).exists():
            gone.append(p)
            continue
        try:
            send2trash(p)
            gone.append(p)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{Path(p).name}: {e}")
    if not gone:
        raise RuntimeError(i18n.t("delete_all_failed",
                                  errs="; ".join(errors)))

    gone_set = set(gone)
    dec = load_decisions(outdir)
    for p in gone_set:
        dec.pop(p, None)

    report = Path(outdir) / "report.csv"
    if report.exists():
        import csv
        with open(report, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
            fields = list(rows[0].keys()) if rows else []
        rows = [r for r in rows if r.get("路径") not in gone_set]
        if fields:
            with open(report, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=fields)
                w.writeheader()
                w.writerows(rows)

    for p in gone_set:
        key = hashlib.md5(p.encode("utf-8")).hexdigest()[:16]
        for sub in ("thumbs", "previews"):
            fp = Path(outdir) / sub / (key + ".jpg")
            if fp.exists():
                fp.unlink(missing_ok=True)

    dup_file = Path(outdir) / "duplicates.json"
    if dup_file.exists():
        dj = _load_json(dup_file, {})
        new_groups = []
        for g in dj.get("groups", []):
            old_keep = g.get("keep")
            members = [m for m in g.get("members", [])
                       if m.get("path") not in gone_set]
            if len(members) < 2:
                continue
            member_paths = {m["path"] for m in members}
            keep = (old_keep if old_keep in member_paths else
                    max(members, key=lambda m: m.get("sharp", 0))["path"])
            if keep != old_keep:
                dec.pop(keep, None)
            g["members"] = members
            g["keep"] = keep
            g["keep_name"] = next(
                (m["name"] for m in members if m["path"] == keep), "")
            new_groups.append(g)
        dj["groups"] = new_groups
        dj["marked"] = [p for p in dj.get("marked", []) if p not in gone_set]
        dj["kept"] = [p for p in dj.get("kept", []) if p not in gone_set]
        _save_json(dup_file, dj)

    save_decisions(outdir, dec)
    return gone, errors


# ------------------------------------------------------------ 工作线程

class ScanWorker(QThread):
    progress = Signal(int, int, str, object)
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, folder, exts, recursive, limit, gap, outdir):
        super().__init__()
        self.folder, self.exts = folder, exts
        self.recursive, self.limit = recursive, limit
        self.gap, self.outdir = gap, outdir
        self.cancelled = False

    def run(self):
        try:
            res = cull.scan(
                self.folder, exts=self.exts, recursive=self.recursive,
                session_gap=self.gap, limit=self.limit, out_dir=self.outdir,
                progress=lambda i, t, n, d: self.progress.emit(i, t, n, d),
                should_cancel=lambda: self.cancelled)
            self.done.emit(res)
        except Exception as e:  # noqa: BLE001
            logging.exception("scan failed")
            self.failed.emit(str(e))


class DedupWorker(QThread):
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, outdir, records, threshold):
        super().__init__()
        self.outdir, self.records, self.threshold = outdir, records, threshold

    def run(self):
        try:
            self.done.emit(find_duplicates(self.outdir, self.records,
                                           self.threshold))
        except Exception as e:  # noqa: BLE001
            logging.exception("dedup failed")
            self.failed.emit(str(e))


def aesthetic_script_path():
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", BASE)) / "aesthetic.py"
    return BASE / "aesthetic.py"


def find_aesthetic_python():
    """审美打分需要 torch/transformers；打包版借用系统 Python 运行脚本。"""
    forced = os.environ.get("CULLBENCH_PYTHON") or os.environ.get("PHOTO_PYTHON")
    if forced:
        return forced
    if not getattr(sys, "frozen", False):
        return sys.executable
    for name in ("python", "python3"):
        found = shutil.which(name)
        if found:
            return found
    return ""


def valid_model_dir(path):
    if not path:
        return False
    p = Path(path)
    return ((p / "clip-vit-large-patch14").is_dir()
            and (p / "aesthetic_head.pth").is_file())


class AestheticWorker(QThread):
    progress = Signal(int, int)
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, outdir, python, script, model_dir):
        super().__init__()
        self.outdir, self.python = outdir, python
        self.script, self.model_dir = script, model_dir
        self._proc = None
        self.cancelled = False

    def cancel(self):
        self.cancelled = True
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass

    def run(self):
        cmd = [self.python, "-u", str(self.script), str(self.outdir),
               "--progress-json", "--model-dir", str(self.model_dir)]
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        env["PHOTO_MODELS_DIR"] = str(self.model_dir)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        tail = []
        result = None
        try:
            self._proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                errors="replace", bufsize=1, env=env,
                creationflags=flags)
            for raw in self._proc.stdout:
                line = raw.rstrip("\r\n")
                if line.startswith("@@PROGRESS "):
                    parts = line.split()
                    if len(parts) == 3:
                        self.progress.emit(int(parts[1]), int(parts[2]))
                elif line.startswith("@@DONE "):
                    parts = line.split()
                    if len(parts) == 3:
                        result = {"new": int(parts[1]),
                                  "total": int(parts[2])}
                elif line:
                    tail.append(line)
                    if len(tail) > 12:
                        tail.pop(0)
            code = self._proc.wait()
        except Exception as e:  # noqa: BLE001
            logging.exception("aesthetic failed")
            self.failed.emit(str(e))
            return
        finally:
            self._proc = None
        if self.cancelled:
            self.failed.emit("cancelled")
            return
        if code != 0:
            msg = "\n".join(tail[-8:]) or f"exit code {code}"
            self.failed.emit(msg)
            return
        self.done.emit(result or {"new": 0, "total": 0})


class PreviewWorker(QThread):
    done = Signal(str, str)  # path, error

    def __init__(self, outdir, src):
        super().__init__()
        self.outdir, self.src = outdir, src

    def run(self):
        try:
            self.done.emit(str(ensure_preview(self.outdir, self.src)), "")
        except Exception as e:  # noqa: BLE001
            self.done.emit("", str(e))


# ------------------------------------------------------------ 列表模型

ROW_ROLE = Qt.UserRole + 1


class PhotoModel(QAbstractListModel):
    def __init__(self):
        super().__init__()
        self.items = []

    def set_items(self, items):
        self.beginResetModel()
        self.items = items
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return len(self.items)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        if role == ROW_ROLE:
            return self.items[index.row()]
        return None

    def flags(self, index):
        item = self.items[index.row()]
        if item.get("header"):
            return Qt.NoItemFlags
        return Qt.ItemIsEnabled | Qt.ItemIsSelectable

    def refresh_paths(self, paths):
        """只重绘涉及的卡片，避免 reset 模型把用户的选择清掉。"""
        paths = set(paths)
        for i, it in enumerate(self.items):
            if it.get("path") in paths:
                idx = self.index(i)
                self.dataChanged.emit(idx, idx)


BAD_FLAGS = {"场次最软", "高光溢出", "暗部死黑", "疑似动态模糊", "疑似虚焦"}


class CardDelegate(QStyledItemDelegate):
    CARD_W = 258
    CARD_H = 318
    PAD = 9
    IMG_H = 152
    HEADER_H = 34

    def __init__(self, outdir_getter):
        super().__init__()
        self.get_outdir = outdir_getter
        self._pix = {}

    def sizeHint(self, option, index):
        item = index.data(ROW_ROLE)
        if item.get("header"):
            return QSize(max(240, item.get("width", 800)), self.HEADER_H)
        return QSize(self.CARD_W, self.CARD_H)

    def _thumb(self, outdir, rec):
        name = rec.get("thumb")
        if not name:
            return None
        key = f"sd:{outdir}:{name}"
        pm = QPixmapCache.find(key)
        if pm is not None and not pm.isNull():
            return pm
        p = Path(outdir) / "thumbs" / name
        pm = QPixmap(str(p))
        if pm.isNull():
            return None
        QPixmapCache.insert(key, pm)
        return pm

    def paint(self, painter, option, index):
        item = index.data(ROW_ROLE)
        if item is None:
            return
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = option.rect

        if item.get("header"):
            painter.setPen(QColor("#c9d1d9"))
            f = ui_font(11, QFont.Bold)
            painter.setFont(f)
            label = (f"{item['header']}   ·   "
                     f"{i18n.t('header_count', n=item.get('count', 0))}")
            painter.drawText(rect.adjusted(10, 4, -10, -10),
                             Qt.AlignLeft | Qt.AlignVCenter, label)
            painter.setPen(QPen(QColor("#30363d"), 1))
            y = rect.bottom() - 6
            painter.drawLine(rect.left() + 10, y, rect.right() - 6, y)
            painter.restore()
            return

        rec = item
        selected = bool(option.state & QStyle.State_Selected)
        dec = rec.get("decision") or ""
        level = rec.get("level") or "ok"

        if selected:
            border, bw = QColor("#58a6ff"), 2.0
        elif dec == "keep":
            border, bw = QColor("#3fb950"), 2.0
        elif dec == "reject":
            border, bw = QColor("#f85149"), 2.0
        elif level == "bad":
            border, bw = QColor("#6b2a2a"), 1.0
        elif level == "warn":
            border, bw = QColor("#5c4a1f"), 1.0
        else:
            border, bw = QColor("#22262c"), 1.0

        card = QRectF(rect.adjusted(1, 1, -1, -1))
        painter.setPen(QPen(border, bw))
        painter.setBrush(QColor("#14181d"))
        painter.drawRoundedRect(card, 9, 9)

        # 缩略图
        outdir = self.get_outdir()
        img_rect = QRectF(rect.left() + self.PAD, rect.top() + self.PAD,
                          rect.width() - 2 * self.PAD, self.IMG_H)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#08090b"))
        painter.drawRoundedRect(img_rect, 6, 6)
        pm = self._thumb(outdir, rec) if outdir else None
        if pm is not None and not pm.isNull():
            scaled = pm.scaled(int(img_rect.width()), int(img_rect.height()),
                               Qt.KeepAspectRatio, Qt.SmoothTransformation)
            x = img_rect.x() + (img_rect.width() - scaled.width()) / 2
            y = img_rect.y() + (img_rect.height() - scaled.height()) / 2
            painter.drawPixmap(QPoint(round(x), round(y)), scaled)
        else:
            painter.setPen(QColor("#4b5563"))
            painter.setFont(ui_font(9))
            painter.drawText(img_rect, Qt.AlignCenter,
                             i18n.t("card_thumb_missing"))

        if dec == "reject":
            painter.setBrush(QColor(10, 12, 16, 150))
            painter.drawRoundedRect(img_rect, 6, 6)

        # 保留/淘汰角标
        if dec in ("keep", "reject"):
            color = QColor("#238636") if dec == "keep" else QColor("#da3633")
            cx, cy, r = rect.right() - 22, rect.top() + 22, 10
            painter.setPen(Qt.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(QPoint(cx, cy), r, r)
            painter.setPen(QColor("#ffffff"))
            painter.setFont(ui_font(9, QFont.Bold))
            painter.drawText(QRectF(cx - r, cy - r, 2 * r, 2 * r),
                             Qt.AlignCenter, "✓" if dec == "keep" else "✕")

        # 文本区
        x0 = rect.left() + self.PAD + 1
        w = rect.width() - 2 * self.PAD - 2
        y = rect.top() + self.PAD + self.IMG_H + 8

        fm = QFontMetrics(ui_font(9))
        level_text = i18n.t("level_" + level) if level in (
            "ok", "warn", "bad") else ""
        level_color = {"ok": "#3fb950", "warn": "#d29922",
                       "bad": "#f85149"}.get(level, "#8b949e")
        painter.setFont(ui_font(8))
        lw = QFontMetrics(painter.font()).horizontalAdvance(level_text) + 12
        painter.setPen(Qt.NoPen)
        c = QColor(level_color)
        c.setAlpha(40)
        painter.setBrush(c)
        painter.drawRoundedRect(QRectF(x0 + w - lw, y, lw, 18), 9, 9)
        painter.setPen(QColor(level_color))
        painter.drawText(QRectF(x0 + w - lw, y, lw, 18), Qt.AlignCenter,
                         level_text)

        name_font = ui_font(9, QFont.Bold)
        painter.setFont(name_font)
        painter.setPen(QColor("#e6e6e6") if dec != "reject"
                       else QColor("#8b949e"))
        painter.drawText(QRectF(x0, y, w - lw - 8, 20),
                         Qt.AlignLeft | Qt.AlignVCenter,
                         fm.elidedText(rec.get("name", ""),
                                       Qt.ElideMiddle, int(w - lw - 8)))
        y += 22

        small = ui_font(8)
        painter.setFont(small)
        painter.setPen(QColor("#8b949e"))
        when = rec.get("time", "")[5:16].replace("T", " ")
        sess = rec.get("session") or "—"
        meta = (f"{when} · {i18n.t('card_session', s=sess)}")
        painter.drawText(QRectF(x0, y, w, 17), Qt.AlignLeft | Qt.AlignVCenter,
                         fm.elidedText(meta, Qt.ElideRight, int(w)))
        y += 18

        gear = " · ".join([p for p in [
            f"{rec['focal']:g}mm" if rec.get("focal") else "",
            f"f/{rec['fnum']:g}" if rec.get("fnum") else "",
            f"{rec['exposure']}s" if rec.get("exposure") else "",
            f"ISO {rec['iso']:g}" if rec.get("iso") else "",
        ] if p])
        painter.setPen(QColor("#c9d1d9"))
        painter.drawText(QRectF(x0, y, w, 17), Qt.AlignLeft | Qt.AlignVCenter,
                         fm.elidedText(gear or "—", Qt.ElideRight, int(w)))
        y += 17
        painter.setPen(QColor("#6e7681"))
        painter.drawText(QRectF(x0, y, w, 16), Qt.AlignLeft | Qt.AlignVCenter,
                         fm.elidedText(rec.get("lens") or "—",
                                       Qt.ElideMiddle, int(w)))
        y += 22

        # 锐度条
        sharp = rec.get("sharp", 0)
        pct = max(2, min(100, rec.get("pct", 0)))
        painter.setFont(small)
        painter.setPen(QColor("#8b949e"))
        painter.drawText(QRectF(x0, y, w, 16),
                         Qt.AlignLeft | Qt.AlignVCenter,
                         i18n.t("card_sharp", v=f"{sharp:.1f}"))
        painter.drawText(QRectF(x0, y, w, 16),
                         Qt.AlignRight | Qt.AlignVCenter,
                         i18n.t("card_pct", pct=f"{pct:.0f}"))
        y += 18
        bar = QRectF(x0, y, w, 4)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#22262c"))
        painter.drawRoundedRect(bar, 2, 2)
        bar_color = {"bad": "#f85149", "warn": "#d29922"}.get(
            level, "#1f6feb")
        painter.setBrush(QColor(bar_color))
        painter.drawRoundedRect(QRectF(x0, y, w * pct / 100.0, 4), 2, 2)
        y += 12

        # 标记
        badges = []
        if rec.get("dup"):
            badges.append((i18n.t("badge_dup"), "#8957e5"))
        elif rec.get("dup_keep"):
            badges.append((i18n.t("badge_dup_keep"), "#8957e5"))
        for f in rec.get("flags", [])[:3]:
            badges.append((i18n.flag_name(f),
                           "#f85149" if f in BAD_FLAGS else "#d29922"))
        if rec.get("theme"):
            badges.append((i18n.theme_name(rec["theme"]), "#1f6feb"))
        aes = rec.get("aesthetic") or 0
        if aes > 0:
            badges.append((i18n.t("card_aesthetic", v=f"{aes:.1f}"),
                           "#c9a0ff"))
        bx = x0
        bw_avail = w
        painter.setFont(ui_font(8))
        for text, color in badges:
            tw = QFontMetrics(painter.font()).horizontalAdvance(text) + 14
            if bx + tw > x0 + bw_avail:
                break
            painter.setPen(Qt.NoPen)
            c = QColor(color)
            c.setAlpha(46)
            painter.setBrush(c)
            painter.drawRoundedRect(QRectF(bx, y, tw, 18), 9, 9)
            painter.setPen(QColor(color))
            painter.drawText(QRectF(bx, y, tw, 18), Qt.AlignCenter, text)
            bx += tw + 5
        painter.restore()


# ------------------------------------------------------------ 预览窗口

class ImageLabel(QLabel):
    def __init__(self):
        super().__init__()
        self._src = None
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(400, 300)
        self.setStyleSheet("background:#08090b;")

    def set_source(self, pm):
        self._src = pm
        self._rescale()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._rescale()

    def _rescale(self):
        if self._src is None or self._src.isNull():
            self.setText("")
            return
        self.setPixmap(self._src.scaled(self.size(), Qt.KeepAspectRatio,
                                        Qt.SmoothTransformation))


class PreviewDialog(QDialog):
    decision_changed = Signal(str, str)

    def __init__(self, main, paths, start_path):
        super().__init__(main)
        self.main = main
        self.paths = paths
        self.index = paths.index(start_path) if start_path in paths else 0
        self.outdir = main.outdir
        self._pm = None
        self._worker = None
        self._token = 0

        self.setWindowTitle(i18n.t("window_preview"))
        self.resize(1280, 900)
        self.setStyleSheet("QDialog{background:#0d0f12;}")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        self.title = QLabel()
        self.title.setStyleSheet("font-size:15px;font-weight:600;color:#e6e6e6;")
        lay.addWidget(self.title)

        self.image = ImageLabel()
        lay.addWidget(self.image, 1)

        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color:#8b949e;font-size:12px;")
        lay.addWidget(self.info)

        row = QHBoxLayout()
        self.btn_prev = QPushButton(i18n.t("prev"))
        self.btn_next = QPushButton(i18n.t("next"))
        self.btn_keep = QPushButton(i18n.t("btn_keep"))
        self.btn_reject = QPushButton(i18n.t("btn_reject"))
        self.btn_open = QPushButton(i18n.t("btn_open"))
        self.btn_reveal = QPushButton(i18n.t("btn_reveal"))
        self.btn_close = QPushButton(i18n.t("close_btn"))
        for b in (self.btn_prev, self.btn_next, self.btn_keep,
                  self.btn_reject, self.btn_open, self.btn_reveal):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(self.btn_close)
        lay.addLayout(row)
        self.btn_keep.setObjectName("primary")

        self.btn_prev.clicked.connect(lambda: self.navigate(-1))
        self.btn_next.clicked.connect(lambda: self.navigate(1))
        self.btn_close.clicked.connect(self.close)
        self.btn_keep.clicked.connect(lambda: self.set_decision("keep"))
        self.btn_reject.clicked.connect(lambda: self.set_decision("reject"))
        self.btn_open.clicked.connect(self.open_original)
        self.btn_reveal.clicked.connect(self.reveal_original)

        self._load()

    def rec(self):
        return self.main.record_by_path(self.paths[self.index])

    def _load(self):
        rec = self.rec()
        if rec is None:
            self.close()
            return
        self._token += 1
        token = self._token
        self.title.setText(f"{self.index + 1}/{len(self.paths)} · {rec['name']}")
        self.image.set_source(None)
        self.image.setText(i18n.t("preview_loading"))
        self.info.setText(self._info_text(rec))
        self._update_buttons(rec)

        worker = PreviewWorker(self.outdir, rec["path"])
        self._worker = worker

        def on_done(path, err):
            if token != self._token:
                return
            if err or not path:
                self.image.setText(i18n.t(
                    "preview_failed",
                    err=err or i18n.t("preview_unknown_error")))
                return
            pm = QPixmap(path)
            self._pm = pm
            self.image.set_source(pm)

        worker.done.connect(on_done)
        worker.start()

    def _info_text(self, rec):
        parts = [rec.get("time") or "—",
                 i18n.t("info_session", s=rec.get("session") or "—")]
        gear = " · ".join([p for p in [
            f"{rec['focal']:g}mm" if rec.get("focal") else "",
            f"f/{rec['fnum']:g}" if rec.get("fnum") else "",
            f"{rec['exposure']}s" if rec.get("exposure") else "",
            f"ISO {rec['iso']:g}" if rec.get("iso") else "",
        ] if p])
        if gear:
            parts.append(gear)
        if rec.get("lens"):
            parts.append(rec["lens"])
        parts.append(i18n.t("info_sharp", v=f"{rec.get('sharp', 0):.1f}",
                            pct=f"{rec.get('pct', 0):.0f}"))
        parts.append(i18n.t("info_highlow", hi=f"{rec.get('hi', 0):.1f}",
                            lo=f"{rec.get('lo', 0):.1f}"))
        if rec.get("aniso"):
            parts.append(i18n.t("info_aniso", a=f"{rec['aniso']:.2f}",
                                c=f"{rec.get('contrast', 0):.0f}"))
        if rec.get("aesthetic"):
            parts.append(i18n.t("info_aesthetic",
                                v=f"{rec['aesthetic']:.1f}"))
        if rec.get("flags"):
            sep = "、" if i18n.LANG == "zh" else " · "
            parts.append(i18n.t(
                "info_flags",
                flags=sep.join(i18n.flag_name(f) for f in rec["flags"])))
        return "    ".join(parts) + "\n" + rec.get("path", "")

    def _update_buttons(self, rec):
        dec = (rec.get("decision") or "")
        self.btn_keep.setText(i18n.t("kept_on") if dec == "keep"
                              else i18n.t("btn_keep"))
        self.btn_reject.setText(i18n.t("rejected_on") if dec == "reject"
                                else i18n.t("btn_reject"))
        self.btn_keep.setObjectName("primaryOn" if dec == "keep" else "primary")
        self.btn_reject.setObjectName("dangerOn" if dec == "reject" else "")
        for b in (self.btn_keep, self.btn_reject):
            b.style().unpolish(b)
            b.style().polish(b)

    def set_decision(self, decision):
        rec = self.rec()
        if rec is None:
            return
        self.main.apply_decision(rec["path"], decision, toggle=False)
        self._update_buttons(self.main.record_by_path(rec["path"]) or rec)

    def navigate(self, step):
        self.index = (self.index + step) % len(self.paths)
        self._load()

    def open_original(self):
        rec = self.rec()
        if rec and Path(rec["path"]).exists():
            os.startfile(rec["path"])

    def reveal_original(self):
        rec = self.rec()
        if rec and Path(rec["path"]).exists():
            import subprocess
            subprocess.Popen(["explorer", f"/select,{rec['path']}"])

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key_Escape:
            self.close()
        elif k in (Qt.Key_Left, Qt.Key_PageUp):
            self.navigate(-1)
        elif k in (Qt.Key_Right, Qt.Key_PageDown, Qt.Key_Space):
            self.navigate(1)
        elif k == Qt.Key_K:
            self.set_decision("keep")
        elif k == Qt.Key_R:
            self.set_decision("reject")
        elif k == Qt.Key_Delete:
            self.main.delete_selected([self.rec()])
        else:
            super().keyPressEvent(e)


# ------------------------------------------------------------ 主窗口

FILTERS = [
    ("all", "filter_all"), ("quality", "filter_quality"),
    ("exposure", "filter_exposure"),
    ("aesthetic_low", "filter_aesthetic_low"), ("warn", "filter_warn"),
    ("ok", "filter_ok"), ("keep", "filter_keep"),
    ("reject", "filter_reject"), ("dup", "filter_dup"),
    ("manual", "filter_manual"),
]

SORTS = [
    ("time", "sort_time"), ("sharp", "sort_sharp"), ("pct", "sort_pct"),
    ("aesthetic", "sort_aes"), ("aesthetic_desc", "sort_aes_desc"),
    ("name", "sort_name"),
]

GROUPS = [
    ("", "group_none"), ("date", "group_date"), ("session", "group_session"),
]

DUP_PRESETS = [("6", "dup_strict"), ("8", "dup_standard"),
               ("11", "dup_loose")]

QUALITY_FLAGS = {"场次最软", "偏软", "疑似动态模糊", "疑似虚焦"}
EXPOSURE_FLAGS = {"高光溢出", "暗部死黑", "整体偏暗", "整体偏亮"}

FORMAT_PRESETS = [
    (None, "fmt_all"),
    ("raw", "fmt_raw"),
    ("raw+jpg", "fmt_raw_jpg"),
    ("jpg", "fmt_jpg"),
    ("heif", "fmt_heif"),
]

QSS = """
* { font-family: __FAMILY__, sans-serif; font-size: 13px; }
QMainWindow, QWidget { background: #0d0f12; color: #e6e6e6; }
QLineEdit, QComboBox, QSpinBox {
  background: #161a1f; border: 1px solid #2a2f37; border-radius: 6px;
  padding: 5px 8px; color: #e6e6e6; selection-background-color: #1f6feb;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border-color: #1f6feb; }
QComboBox::drop-down { border: none; width: 18px; }
QComboBox QAbstractItemView {
  background: #161a1f; border: 1px solid #2a2f37; selection-background-color: #1f6feb;
}
QPushButton {
  background: #161a1f; border: 1px solid #2a2f37; border-radius: 6px;
  padding: 5px 12px; color: #c9d1d9;
}
QPushButton:hover { background: #1c2128; border-color: #3b424c; }
QPushButton:pressed { background: #22272e; }
QPushButton:checked { background: #1f6feb; border-color: #1f6feb; color: #fff; }
QPushButton:disabled { color: #5b636e; border-color: #20242a; }
QPushButton#primary { background: #238636; border-color: #2ea043; color: #fff; font-weight: 600; }
QPushButton#primary:hover { background: #2ea043; }
QPushButton#danger { background: #3d1717; border-color: #6e2c2c; color: #f85149; }
QPushButton#danger:hover { background: #5a1f1f; }
QPushButton#primaryOn { background: #238636; border-color: #3fb950; color: #fff; font-weight: 600; }
QPushButton#dangerOn { background: #da3633; border-color: #f85149; color: #fff; font-weight: 600; }
QPushButton#chip { padding: 4px 10px; }
QLabel#stats { color: #8b949e; }
QLabel#hint { color: #6e7681; font-size: 12px; }
QListView { background: #0d0f12; border: none; outline: none; }
QProgressBar {
  background: #161a1f; border: 1px solid #2a2f37; border-radius: 4px;
  text-align: center; color: #c9d1d9; height: 16px;
}
QProgressBar::chunk { background: #1f6feb; border-radius: 3px; }
QScrollBar:vertical { background: #0d0f12; width: 12px; margin: 0; }
QScrollBar::handle:vertical { background: #2a2f37; border-radius: 5px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: #3b424c; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QScrollBar:horizontal { background: #0d0f12; height: 12px; }
QScrollBar::handle:horizontal { background: #2a2f37; border-radius: 5px; min-width: 30px; }
QToolTip { background: #161a1f; color: #e6e6e6; border: 1px solid #2a2f37; }
QCheckBox { spacing: 6px; }
"""


def build_qss():
    if i18n.LANG == "zh":
        family = '"Microsoft YaHei UI", "Segoe UI"'
    else:
        family = '"Segoe UI", "Microsoft YaHei UI"'
    return QSS.replace("__FAMILY__", family)


def supported_ext_text():
    return " ".join(sorted(e.lstrip(".").upper() for e in cull.ALL_EXTS))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(i18n.t("app_name"))
        self.resize(1500, 960)
        self.setMinimumSize(1050, 700)
        self.setAcceptDrops(True)

        self.settings = QSettings("SelectionDesk", "SelectionDesk")
        self.outdir = None
        self.records = []
        self.by_path = {}
        self.decisions = {}
        self.dup_groups = []
        self.dup_map = {}
        self.themes = {}
        self.aesthetics = {}
        self.aes_threshold = 0.0

        self.filter = "all"
        self.search = ""
        self.sort = "time"
        self.group = ""
        self.theme_filter = ""
        self.selected_paths = set()
        self.worker = None
        self.dedup_worker = None
        self.aesthetic_worker = None
        self.preview_dialog = None
        self.scan_started = 0.0
        self.scan_total = 0
        self.aes_started = 0.0
        self._visible = []

        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.timeout.connect(self.rebuild)
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.timeout.connect(self.rebuild)

        QPixmapCache.setCacheLimit(256 * 1024)  # KB ≈ 256MB

        self.model = PhotoModel()
        self.delegate = CardDelegate(lambda: self.outdir)

        self._build_ui()
        self._bind_keys()
        self._load_settings()
        self._refresh_output_combo()
        initial = self.settings.value("last_output", "")
        out = OUT_ROOT / initial if initial else latest_output()
        if out and (out / "report.csv").exists():
            self.load_output(out)
        else:
            self.show_empty(True)

    # ---------------------------------------------------------- UI

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(12, 10, 12, 8)
        root.setSpacing(8)

        # ---- 扫描栏
        scan_row = QHBoxLayout()
        scan_row.setSpacing(8)
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText(i18n.t("path_placeholder"))
        self.path_edit.setMinimumWidth(420)
        self.btn_browse = QPushButton(i18n.t("browse"))
        self.btn_browse.setToolTip(i18n.t("browse_tip"))
        self.format_combo = QComboBox()
        for value, label_key in FORMAT_PRESETS:
            self.format_combo.addItem(i18n.t(label_key), value)
        self.format_combo.setToolTip(
            i18n.t("format_tip", exts=supported_ext_text()))
        self.chk_recursive = QCheckBox(i18n.t("recursive"))
        self.chk_recursive.setChecked(True)
        self.spin_limit = QSpinBox()
        self.spin_limit.setRange(0, 999999)
        self.spin_limit.setSpecialValueText(i18n.t("limit_all"))
        self.spin_limit.setValue(0)
        self.spin_limit.setToolTip(i18n.t("limit_tip"))
        self.spin_limit.setFixedWidth(84)
        self.btn_scan = QPushButton(i18n.t("scan"))
        self.btn_scan.setObjectName("primary")
        self.btn_cancel = QPushButton(i18n.t("cancel"))
        self.btn_cancel.setEnabled(False)

        self.lbl_folder = QLabel(i18n.t("lbl_folder"))
        self.lbl_format = QLabel(i18n.t("lbl_format"))
        self.lbl_sample = QLabel(i18n.t("lbl_sample"))
        scan_row.addWidget(self.lbl_folder)
        scan_row.addWidget(self.path_edit, 1)
        scan_row.addWidget(self.btn_browse)
        scan_row.addSpacing(6)
        scan_row.addWidget(self.lbl_format)
        scan_row.addWidget(self.format_combo)
        scan_row.addWidget(self.chk_recursive)
        scan_row.addWidget(self.lbl_sample)
        scan_row.addWidget(self.spin_limit)
        scan_row.addWidget(self.btn_scan)
        scan_row.addWidget(self.btn_cancel)
        root.addLayout(scan_row)

        # ---- 进度
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setFormat(i18n.t("progress_prep"))
        self.progress.hide()
        root.addWidget(self.progress)

        # ---- 结果工具栏
        tool_row = QHBoxLayout()
        tool_row.setSpacing(6)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(i18n.t("search_placeholder"))
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setFixedWidth(230)
        tool_row.addWidget(self.search_edit)

        self.filter_group = QButtonGroup(self)
        self.filter_group.setExclusive(True)
        self.filter_buttons = {}
        for key, label_key in FILTERS:
            b = QPushButton(i18n.t(label_key))
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setProperty("filterKey", key)
            self.filter_group.addButton(b)
            self.filter_buttons[key] = b
            tool_row.addWidget(b)
            if key == "all":
                b.setChecked(True)
        self.filter_buttons["all"].setChecked(True)

        tool_row.addStretch(1)

        self.sort_combo = QComboBox()
        for key, label_key in SORTS:
            self.sort_combo.addItem(i18n.t(label_key), key)
        self.sort_combo.setToolTip(i18n.t("sort_tip"))
        tool_row.addWidget(self.sort_combo)

        self.group_combo = QComboBox()
        for key, label_key in GROUPS:
            self.group_combo.addItem(i18n.t(label_key), key)
        tool_row.addWidget(self.group_combo)

        self.theme_combo = QComboBox()
        self.theme_combo.addItem(i18n.t("theme_all"), "")
        self.theme_combo.setVisible(False)
        tool_row.addWidget(self.theme_combo)

        root.addLayout(tool_row)

        self.stats = QLabel()
        self.stats.setObjectName("stats")
        self.stats.setTextFormat(Qt.RichText)
        root.addWidget(self.stats)

        tool_row2 = QHBoxLayout()
        tool_row2.setSpacing(6)

        self.dup_combo = QComboBox()
        for val, label_key in DUP_PRESETS:
            self.dup_combo.addItem(i18n.t(label_key), val)
        self.dup_combo.setCurrentIndex(1)
        self.btn_dedup = QPushButton(i18n.t("dup_btn"))
        self.btn_dedup.setToolTip(i18n.t("dup_tip"))
        self.btn_aesthetic = QPushButton(i18n.t("aesthetic_btn"))
        self.btn_aesthetic.setToolTip(i18n.t("aesthetic_tip"))
        self.btn_select_all = QPushButton(i18n.t("select_all"))
        self.btn_delete = QPushButton(i18n.t("delete"))
        self.btn_delete.setObjectName("danger")
        self.btn_refresh = QPushButton(i18n.t("refresh"))
        self.output_combo = QComboBox()
        self.output_combo.setMinimumWidth(260)
        self.btn_open_output = QPushButton(i18n.t("report_dir"))

        tool_row2.addWidget(self.dup_combo)
        tool_row2.addWidget(self.btn_dedup)
        tool_row2.addWidget(self.btn_aesthetic)
        tool_row2.addWidget(self.btn_select_all)
        tool_row2.addWidget(self.btn_delete)
        tool_row2.addWidget(self.btn_refresh)
        tool_row2.addStretch(1)
        self.lbl_results = QLabel(i18n.t("results"))
        tool_row2.addWidget(self.lbl_results)
        tool_row2.addWidget(self.output_combo)
        tool_row2.addWidget(self.btn_open_output)
        root.addLayout(tool_row2)

        # ---- 主体
        self.view = QListView()
        self.view.setModel(self.model)
        self.view.setItemDelegate(self.delegate)
        self.view.setViewMode(QListView.IconMode)
        self.view.setFlow(QListView.LeftToRight)
        self.view.setWrapping(True)
        self.view.setResizeMode(QListView.Adjust)
        self.view.setUniformItemSizes(False)
        self.view.setMovement(QListView.Static)
        self.view.setSpacing(8)
        self.view.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.view.setSelectionRectVisible(True)
        self.view.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        root.addWidget(self.view, 1)

        self.empty = QLabel(i18n.t("empty_text"))
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setStyleSheet("color:#6e7681;font-size:14px;padding:60px;")
        root.addWidget(self.empty, 1)
        self.empty.hide()

        # ---- 底部操作
        bottom = QHBoxLayout()
        bottom.setSpacing(6)
        self.hint = QLabel()
        self.hint.setObjectName("hint")
        bottom.addWidget(self.hint, 1)
        self.btn_preview = QPushButton(i18n.t("btn_preview"))
        self.btn_keep = QPushButton(i18n.t("btn_keep"))
        self.btn_reject = QPushButton(i18n.t("btn_reject"))
        self.btn_open = QPushButton(i18n.t("btn_open"))
        self.btn_reveal = QPushButton(i18n.t("btn_reveal"))
        for b in (self.btn_preview, self.btn_keep, self.btn_reject,
                  self.btn_open, self.btn_reveal):
            bottom.addWidget(b)
        root.addLayout(bottom)

        # ---- 状态栏：语言切换
        self.lang_label = QLabel(i18n.t("language"))
        self.lang_combo = QComboBox()
        self.lang_combo.addItem("English", "en")
        self.lang_combo.addItem("中文", "zh")
        self.lang_combo.setCurrentIndex(0 if i18n.LANG == "en" else 1)
        self.lang_combo.setToolTip("English / 简体中文")
        self.statusBar().addPermanentWidget(self.lang_label)
        self.statusBar().addPermanentWidget(self.lang_combo)

        self.setStyleSheet(build_qss())
        self.statusBar().showMessage(i18n.t("status_ready"))

        # ---- 信号
        self.btn_browse.clicked.connect(self.choose_folder)
        self.btn_scan.clicked.connect(self.start_scan)
        self.btn_cancel.clicked.connect(self.cancel_scan)
        self.filter_group.buttonClicked.connect(self.on_filter)
        self.search_edit.textChanged.connect(self.on_search)
        self.sort_combo.currentIndexChanged.connect(self.on_sort)
        self.group_combo.currentIndexChanged.connect(self.on_group)
        self.theme_combo.currentIndexChanged.connect(self.on_theme)
        self.output_combo.currentIndexChanged.connect(self.on_output_combo)
        self.btn_refresh.clicked.connect(self.refresh_results)
        self.btn_dedup.clicked.connect(self.run_dedup)
        self.btn_aesthetic.clicked.connect(self.run_aesthetic)
        self.btn_select_all.clicked.connect(self.select_all_visible)
        self.btn_delete.clicked.connect(self.delete_selected)
        self.btn_open_output.clicked.connect(self.open_report_dir)
        self.btn_preview.clicked.connect(self.open_preview)
        self.btn_keep.clicked.connect(lambda: self.decide_selected("keep"))
        self.btn_reject.clicked.connect(lambda: self.decide_selected("reject"))
        self.btn_open.clicked.connect(self.open_selected)
        self.btn_reveal.clicked.connect(self.reveal_selected)
        self.lang_combo.currentIndexChanged.connect(self.on_language)
        self.view.selectionModel().selectionChanged.connect(self.on_selection)
        self.view.doubleClicked.connect(self.open_preview)
        self.view.setContextMenuPolicy(Qt.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self.show_context_menu)
        self.view.installEventFilter(self)

    def _bind_keys(self):
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self.choose_folder)
        QShortcut(QKeySequence("F5"), self, activated=self.refresh_results)

    # ---------------------------------------------------------- 语言
    def on_language(self, idx):
        lang = self.lang_combo.itemData(idx) or "en"
        if lang == i18n.LANG:
            return
        i18n.set_language(lang)
        self.settings.setValue("language", lang)
        if self.preview_dialog is not None:
            self.preview_dialog.close()
            self.preview_dialog = None
        QApplication.instance().setFont(ui_font(9))
        self._retranslate()

    def _reload_combo(self, combo, presets, keep_index=False):
        old_data = combo.currentData()
        old_index = combo.currentIndex()
        combo.blockSignals(True)
        combo.clear()
        for value, label_key in presets:
            combo.addItem(i18n.t(label_key), value)
        if keep_index:
            combo.setCurrentIndex(old_index)
        else:
            for i in range(combo.count()):
                if combo.itemData(i) == old_data:
                    combo.setCurrentIndex(i)
                    break
        combo.blockSignals(False)

    def _retranslate(self):
        """Apply the current language to every widget without restarting."""
        self.setWindowTitle(i18n.t("app_name"))
        self.lang_label.setText(i18n.t("language"))
        self.path_edit.setPlaceholderText(i18n.t("path_placeholder"))
        self.btn_browse.setText(i18n.t("browse"))
        self.btn_browse.setToolTip(i18n.t("browse_tip"))
        self.lbl_folder.setText(i18n.t("lbl_folder"))
        self.lbl_format.setText(i18n.t("lbl_format"))
        self.lbl_sample.setText(i18n.t("lbl_sample"))
        self.format_combo.setToolTip(
            i18n.t("format_tip", exts=supported_ext_text()))
        self._reload_combo(self.format_combo, FORMAT_PRESETS, keep_index=True)
        self.chk_recursive.setText(i18n.t("recursive"))
        self.spin_limit.setSpecialValueText(i18n.t("limit_all"))
        self.spin_limit.setToolTip(i18n.t("limit_tip"))
        self.btn_scan.setText(i18n.t("scan"))
        self.btn_cancel.setText(i18n.t("cancel"))
        self.search_edit.setPlaceholderText(i18n.t("search_placeholder"))
        for key, label_key in FILTERS:
            self.filter_buttons[key].setText(i18n.t(label_key))
        self.filter_buttons["aesthetic_low"].setToolTip(
            i18n.t("filter_aesthetic_low_tip"))
        self.sort_combo.setToolTip(i18n.t("sort_tip"))
        self._reload_combo(self.sort_combo, SORTS)
        self._reload_combo(self.group_combo, GROUPS)
        self._reload_combo(self.dup_combo, DUP_PRESETS)
        self.btn_dedup.setText(i18n.t("dup_btn"))
        self.btn_dedup.setToolTip(i18n.t("dup_tip"))
        running = bool(self.aesthetic_worker
                       and self.aesthetic_worker.isRunning())
        self.btn_aesthetic.setText(
            i18n.t("aesthetic_running") if running
            else i18n.t("aesthetic_btn"))
        self.btn_aesthetic.setToolTip(i18n.t("aesthetic_tip"))
        self.btn_select_all.setText(i18n.t("select_all"))
        self.btn_delete.setText(i18n.t("delete"))
        self.btn_refresh.setText(i18n.t("refresh"))
        self.lbl_results.setText(i18n.t("results"))
        self.btn_open_output.setText(i18n.t("report_dir"))
        self.empty.setText(i18n.t("empty_text"))
        self.btn_preview.setText(i18n.t("btn_preview"))
        self.btn_keep.setText(i18n.t("btn_keep"))
        self.btn_reject.setText(i18n.t("btn_reject"))
        self.btn_open.setText(i18n.t("btn_open"))
        self.btn_reveal.setText(i18n.t("btn_reveal"))
        self.setStyleSheet(build_qss())
        self.statusBar().showMessage(i18n.t("status_ready"))
        self._update_theme_combo()
        for i in range(self.theme_combo.count()):
            if self.theme_combo.itemData(i) == self.theme_filter:
                self.theme_combo.blockSignals(True)
                self.theme_combo.setCurrentIndex(i)
                self.theme_combo.blockSignals(False)
                break
        self._update_stats()
        self.rebuild()

    def eventFilter(self, obj, ev):
        # QListView 自带首字母跳转，会吃掉 K/R；在列表上直接拦截。
        if obj is self.view and ev.type() == QEvent.KeyPress:
            k = ev.key()
            if k in (Qt.Key_Return, Qt.Key_Enter):
                self.open_preview()
                return True
            if k == Qt.Key_K:
                self.decide_selected("keep")
                return True
            if k == Qt.Key_R:
                self.decide_selected("reject")
                return True
            if k == Qt.Key_Delete:
                self.delete_selected()
                return True
            if k == Qt.Key_A and ev.modifiers() & Qt.ControlModifier:
                self.select_all_visible()
                return True
        return super().eventFilter(obj, ev)

    def keyPressEvent(self, e):
        # 只在事件冒泡到主窗口时处理（输入框会先吃掉自己的按键），
        # 避免在搜索框里打 k/r 或按 Delete 误操作照片。
        k = e.key()
        if k in (Qt.Key_Return, Qt.Key_Enter):
            self.open_preview()
        elif k == Qt.Key_K:
            self.decide_selected("keep")
        elif k == Qt.Key_R:
            self.decide_selected("reject")
        elif k == Qt.Key_Delete:
            self.delete_selected()
        elif k == Qt.Key_A and e.modifiers() & Qt.ControlModifier:
            self.select_all_visible()
        else:
            super().keyPressEvent(e)

    def _load_settings(self):
        geo = self.settings.value("geometry")
        if geo:
            self.restoreGeometry(geo)
        folder = self.settings.value("last_folder", "")
        if folder:
            self.path_edit.setText(folder)
        idx = int(self.settings.value("format_index", 0))
        self.format_combo.setCurrentIndex(max(0, min(idx,
                                   self.format_combo.count() - 1)))
        self.chk_recursive.setChecked(
            self.settings.value("recursive", "true") == "true")

    def closeEvent(self, e):
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("last_folder", self.path_edit.text().strip())
        self.settings.setValue("last_output",
                               self.outdir.name if self.outdir else "")
        self.settings.setValue("format_index", self.format_combo.currentIndex())
        self.settings.setValue(
            "recursive", "true" if self.chk_recursive.isChecked() else "false")
        if self.worker and self.worker.isRunning():
            self.worker.cancelled = True
            self.worker.wait(3000)
        if self.dedup_worker and self.dedup_worker.isRunning():
            self.dedup_worker.wait(3000)
        if self.aesthetic_worker and self.aesthetic_worker.isRunning():
            self.aesthetic_worker.cancel()
            self.aesthetic_worker.wait(3000)
        super().closeEvent(e)

    # ---------------------------------------------------------- 拖动

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            for u in e.mimeData().urls():
                if u.isLocalFile() and Path(u.toLocalFile()).is_dir():
                    e.acceptProposedAction()
                    return
        e.ignore()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            p = Path(u.toLocalFile())
            if p.is_dir():
                self.path_edit.setText(str(p))
                break

    # ---------------------------------------------------------- 扫描

    def choose_folder(self):
        start = self.path_edit.text().strip()
        if not Path(start).is_dir():
            start = str(Path.home() / "Pictures")
        folder = QFileDialog.getExistingDirectory(
            self, i18n.t("choose_folder_title"), start,
            QFileDialog.ShowDirsOnly | QFileDialog.DontResolveSymlinks)
        if folder:
            self.path_edit.setText(str(Path(folder)))

    def _current_exts(self):
        key = FORMAT_PRESETS[self.format_combo.currentIndex()][0]
        if key is None:
            return None
        if key == "raw":
            return cull.RAW_EXTS
        if key == "raw+jpg":
            return cull.RAW_EXTS | cull.JPEG_EXTS
        if key == "jpg":
            return cull.JPEG_EXTS
        if key == "heif":
            return cull.HEIF_EXTS
        return None

    def start_scan(self):
        folder = self.path_edit.text().strip().strip('"')
        if not folder or not Path(folder).is_dir():
            QMessageBox.warning(self, i18n.t("app_name"),
                                i18n.t("scan_no_folder"))
            return
        if self.worker and self.worker.isRunning():
            return

        stamp = time.strftime("%Y%m%d_%H%M%S")
        outdir = OUT_ROOT / f"{Path(folder).name}_{stamp}"
        outdir.mkdir(parents=True, exist_ok=True)

        self.scan_started = time.time()
        self.scan_total = 0
        self.btn_scan.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.btn_browse.setEnabled(False)
        self.progress.show()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setFormat(i18n.t("progress_counting"))
        self.statusBar().showMessage(
            i18n.t("status_scanning", folder=folder))

        self.worker = ScanWorker(
            folder, self._current_exts(), self.chk_recursive.isChecked(),
            self.spin_limit.value(), 30, outdir)
        self.worker.progress.connect(self.on_scan_progress)
        self.worker.done.connect(self.on_scan_done)
        self.worker.failed.connect(self.on_scan_failed)
        self.worker.start()

    def cancel_scan(self):
        if self.worker and self.worker.isRunning():
            self.worker.cancelled = True
            self.btn_cancel.setEnabled(False)
            self.statusBar().showMessage(i18n.t("status_stopping"))

    def on_scan_progress(self, i, total, name, detail):
        self.scan_total = total
        pct = int(i / total * 100) if total else 0
        self.progress.setValue(pct)
        elapsed = time.time() - self.scan_started
        eta = (elapsed / i) * (total - i) if i else 0
        self.progress.setFormat(i18n.t(
            "progress_fmt", i=i, total=total,
            elapsed=fmt_dur(elapsed), eta=fmt_dur(eta)))
        if isinstance(detail, dict):
            msg = f"{name}  " + i18n.t("card_sharp",
                                       v=f"{detail['sharp']:.0f}")
        else:
            msg = f"{name}  {i18n.scan_message(detail)}"
        self.statusBar().showMessage(msg)

    def on_scan_done(self, res):
        self.btn_scan.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.btn_browse.setEnabled(True)
        self.progress.setValue(100)
        self.progress.setFormat(i18n.t("progress_done"))

        if res.get("error"):
            self.progress.hide()
            QMessageBox.warning(self, i18n.t("app_name"),
                                i18n.scan_message(res["error"]))
            return
        if res.get("cancelled") and not res.get("records"):
            self.progress.hide()
            self.statusBar().showMessage(i18n.t("status_cancelled"))
            return

        n = len(res["records"])
        skipped = len(res.get("skipped", []))
        self.statusBar().showMessage(
            i18n.t("status_scan_done", n=n)
            + (i18n.t("status_scan_skipped", n=skipped) if skipped else ""))
        QTimer.singleShot(1800, self.progress.hide)
        self.load_output(res["out_dir"])
        self._refresh_output_combo(select=Path(res["out_dir"]).name)

    def on_scan_failed(self, msg):
        self.btn_scan.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.btn_browse.setEnabled(True)
        self.progress.hide()
        QMessageBox.critical(self, i18n.t("app_name"),
                             i18n.t("scan_failed_msg", msg=msg))
        self.statusBar().showMessage(i18n.t("status_scan_failed"))

    # ---------------------------------------------------------- 加载结果

    def load_output(self, outdir):
        outdir = Path(outdir)
        rows = load_results(outdir)
        if rows is None:
            self.show_empty(True)
            return
        self.outdir = outdir
        self.records = rows
        self.by_path = {r["path"]: r for r in rows}
        self.decisions = load_decisions(outdir)
        self.dup_groups, self.dup_map = load_dup_groups(outdir)
        self.themes = _load_json(outdir / "themes.json", {})
        self.aesthetics = _load_json(outdir / "aesthetics.json", {})
        for r in self.records:
            t = self.themes.get(r["path"]) or {}
            r["theme"] = t.get("theme", "")
            r["theme_score"] = t.get("score", 0)
            try:
                r["aesthetic"] = float(self.aesthetics.get(r["path"], 0) or 0)
            except (TypeError, ValueError):
                r["aesthetic"] = 0.0
            r["dup"] = self.dup_map.get(r["path"]) == "dup"
            r["dup_keep"] = self.dup_map.get(r["path"]) == "keep"
            r["decision"] = self.decisions.get(r["path"], "")

        aes = sorted(r["aesthetic"] for r in self.records if r["aesthetic"] > 0)
        self.aes_threshold = aes[int(len(aes) * 0.10)] if aes else 0.0
        self._update_theme_combo()
        self.show_empty(False)
        self.rebuild()
        self._refresh_output_combo(select=outdir.name)

    def show_empty(self, empty):
        self.view.setVisible(not empty)
        self.empty.setVisible(empty)

    def refresh_results(self):
        if self.outdir:
            self.load_output(self.outdir)
            self.statusBar().showMessage(i18n.t("status_refreshed"))
        else:
            out = latest_output()
            if out:
                self.load_output(out)

    def _refresh_output_combo(self, select=None):
        self.output_combo.blockSignals(True)
        self.output_combo.clear()
        for it in list_outputs():
            d = datetime.fromtimestamp(it["mtime"])
            self.output_combo.addItem(
                f"{it['output']} · {i18n.t('header_count', n=it['records'])}"
                f" · {d:%H:%M}", it["output"])
        want = select or (self.outdir.name if self.outdir else "")
        for i in range(self.output_combo.count()):
            if self.output_combo.itemData(i) == want:
                self.output_combo.setCurrentIndex(i)
                break
        self.output_combo.blockSignals(False)

    def on_output_combo(self, idx):
        name = self.output_combo.itemData(idx)
        if name:
            self.load_output(OUT_ROOT / name)

    def _update_theme_combo(self):
        themes = sorted({r.get("theme", "") for r in self.records if r.get("theme")})
        self.theme_combo.blockSignals(True)
        self.theme_combo.clear()
        self.theme_combo.addItem(i18n.t("theme_all"), "")
        if any(not r.get("theme") for r in self.records) and self.themes:
            self.theme_combo.addItem(i18n.t("theme_none"), "__none__")
        for name in themes:
            self.theme_combo.addItem(i18n.theme_name(name), name)
        self.theme_combo.setEnabled(bool(themes))
        self.theme_combo.setVisible(bool(themes))
        self.theme_combo.blockSignals(False)

    # ---------------------------------------------------------- 可见列表

    def record_by_path(self, path):
        return self.by_path.get(path)

    def _visible_list(self):
        q = self.search.strip().lower()
        out = []
        for r in self.records:
            flags = set(r.get("flags") or [])
            f = self.filter
            if f == "quality" and not flags & QUALITY_FLAGS:
                continue
            if f == "exposure" and not flags & EXPOSURE_FLAGS:
                continue
            if f == "aesthetic_low":
                aes = r.get("aesthetic") or 0
                if not (aes > 0 and aes <= self.aes_threshold):
                    continue
            if f in ("warn", "ok") and r.get("level") != f:
                continue
            if f in ("keep", "reject") and r.get("decision") != f:
                continue
            if f == "dup" and not (r.get("dup") or r.get("dup_keep")):
                continue
            if f == "manual" and not (r.get("decision") == "reject"
                                      and not r.get("dup")):
                continue
            if self.theme_filter:
                if self.theme_filter == "__none__":
                    if r.get("theme"):
                        continue
                elif r.get("theme") != self.theme_filter:
                    continue
            if q:
                hay = f"{r['name']} {r['lens']} {r['path']} {r['session']}".lower()
                if q not in hay:
                    continue
            out.append(r)

        s = self.sort

        def key(r):
            if s == "sharp":
                return -r.get("sharp", 0)
            if s == "pct":
                return -r.get("pct", 0)
            if s == "aesthetic":
                v = r.get("aesthetic") or 0
                return v if v > 0 else float("inf")
            if s == "aesthetic_desc":
                v = r.get("aesthetic") or 0
                return -v if v > 0 else float("-inf")
            if s == "name":
                return r.get("name", "").lower()
            return r.get("time", "")

        out.sort(key=key)

        if self.group:
            if self.group == "date":
                gkey = lambda r: (r.get("time") or "")[:10] or i18n.t("unknown_date")
            elif self.group == "session":
                gkey = lambda r: r.get("session") or i18n.t("unknown_session")
            else:
                gkey = lambda r: r.get("theme") or i18n.t("theme_none")
            out.sort(key=lambda r: (gkey(r), key(r)))
        return out

    def rebuild(self):
        vis = self._visible_list()
        self._visible = vis
        items = []
        if self.group and vis:
            if self.group == "date":
                gkey = lambda r: (r.get("time") or "")[:10] or i18n.t("unknown_date")
            elif self.group == "session":
                gkey = lambda r: (i18n.t("info_session", s=r["session"])
                                  if r.get("session")
                                  else i18n.t("unknown_session"))
            else:
                gkey = lambda r: (i18n.theme_name(r.get("theme"))
                                  if r.get("theme")
                                  else i18n.t("theme_none"))
            last = None
            for r in vis:
                g = gkey(r)
                if g != last:
                    items.append({"header": g, "width": max(
                        300, self.view.viewport().width() - 40),
                        "count": sum(1 for x in vis if gkey(x) == g)})
                    last = g
                items.append(r)
        else:
            items = vis

        self.model.set_items(items)
        self._clear_selection()
        self.view.doItemsLayout()
        self._update_stats()
        if vis:
            self.empty.hide()
            self.view.show()
        hint = ""
        if self.records:
            hint = i18n.t("hint_show", n=len(vis))
            if self.group:
                hint = i18n.t("hint_grouped", n=len(vis))
        self.hint.setText(hint)
        self._update_actions()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "view"):
            self.view.doItemsLayout()
        if self.group and self._visible and hasattr(self, "_resize_timer"):
            self._resize_timer.start(120)

    def _update_stats(self):
        c = {"total": len(self.records), "ok": 0, "warn": 0, "bad": 0,
             "quality": 0, "exposure": 0, "dup": 0, "dupKeep": 0,
             "keep": 0, "reject": 0, "manualReject": 0, "dupReject": 0}
        for r in self.records:
            lv = r.get("level")
            if lv == "bad":
                c["bad"] += 1
            elif lv == "warn":
                c["warn"] += 1
            else:
                c["ok"] += 1
            fl = set(r.get("flags") or [])
            if fl & QUALITY_FLAGS:
                c["quality"] += 1
            if fl & EXPOSURE_FLAGS:
                c["exposure"] += 1
            if r.get("dup"):
                c["dup"] += 1
            if r.get("dup_keep"):
                c["dupKeep"] += 1
            d = r.get("decision")
            if d == "keep":
                c["keep"] += 1
            elif d == "reject":
                c["reject"] += 1
                if r.get("dup"):
                    c["dupReject"] += 1
                else:
                    c["manualReject"] += 1

        counts = {
            "all": c["total"], "quality": c["quality"],
            "exposure": c["exposure"],
            "aesthetic_low": sum(
                1 for r in self.records
                if 0 < (r.get("aesthetic") or 0) <= self.aes_threshold),
            "warn": c["warn"], "ok": c["ok"],
            "keep": c["keep"], "reject": c["reject"], "dup": c["dup"],
            "manual": c["manualReject"],
        }
        label_keys = dict(FILTERS)
        for key, b in self.filter_buttons.items():
            b.setText(f"{i18n.t(label_keys[key])} {counts.get(key, 0)}")

        out = self.outdir.name if self.outdir else ""
        self.stats.setText(i18n.t(
            "stats_html", total=c["total"], quality=c["quality"],
            exposure=c["exposure"], bad=c["bad"], warn=c["warn"], ok=c["ok"],
            dup=c["dup"], dup_keep=c["dupKeep"], keep=c["keep"],
            reject=c["reject"], dup_reject=c["dupReject"],
            manual_reject=c["manualReject"], out=out))

    # ---------------------------------------------------------- 选择与决策

    def _selected_records(self):
        rows = sorted(idx.row() for idx in self.view.selectionModel().selectedIndexes())
        out = []
        for row in rows:
            if 0 <= row < len(self.model.items):
                it = self.model.items[row]
                if not it.get("header"):
                    out.append(it)
        return out

    def _clear_selection(self):
        self.view.clearSelection()
        self.selected_paths.clear()

    def on_selection(self, *_):
        self.selected_paths = {r["path"] for r in self._selected_records()}
        self._update_actions()

    def _update_actions(self):
        recs = self._selected_records()
        has = bool(recs)
        multi = len(recs) > 1
        for b in (self.btn_preview, self.btn_keep, self.btn_reject,
                  self.btn_open, self.btn_reveal, self.btn_delete):
            b.setEnabled(has)
        if multi:
            self.btn_preview.setText(
                i18n.t("btn_preview_n", n=len(recs)))
            self.btn_open.setEnabled(True)
            self.btn_reveal.setEnabled(True)
        else:
            self.btn_preview.setText(i18n.t("btn_preview"))

    def apply_decision(self, path, decision, toggle=True):
        rec = self.by_path.get(path)
        if rec is None:
            return
        if toggle and rec.get("decision") == decision:
            decision = ""   # 再点一次取消
        if decision:
            self.decisions[path] = decision
        else:
            self.decisions.pop(path, None)
        rec["decision"] = decision
        changed = [path]

        # 点「保留」时，同重复组里的其他照片自动标记淘汰
        if decision == "keep":
            for g in self.dup_groups:
                if path in g["members"]:
                    for p in g["members"]:
                        if p == path:
                            continue
                        other = self.by_path.get(p)
                        if other is None or other.get("decision") == "keep":
                            continue
                        self.decisions[p] = "reject"
                        other["decision"] = "reject"
                        changed.append(p)
                    break

        if self.outdir:
            save_decisions(self.outdir, self.decisions)
        if self.filter in ("keep", "reject", "manual"):
            self.rebuild()
        else:
            self.model.refresh_paths(changed)
        self._update_stats()
        self._update_actions()

    def decide_selected(self, decision):
        recs = self._selected_records()
        if not recs:
            return
        for r in recs:
            self.apply_decision(r["path"], decision, toggle=False)
        state = ("state_keep" if decision == "keep" else
                 ("state_reject" if decision == "reject" else "state_clear"))
        self.statusBar().showMessage(i18n.t(
            "status_marked", n=len(recs), state=i18n.t(state)))

    def select_all_visible(self):
        sel = self.view.selectionModel()
        sel.clearSelection()
        if self.model.rowCount() == 0:
            return
        # 一次选中整个区间，比逐个 select 快；表头行不可选，会被跳过
        first, last = 0, self.model.rowCount() - 1
        sel.select(QItemSelection(self.model.index(first),
                                  self.model.index(last)),
                   QItemSelectionModel.Select)
        self._update_actions()

    def on_filter(self, btn):
        self.filter = btn.property("filterKey")
        self.rebuild()

    def on_search(self, text):
        self.search = text
        self._search_timer.start(180)

    def on_sort(self, idx):
        self.sort = self.sort_combo.itemData(idx)
        self.rebuild()

    def on_group(self, idx):
        self.group = self.group_combo.itemData(idx)
        self.rebuild()

    def on_theme(self, idx):
        self.theme_filter = self.theme_combo.itemData(idx) or ""
        self.rebuild()

    # ---------------------------------------------------------- 预览 / 打开

    def open_preview(self):
        if not self.outdir:
            return
        recs = self._selected_records()
        if not recs and self._visible:
            recs = [self._visible[0]]
        if not recs:
            return
        paths = [r["path"] for r in self._visible]
        if len(recs) == 1:
            start = recs[0]["path"]
        else:
            start = recs[0]["path"]
        if not paths:
            paths = [start]
        self.preview_dialog = PreviewDialog(self, paths, start)
        self.preview_dialog.show()

    def open_selected(self):
        recs = self._selected_records()
        if len(recs) == 1:
            p = recs[0]["path"]
            if Path(p).exists():
                os.startfile(p)
        else:
            for r in recs:
                if Path(r["path"]).exists():
                    os.startfile(r["path"])

    def reveal_selected(self):
        recs = self._selected_records()
        if not recs:
            return
        import subprocess
        p = recs[0]["path"]
        if Path(p).exists():
            subprocess.Popen(["explorer", f"/select,{p}"])

    def open_report_dir(self):
        if not self.outdir:
            return
        import subprocess
        rep = self.outdir / "report.csv"
        if rep.exists():
            subprocess.Popen(["explorer", f"/select,{rep}"])
        else:
            subprocess.Popen(["explorer", str(self.outdir)])

    def show_context_menu(self, pos):
        idx = self.view.indexAt(pos)
        if idx.isValid():
            it = idx.data(ROW_ROLE)
            if it and not it.get("header") and not self.view.selectionModel().isSelected(idx):
                self.view.selectionModel().select(
                    idx, QItemSelectionModel.ClearAndSelect)
        recs = self._selected_records()
        if not recs:
            return
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        if len(recs) == 1:
            m.addAction(i18n.t("ctx_preview"), self.open_preview)
            m.addAction(i18n.t("ctx_open"), self.open_selected)
            m.addAction(i18n.t("ctx_reveal"), self.reveal_selected)
            m.addSeparator()
        m.addAction(i18n.t("ctx_keep"), lambda: self.decide_selected("keep"))
        m.addAction(i18n.t("ctx_reject"),
                    lambda: self.decide_selected("reject"))
        m.addAction(i18n.t("ctx_clear"), lambda: self.decide_selected(""))
        m.addSeparator()
        m.addAction(i18n.t("ctx_trash", n=len(recs)), self.delete_selected)
        m.exec(self.view.viewport().mapToGlobal(pos))

    # ---------------------------------------------------------- 删除 / 去重

    def delete_selected(self, recs=None):
        if not self.outdir:
            return
        recs = recs or self._selected_records()
        if not recs:
            return
        if self.preview_dialog is not None:
            self.preview_dialog.close()
            self.preview_dialog = None
        n = len(recs)
        ans = QMessageBox.question(
            self, i18n.t("app_name"),
            i18n.t("delete_confirm", n=n),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ans != QMessageBox.Yes:
            return
        try:
            gone, errors = trash_files(
                self.outdir, [r["path"] for r in recs], self.records)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, i18n.t("app_name"), str(e))
            return
        self.load_output(self.outdir)
        msg = i18n.t("delete_done", n=len(gone))
        if errors:
            msg += i18n.t("delete_failed", n=len(errors))
        self.statusBar().showMessage(msg)

    def run_dedup(self):
        if not self.records:
            QMessageBox.information(self, i18n.t("app_name"),
                                    i18n.t("dedup_none"))
            return
        if self.dedup_worker and self.dedup_worker.isRunning():
            return
        ans = QMessageBox.question(
            self, i18n.t("app_name"), i18n.t("dedup_confirm"),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if ans != QMessageBox.Yes:
            return
        self.btn_dedup.setEnabled(False)
        self.btn_dedup.setText(i18n.t("dup_running"))
        thr = int(self.dup_combo.currentData())
        self.dedup_worker = DedupWorker(self.outdir, self.records, thr)
        self.dedup_worker.done.connect(self.on_dedup_done)
        self.dedup_worker.failed.connect(self.on_dedup_failed)
        self.dedup_worker.start()

    def on_dedup_done(self, res):
        self.btn_dedup.setEnabled(True)
        self.btn_dedup.setText(i18n.t("dup_btn"))
        self.statusBar().showMessage(i18n.t(
            "dedup_done", groups=res["groups"], marked=res["marked"]))
        self.load_output(self.outdir)

    def on_dedup_failed(self, msg):
        self.btn_dedup.setEnabled(True)
        self.btn_dedup.setText(i18n.t("dup_btn"))
        QMessageBox.critical(self, i18n.t("app_name"),
                             i18n.t("dedup_failed", msg=msg))

    # ---------------------------------------------------------- 审美打分

    def _aesthetic_model_dir(self):
        candidates = [
            self.settings.value("model_dir", ""),
            os.environ.get("PHOTO_MODELS_DIR", ""),
            str(cull.default_model_root()),
        ]
        for cand in candidates:
            if valid_model_dir(cand):
                return str(Path(cand))
        start = next((str(c) for c in candidates
                      if c and Path(c).exists()), str(Path.home()))
        while True:
            d = QFileDialog.getExistingDirectory(
                self, i18n.t("choose_model_folder_title"), start,
                QFileDialog.ShowDirsOnly | QFileDialog.DontResolveSymlinks)
            if not d:
                return ""
            if valid_model_dir(d):
                self.settings.setValue("model_dir", d)
                return d
            QMessageBox.warning(self, i18n.t("app_name"),
                                i18n.t("model_dir_invalid"))
            start = d

    def run_aesthetic(self):
        if not self.outdir or not self.records:
            QMessageBox.information(self, i18n.t("app_name"),
                                    i18n.t("dedup_none"))
            return
        if self.aesthetic_worker and self.aesthetic_worker.isRunning():
            return
        missing = [r for r in self.records
                   if r["path"] not in self.aesthetics]
        if not missing:
            QMessageBox.information(
                self, i18n.t("app_name"),
                i18n.t("aesthetic_up_to_date", n=len(self.records)))
            return
        python = find_aesthetic_python()
        script = aesthetic_script_path()
        if not python or not script.exists():
            QMessageBox.warning(self, i18n.t("app_name"),
                                i18n.t("aesthetic_no_python"))
            return
        model_dir = self._aesthetic_model_dir()
        if not model_dir:
            return

        self.aes_started = time.time()
        self.btn_aesthetic.setEnabled(False)
        self.btn_aesthetic.setText(i18n.t("aesthetic_running"))
        self.progress.show()
        self.progress.setRange(0, 0)
        self.progress.setFormat(i18n.t("aesthetic_loading"))
        self.statusBar().showMessage(
            i18n.t("status_scoring", n=len(missing)))
        self.aesthetic_worker = AestheticWorker(
            self.outdir, python, script, model_dir)
        self.aesthetic_worker.progress.connect(self.on_aesthetic_progress)
        self.aesthetic_worker.done.connect(self.on_aesthetic_done)
        self.aesthetic_worker.failed.connect(self.on_aesthetic_failed)
        self.aesthetic_worker.start()

    def on_aesthetic_progress(self, done, total):
        if total <= 0:
            self.progress.setRange(0, 1)
            self.progress.setValue(0)
            return
        self.progress.setRange(0, total)
        self.progress.setValue(done)
        elapsed = time.time() - self.aes_started
        self.progress.setFormat(i18n.t(
            "aesthetic_progress_fmt", done=done, total=total,
            elapsed=fmt_dur(elapsed)))

    def on_aesthetic_done(self, res):
        self.btn_aesthetic.setEnabled(True)
        self.btn_aesthetic.setText(i18n.t("aesthetic_btn"))
        self.progress.setRange(0, 1)
        self.progress.setValue(1)
        self.progress.setFormat(i18n.t("progress_done"))
        QTimer.singleShot(1800, self.progress.hide)
        self.statusBar().showMessage(i18n.t(
            "aesthetic_done", new=res.get("new", 0),
            total=res.get("total", 0)))
        if self.outdir:
            self.load_output(self.outdir)

    def on_aesthetic_failed(self, msg):
        self.btn_aesthetic.setEnabled(True)
        self.btn_aesthetic.setText(i18n.t("aesthetic_btn"))
        self.progress.hide()
        if msg == "cancelled":
            self.statusBar().showMessage(i18n.t("status_cancelled"))
            return
        QMessageBox.critical(self, i18n.t("app_name"),
                             i18n.t("aesthetic_failed", msg=msg))


def fmt_dur(sec):
    sec = max(0, int(round(sec or 0)))
    h, m, s = sec // 3600, (sec % 3600) // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


# ------------------------------------------------------------ 启动

def pick_language():
    """CLI --lang > CULLBENCH_LANG > saved setting > system locale."""
    forced = None
    for i, a in enumerate(sys.argv):
        if a == "--lang" and i + 1 < len(sys.argv):
            forced = sys.argv[i + 1]
        elif a.startswith("--lang="):
            forced = a.split("=", 1)[1]
    env = (os.environ.get("CULLBENCH_LANG")
           or os.environ.get("SELECTION_DESK_LANG"))
    saved = QSettings("SelectionDesk", "SelectionDesk").value("language", "")
    for cand in (forced, env, saved):
        if not cand:
            continue
        value = str(cand).strip().lower()
        if value.startswith("zh"):
            return "zh"
        if value.startswith("en"):
            return "en"
    return "zh" if QLocale.system().name().lower().startswith("zh") else "en"


def main():
    # 打包自检：--check 图片 --shot 输出.jpg —— 验证冻结后的 RAW/HEIF 解码
    if "--check" in sys.argv:
        i = sys.argv.index("--check")
        src = Path(sys.argv[i + 1])
        out = None
        if "--shot" in sys.argv:
            out = Path(sys.argv[sys.argv.index("--shot") + 1])
        img, ex = cull.load_photo(src)
        logging.info("check %s -> %s", src, img.size if img else None)
        if img is not None and out is not None:
            img.thumbnail((900, 900))
            img.convert("RGB").save(out, "JPEG", quality=90)
            sys.exit(0)
        sys.exit(0 if img is not None else 1)

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("SelectionDesk")
    i18n.set_language(pick_language())
    app.setFont(ui_font(9))
    for _base in (BASE, Path(getattr(sys, "_MEIPASS", BASE))):
        icon_path = _base / "app.ico"
        if icon_path.exists():
            app.setWindowIcon(QIcon(str(icon_path)))
            break

    win = MainWindow()

    shot = None
    open_dir = None
    group = None
    for i, a in enumerate(sys.argv):
        if a == "--shot" and i + 1 < len(sys.argv):
            shot = sys.argv[i + 1]
        if a == "--open" and i + 1 < len(sys.argv):
            open_dir = sys.argv[i + 1]
        if a == "--group" and i + 1 < len(sys.argv):
            group = sys.argv[i + 1]
    if open_dir and (Path(open_dir) / "report.csv").exists():
        win.load_output(Path(open_dir))
    if group:
        for i in range(win.group_combo.count()):
            if win.group_combo.itemData(i) == group:
                win.group_combo.setCurrentIndex(i)
                break
    win.show()

    if shot:
        def grab():
            ok = win.grab().save(shot)
            logging.info("screenshot %s -> %s", shot, ok)
            app.quit()
        QTimer.singleShot(2200, grab)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
