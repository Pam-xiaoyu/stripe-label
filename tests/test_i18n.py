"""i18n：两种语言的键集合必须一致，tr 的回退顺序正确。"""

from stripe_label.i18n import LANGUAGES, keys, language, set_language, tr


def test_key_sets_match():
    from stripe_label.i18n.en import TEXTS as EN
    from stripe_label.i18n.zh_CN import TEXTS as ZH

    assert set(ZH) == set(EN), f"缺失键：{set(ZH) ^ set(EN)}"
    assert keys() == set(ZH)


def test_switch_and_format():
    set_language("en")
    assert language() == "en"
    assert tr("files_title", done=3, total=10) == "Files 3/10"
    set_language("zh_CN")
    assert language() == "zh_CN"
    assert tr("files_title", done=3, total=10) == "文件 3/10"


def test_missing_key_falls_back_to_key_name():
    assert tr("no_such_key") == "no_such_key"


def test_languages_registry():
    assert set(LANGUAGES) == {"zh_CN", "en"}
