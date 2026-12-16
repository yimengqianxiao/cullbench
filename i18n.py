#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CullBench 界面文案 / CullBench UI strings (English · 简体中文).

This is a display-only layer: the on-disk data model stays language-neutral.
`report.csv` keeps its Chinese column names and flag values, and `themes.json`
keeps the Chinese theme labels emitted by classify_themes.py. The GUI maps those
canonical values to localized names when rendering.

Usage:
    import i18n
    i18n.set_language("en")
    i18n.t("btn_keep")            # "Keep (K)"
    i18n.flag_name("高光溢出")     # "Blown highlights"
"""

LANGS = ("en", "zh")

LANG = "en"

# 键名 → {"en": ..., "zh": ...}
STRINGS = {
    "app_name": {"en": "CullBench", "zh": "选片台"},
    "window_preview": {"en": "CullBench — Preview", "zh": "选片台 — 预览"},
    "language": {"en": "Language", "zh": "语言"},

    # ---------------------------------------------------------- 扫描栏
    "path_placeholder": {
        "en": "Photo folder — click “Choose folder…” or drag a folder into the window",
        "zh": "照片文件夹 —— 点「选择文件夹…」或把文件夹拖进窗口"},
    "browse": {"en": "Choose folder…", "zh": "选择文件夹…"},
    "browse_tip": {"en": "Pick the folder that contains your photos",
                   "zh": "用系统对话框选择照片所在文件夹"},
    "format_tip": {"en": "Supported: {exts}", "zh": "支持：{exts}"},
    "recursive": {"en": "Include subfolders", "zh": "包含子目录"},
    "limit_all": {"en": "All", "zh": "全部"},
    "limit_tip": {
        "en": "Only process the first N photos; 0 means all (useful for a trial run)",
        "zh": "只处理前 N 张，0 表示全部（抽样试跑用）"},
    "scan": {"en": "Start scan", "zh": "开始扫描"},
    "cancel": {"en": "Cancel", "zh": "取消"},
    "lbl_folder": {"en": "Folder", "zh": "文件夹"},
    "lbl_format": {"en": "Format", "zh": "格式"},
    "lbl_sample": {"en": "Sample", "zh": "抽样"},

    "fmt_all": {"en": "All supported formats", "zh": "全部支持格式"},
    "fmt_raw": {"en": "RAW only", "zh": "仅 RAW"},
    "fmt_raw_jpg": {"en": "RAW + JPEG", "zh": "RAW + JPEG"},
    "fmt_jpg": {"en": "JPEG only", "zh": "仅 JPEG"},
    "fmt_heif": {"en": "HEIF / HEIC", "zh": "HEIF / HEIC"},

    # ---------------------------------------------------------- 进度 / 状态
    "progress_prep": {"en": "Preparing…", "zh": "准备中…"},
    "progress_counting": {"en": "Counting files…", "zh": "正在统计文件…"},
    "progress_done": {"en": "Done", "zh": "完成"},
    "progress_fmt": {"en": "{i}/{total}  elapsed {elapsed}  left {eta}",
                     "zh": "{i}/{total}  已用 {elapsed}  剩余 {eta}"},
    "status_scanning": {"en": "Scanning {folder} …", "zh": "扫描 {folder} …"},
    "status_stopping": {"en": "Stopping…", "zh": "正在停止…"},
    "status_cancelled": {"en": "Scan cancelled", "zh": "扫描已取消"},
    "status_scan_done": {"en": "Scan complete: {n} photos",
                         "zh": "扫描完成：{n} 张"},
    "status_scan_skipped": {"en": " · skipped {n}", "zh": "，跳过 {n} 张"},
    "status_scan_failed": {"en": "Scan failed", "zh": "扫描失败"},
    "scan_failed_msg": {"en": "Scan failed: {msg}", "zh": "扫描失败：{msg}"},
    "scan_no_folder": {"en": "Please choose an existing photo folder first.",
                       "zh": "请先选择一个存在的照片文件夹。"},
    "status_ready": {"en": "Ready", "zh": "就绪"},
    "status_refreshed": {"en": "Refreshed", "zh": "已刷新"},
    "status_marked": {"en": "Marked {n} photos as {state}",
                      "zh": "已标记 {n} 张为{state}"},
    "state_keep": {"en": "kept", "zh": "保留"},
    "state_reject": {"en": "rejected", "zh": "淘汰"},
    "state_clear": {"en": "unmarked", "zh": "未标记"},

    # ---------------------------------------------------------- 搜索 / 筛选
    "search_placeholder": {"en": "Search file name / lens / folder",
                           "zh": "搜索文件名 / 镜头 / 文件夹"},
    "filter_all": {"en": "All", "zh": "全部"},
    "filter_quality": {"en": "Quality", "zh": "质量问题"},
    "filter_exposure": {"en": "Exposure", "zh": "曝光问题"},
    "filter_aesthetic_low": {"en": "Low aesthetic", "zh": "审美偏低"},
    "filter_aesthetic_low_tip": {
        "en": "Lowest 10% by LAION aesthetic score, for reference only",
        "zh": "LAION 审美分最低的 10%，仅作参考"},
    "filter_warn": {"en": "Watch", "zh": "留意"},
    "filter_ok": {"en": "Good", "zh": "正常"},
    "filter_keep": {"en": "Kept", "zh": "已保留"},
    "filter_reject": {"en": "Rejected", "zh": "已淘汰"},
    "filter_dup": {"en": "Duplicates", "zh": "重复组"},
    "filter_manual": {"en": "Manual rejects", "zh": "手动淘汰"},

    "sort_tip": {"en": "Sort order", "zh": "排序方式"},
    "sort_time": {"en": "By capture time", "zh": "按拍摄时间"},
    "sort_sharp": {"en": "By sharpness", "zh": "按锐度"},
    "sort_pct": {"en": "By session percentile", "zh": "按组内百分位"},
    "sort_aes": {"en": "Aesthetic (low → high)", "zh": "按审美分（低→高）"},
    "sort_aes_desc": {"en": "Aesthetic (high → low)", "zh": "按审美分（高→低）"},
    "sort_name": {"en": "By file name", "zh": "按文件名"},
    "group_none": {"en": "No grouping", "zh": "不分组"},
    "group_date": {"en": "Group by date", "zh": "按日期分组"},
    "group_session": {"en": "Group by session", "zh": "按场次分组"},
    "theme_all": {"en": "All themes", "zh": "全部主题"},
    "theme_none": {"en": "Uncategorized", "zh": "未分类"},
    "unknown_date": {"en": "Unknown date", "zh": "未知日期"},
    "unknown_session": {"en": "Unknown session", "zh": "未知场次"},

    # ---------------------------------------------------------- 工具栏
    "dup_strict": {"en": "Strict", "zh": "严格"},
    "dup_standard": {"en": "Standard", "zh": "标准"},
    "dup_loose": {"en": "Loose", "zh": "宽松"},
    "dup_btn": {"en": "Find duplicates", "zh": "查找重复"},
    "dup_tip": {
        "en": "Group similar photos within 30 s; keep the sharpest in each group and mark the rest rejected",
        "zh": "30 秒内相似照片分组，每组最清晰的保留，其余标记淘汰"},
    "dup_running": {"en": "Checking…", "zh": "检测中…"},
    "aesthetic_btn": {"en": "Score aesthetics", "zh": "计算审美分"},
    "aesthetic_tip": {
        "en": "Run local LAION aesthetic scoring for the current results (requires the optional models)",
        "zh": "为当前结果计算 LAION 审美分（需要可选审美模型）"},
    "aesthetic_running": {"en": "Scoring…", "zh": "打分中…"},
    "aesthetic_loading": {"en": "Loading aesthetic model…",
                          "zh": "正在加载审美模型…"},
    "aesthetic_progress_fmt": {
        "en": "Aesthetics {done}/{total}  elapsed {elapsed}",
        "zh": "审美打分 {done}/{total}  已用 {elapsed}"},
    "status_scoring": {"en": "Scoring aesthetics for {n} photos …",
                       "zh": "正在为 {n} 张照片计算审美分 …"},
    "aesthetic_done": {
        "en": "Aesthetic scoring complete: {new} new, {total} total",
        "zh": "审美分完成：新打分 {new} 张，共 {total} 张"},
    "aesthetic_failed": {"en": "Aesthetic scoring failed: {msg}",
                         "zh": "审美打分失败：{msg}"},
    "aesthetic_up_to_date": {
        "en": "All {n} photos already have aesthetic scores.",
        "zh": "当前 {n} 张照片都已计算过审美分。"},
    "aesthetic_no_python": {
        "en": "Aesthetic scoring needs a Python interpreter with torch and transformers installed (see requirements-models.txt), or set CULLBENCH_PYTHON.",
        "zh": "审美打分需要带 torch 和 transformers 的 Python 环境（见 requirements-models.txt），也可以设置环境变量 CULLBENCH_PYTHON。"},
    "choose_model_folder_title": {
        "en": "Choose the model folder (contains clip-vit-large-patch14 and aesthetic_head.pth)",
        "zh": "选择模型目录（内含 clip-vit-large-patch14 和 aesthetic_head.pth）"},
    "model_dir_invalid": {
        "en": "That folder does not contain clip-vit-large-patch14/ and aesthetic_head.pth. Please choose the model root folder.",
        "zh": "该目录里没有 clip-vit-large-patch14 文件夹和 aesthetic_head.pth，请选择模型根目录。"},
    "select_all": {"en": "Select all shown", "zh": "全选当前筛选"},
    "delete": {"en": "Move to Trash", "zh": "移到回收站"},
    "refresh": {"en": "Refresh results", "zh": "刷新结果"},
    "results": {"en": "Results", "zh": "结果集"},
    "report_dir": {"en": "Report folder", "zh": "报告目录"},

    # ---------------------------------------------------------- 主体 / 提示
    "empty_text": {
        "en": "No results yet. Choose a folder and click “Start scan”, or pick a previous scan from “Results”.",
        "zh": "还没有结果。选择文件夹后点「开始扫描」，或从右上角「结果集」里选一次历史扫描。"},
    "hint_show": {
        "en": "Showing {n} photos · click a thumbnail or press Enter to preview",
        "zh": "当前显示 {n} 张 · 点缩略图或按 Enter 放大预览"},
    "hint_grouped": {"en": "Showing {n} photos · grouped",
                     "zh": "当前显示 {n} 张 · 已分组"},
    "btn_preview": {"en": "Preview (Enter)", "zh": "放大预览 (Enter)"},
    "btn_preview_n": {"en": "Preview ({n} selected)", "zh": "预览（已选 {n}）"},
    "btn_keep": {"en": "Keep (K)", "zh": "保留 (K)"},
    "btn_reject": {"en": "Reject (R)", "zh": "淘汰 (R)"},
    "btn_open": {"en": "Open original", "zh": "打开原图"},
    "btn_reveal": {"en": "Show in folder", "zh": "定位"},
    "close_btn": {"en": "Close (Esc)", "zh": "关闭 (Esc)"},

    "stats_html": {
        "en": "<b>{total}</b> photos&nbsp;·&nbsp;Quality issues <b>{quality}</b>&nbsp;·&nbsp;"
              "Exposure issues <b>{exposure}</b>&nbsp;·&nbsp;"
              "<span style='color:#f85149'>Suspect <b>{bad}</b></span>&nbsp;·&nbsp;"
              "<span style='color:#d29922'>Watch <b>{warn}</b></span>&nbsp;·&nbsp;"
              "<span style='color:#3fb950'>Good <b>{ok}</b></span>&nbsp;·&nbsp;"
              "Duplicates <b>{dup}</b> photos / <b>{dup_keep}</b> groups&nbsp;·&nbsp;"
              "Kept <b>{keep}</b>&nbsp;·&nbsp;Rejected <b>{reject}</b> "
              "(dup {dup_reject} · manual {manual_reject})"
              "&nbsp;&nbsp;<span style='color:#6e7681'>{out}</span>",
        "zh": "共 <b>{total}</b> 张　·　质量问题 <b>{quality}</b>　·　"
              "曝光问题 <b>{exposure}</b>　·　"
              "<span style='color:#f85149'>可疑 <b>{bad}</b></span>　·　"
              "<span style='color:#d29922'>留意 <b>{warn}</b></span>　·　"
              "<span style='color:#3fb950'>正常 <b>{ok}</b></span>　·　"
              "重复 <b>{dup}</b> 张 / <b>{dup_keep}</b> 组　·　"
              "已保留 <b>{keep}</b>　·　已淘汰 <b>{reject}</b>"
              "（重复 {dup_reject} · 手动 {manual_reject}）"
              "　　<span style='color:#6e7681'>{out}</span>"},

    # ---------------------------------------------------------- 卡片
    "card_thumb_missing": {"en": "No thumbnail", "zh": "缩略图缺失"},
    "level_ok": {"en": "Good", "zh": "正常"},
    "level_warn": {"en": "Watch", "zh": "留意"},
    "level_bad": {"en": "Suspect", "zh": "可疑"},
    "card_session": {"en": "Session {s}", "zh": "场次 {s}"},
    "card_sharp": {"en": "Sharpness {v}", "zh": "锐度 {v}"},
    "card_pct": {"en": "Session P{pct}", "zh": "场次 P{pct}"},
    "badge_dup": {"en": "Duplicate", "zh": "重复"},
    "badge_dup_keep": {"en": "Duplicate · best", "zh": "重复·最佳"},
    "card_aesthetic": {"en": "Aesthetic {v}", "zh": "审美 {v}"},
    "info_aesthetic": {"en": "Aesthetic {v}", "zh": "审美分 {v}"},
    "header_count": {"en": "{n} photos", "zh": "{n} 张"},

    # ---------------------------------------------------------- 右键菜单
    "ctx_preview": {"en": "Preview", "zh": "放大预览"},
    "ctx_open": {"en": "Open original", "zh": "打开原图"},
    "ctx_reveal": {"en": "Show in folder", "zh": "在资源管理器中定位"},
    "ctx_keep": {"en": "Keep", "zh": "保留"},
    "ctx_reject": {"en": "Reject", "zh": "淘汰"},
    "ctx_clear": {"en": "Clear mark", "zh": "清除标记"},
    "ctx_trash": {"en": "Move {n} to Trash", "zh": "移到回收站（{n} 张）"},

    # ---------------------------------------------------------- 对话框
    "choose_folder_title": {"en": "Choose photo folder", "zh": "选择照片文件夹"},
    "dedup_none": {"en": "Scan or load results first.", "zh": "先扫描或加载结果。"},
    "dedup_confirm": {
        "en": "Find similar photos within a 30-second window and mark the less sharp photo in each group as rejected?\n\nThis only marks them — originals are not deleted.",
        "zh": "在 30 秒时间窗内找相似照片，把每组里较不清晰的标记为淘汰？\n\n只标记，不会删除原图。"},
    "dedup_done": {
        "en": "Found {groups} duplicate groups; marked {marked} photos as rejected",
        "zh": "找到 {groups} 组重复，已标记 {marked} 张为淘汰"},
    "dedup_failed": {"en": "Duplicate detection failed: {msg}",
                     "zh": "重复检测失败：{msg}"},
    "delete_confirm": {
        "en": "Move the {n} selected photos to Trash?\n\nThey are not permanently deleted and can be restored from the Trash.",
        "zh": "把选中的 {n} 张照片移到回收站？\n\n不会永久删除，之后仍可从回收站还原。"},
    "delete_done": {"en": "Moved {n} photos to Trash", "zh": "已移到回收站 {n} 张"},
    "delete_failed": {"en": ", {n} failed", "zh": "，{n} 张失败"},
    "delete_all_failed": {"en": "All deletions failed: {errs}",
                          "zh": "全部删除失败：{errs}"},
    "crash": {"en": "Program error:\n{v}\n\nSee the log for details.",
              "zh": "程序出错：\n{v}\n\n详见日志。"},

    # ---------------------------------------------------------- 预览窗口
    "prev": {"en": "← Previous", "zh": "← 上一张"},
    "next": {"en": "Next →", "zh": "下一张 →"},
    "preview_loading": {"en": "Generating preview…", "zh": "正在生成预览…"},
    "preview_failed": {"en": "Preview failed: {err}", "zh": "预览生成失败：{err}"},
    "preview_cannot": {"en": "Cannot generate preview", "zh": "无法生成预览"},
    "preview_unknown_error": {"en": "unknown error", "zh": "未知错误"},
    "info_session": {"en": "Session {s}", "zh": "场次 {s}"},
    "info_sharp": {"en": "Sharpness {v} · Session P{pct}",
                   "zh": "锐度 {v} · 场次 P{pct}"},
    "info_highlow": {"en": "Highlights {hi}% · Shadows {lo}%",
                     "zh": "高光 {hi}% · 暗部 {lo}%"},
    "info_aniso": {"en": "Anisotropy {a} · Contrast {c}",
                   "zh": "方向性 {a} · 对比度 {c}"},
    "info_flags": {"en": "Flags: {flags}", "zh": "标记：{flags}"},
    "kept_on": {"en": "Kept ✓", "zh": "已保留 ✓"},
    "rejected_on": {"en": "Rejected ✕", "zh": "已淘汰 ✕"},
}

# report.csv / duplicates 里的标记值 → 英文显示名
FLAG_NAMES = {
    "场次最软": "Softest in session",
    "偏软": "Soft",
    "疑似动态模糊": "Possible motion blur",
    "疑似虚焦": "Possible out-of-focus",
    "高光溢出": "Blown highlights",
    "高光偏多": "Bright highlights",
    "暗部死黑": "Crushed shadows",
    "整体偏暗": "Underexposed",
    "整体偏亮": "Overexposed",
}

# classify_themes.py 写入的主题标签 → 英文显示名
# cull.scan 返回给 GUI 的提示 / 错误值
SCAN_MESSAGES = {
    "找不到可用的预览": "No usable preview found",
    "没有可分析的文件": "No analyzable photos found",
}


THEME_NAMES = {
    "人像": "Portrait",
    "建筑": "Architecture",
    "汽车": "Cars",
    "飞机": "Aircraft",
    "火车": "Trains",
    "艺术/展览": "Art / Exhibition",
    "雕塑/纪念物": "Sculpture / Monument",
    "自然风景": "Landscape",
    "夜景/星空": "Night / Stars",
    "动物/鸟类": "Animals / Birds",
    "美食": "Food",
    "活动/街拍": "Event / Street",
    "静物/物件": "Still life",
    "其他/日常": "Other / Everyday",
}


def set_language(lang):
    global LANG
    lang = (lang or "").lower()
    if lang.startswith("zh"):
        LANG = "zh"
    elif lang.startswith("en"):
        LANG = "en"
    return LANG


def t(key, **kw):
    entry = STRINGS.get(key)
    if not entry:
        return key
    text = entry.get(LANG) or entry.get("en") or key
    if kw:
        try:
            return text.format(**kw)
        except (KeyError, IndexError, ValueError):
            return text
    return text


def flag_name(value):
    if LANG == "zh":
        return value
    return FLAG_NAMES.get(value, value)


def theme_name(value):
    if LANG == "zh":
        return value
    return THEME_NAMES.get(value, value)


def scan_message(value):
    if LANG == "zh":
        return value
    return SCAN_MESSAGES.get(value, value)
