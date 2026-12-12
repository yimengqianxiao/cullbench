import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import i18n  # noqa: E402


def test_every_key_has_both_languages():
    missing = [key for key, entry in i18n.STRINGS.items()
               if not entry.get("en") or not entry.get("zh")]
    assert not missing, missing


def test_literal_keys_used_by_gui_exist():
    root = Path(__file__).resolve().parents[1]
    source = (root / "selection_desk.py").read_text(encoding="utf-8")
    used = set(re.findall(r'i18n\.t\(\s*"([a-z_]+)"\s*[,)]', source))
    missing = sorted(used - set(i18n.STRINGS))
    assert not missing, missing


def test_language_switch():
    i18n.set_language("en")
    assert i18n.t("btn_keep") == "Keep (K)"
    assert i18n.flag_name("高光溢出") == "Blown highlights"
    assert i18n.theme_name("自然风景") == "Landscape"

    i18n.set_language("zh")
    assert i18n.t("btn_keep") == "保留 (K)"
    assert i18n.flag_name("高光溢出") == "高光溢出"
    assert i18n.theme_name("自然风景") == "自然风景"
