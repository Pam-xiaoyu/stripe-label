# -*- coding: utf-8 -*-
"""界面文案的中英切换。`tr(key)` 按 `set_language` 取词；缺失键回退中文再回退键名。
测试保证 zh_CN 与 en 的键集合完全一致。"""

from __future__ import annotations

from .en import TEXTS as _EN
from .zh_CN import TEXTS as _ZH

LANGUAGES = {"zh_CN": "中文", "en": "English"}
_current = "zh_CN"


def language() -> str:
    return _current


def set_language(lang: str) -> None:
    global _current
    if lang not in LANGUAGES:
        raise ValueError(f"未知语言 {lang!r}，可选 {sorted(LANGUAGES)}")
    _current = lang


def tr(key: str, **kw) -> str:
    text = _EN.get(key) if _current == "en" else _ZH.get(key)
    if text is None:
        text = _ZH.get(key, key)
    if kw:
        text = text.format(**kw)
    return text


def keys() -> set[str]:
    return set(_ZH) | set(_EN)
