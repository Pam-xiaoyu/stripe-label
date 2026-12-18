"""自动初值参数：默认值与旧常数一致；偏暗 / 偏粗 / 细线的配方能找回条纹；项目文件写错会报错。"""

import json
import math
from pathlib import Path

import cv2
import numpy as np
import pytest

from stripe_label.core.defs import R_FIT, prep_derivs
from stripe_label.core.doc import _auto_init, _relaxed_prominence, open_document
from stripe_label.core.params import NO_DETECTION_COST, AutoInitParams
from stripe_label.core.project import Project, load_project, save_project, scan_images
from stripe_label.i18n import set_language

from tests.helpers import stripe_scene


def auto_init(g: np.ndarray, prm: AutoInitParams | None = None) -> tuple[np.ndarray, str]:
    prm = prm or AutoInitParams()
    return _auto_init(g.astype(np.float64), prep_derivs(g), None, (6, g.shape[1] - 7), prm)


def coverage(g: np.ndarray, truth: np.ndarray, prm: AutoInitParams) -> tuple[float, float]:
    """(有效列占比, 有效列上的中位误差 px)。"""
    y, _mode = auto_init(g, prm)
    ok = np.isfinite(y)
    return float(ok.mean()), float(np.median(np.abs(y - truth)[ok])) if ok.any() else float("nan")


def dim_recipe(contrast: float) -> AutoInitParams:
    """偏暗：min_contrast 取对比度的六成，prominence 取四分之一。"""
    return AutoInitParams(min_contrast=0.6 * contrast, prominence=0.25 * contrast)


def thick_recipe(fwhm: float) -> AutoInitParams:
    """偏粗：以条纹半高宽 f 为尺度放宽容忍。"""
    return AutoInitParams(max_fwhm=2.5 * fwhm, wide_fwhm=1.5 * fwhm, fit_radius=math.ceil(1.5 * fwhm),
                          refit_radius=math.ceil(fwhm))


# ---- 默认值 ----


def test_defaults_are_the_old_constants() -> None:
    p = AutoInitParams()
    assert p.contrast_scale == 200.0 and NO_DETECTION_COST == 0.3
    assert p.fit_radius == R_FIT and p.prominence == 60.0 and p.max_fwhm == 24.0
    assert p.wide_fwhm == 16.0 and p.thin_fwhm == 2.5 and p.refit_radius == 8
    assert AutoInitParams.from_settings(None) == p
    assert AutoInitParams.from_settings({}) == p
    assert AutoInitParams.from_settings({"auto_init": {"prominence": 30}}) == AutoInitParams(prominence=30.0)


def test_relaxed_prominence_keeps_the_ratio() -> None:
    assert _relaxed_prominence(60.0) == 25.0           # 默认：与旧常数完全相同
    assert _relaxed_prominence(24.0) == 10.0
    assert _relaxed_prominence(120.0) == 25.0           # 门限更严时，宽松重试也不超过 25


def test_default_params_reproduce_the_line_exactly() -> None:
    """默认参数下自动初值的数值锁死：默认值一变，已标数据集的自动初值就变了。"""
    g, _truth = stripe_scene(seed=0)
    y, mode = auto_init(g)
    assert mode == "track" and int(np.isfinite(y).sum()) == 787
    assert y[200] == pytest.approx(146.72930286187818, abs=1e-9)
    assert y[400] == pytest.approx(144.2621312798768, abs=1e-9)
    assert y[600] == pytest.approx(115.31311307433249, abs=1e-9)
    y2, _ = auto_init(g, AutoInitParams())
    assert np.array_equal(y, y2, equal_nan=True)        # 不传参数 = 传默认值


# ---- 配方 ----


@pytest.mark.parametrize("contrast", [40.0, 80.0, 130.0])
def test_dim_recipe_finds_dim_stripe(contrast: float) -> None:
    g, truth = stripe_scene(sigma=3.0, amp=contrast, seed=2)
    assert coverage(g, truth, AutoInitParams())[0] == 0.0          # 默认：一条线都没有
    valid, err = coverage(g, truth, dim_recipe(contrast))
    assert valid > 0.95 and err <= 0.5


@pytest.mark.parametrize("sigma", [9.0, 14.0])
def test_thick_recipe_finds_thick_stripe(sigma: float) -> None:
    g, truth = stripe_scene(sigma=sigma, seed=3)
    assert coverage(g, truth, AutoInitParams())[0] == 0.0
    valid, err = coverage(g, truth, thick_recipe(2.355 * sigma))
    assert valid > 0.95 and err <= 0.5


def test_same_stripe_at_four_times_resolution() -> None:
    """同一条物理条纹、分辨率 ×4（半高宽 4.7 → 18.8 行）：默认找不到，按宽度配参就能找到。"""
    small, truth_small = stripe_scene(h=240, w=320, sigma=2.0, seed=4)
    assert coverage(small, truth_small, AutoInitParams())[0] > 0.95
    big, truth_big = stripe_scene(h=960, w=1280, sigma=8.0, seed=4)
    assert coverage(big, truth_big, AutoInitParams())[0] < 0.05   # 默认：只有零星几列
    valid, err = coverage(big, truth_big, thick_recipe(18.8))
    assert valid > 0.95 and err <= 0.5


def test_thin_line_needs_thin_fwhm_zero() -> None:
    g, truth = stripe_scene(sigma=0.7, seed=5)                     # 半高宽约 1.6 行
    assert coverage(g, truth, AutoInitParams())[0] == 0.0
    valid, err = coverage(g, truth, AutoInitParams(thin_fwhm=0.0))
    assert valid > 0.95 and err <= 0.5


def test_recipes_do_not_hurt_a_normal_stripe() -> None:
    g, truth = stripe_scene(seed=6)
    base = coverage(g, truth, AutoInitParams())
    assert coverage(g, truth, dim_recipe(180.0)) == pytest.approx(base)
    assert coverage(g, truth, thick_recipe(7.1))[0] == pytest.approx(base[0])


# ---- 校验 ----


@pytest.mark.parametrize("bad, word", [
    ({"prominence": 30, "mint_contrast": 60}, "mint_contrast"),
    ({"prominence": "30"}, "有限数字"),
    ({"fit_radius": 14.5}, "整数"),
    ({"prominence": -1}, "大于 0"),
    ({"wide_fwhm": 30, "max_fwhm": 24}, "wide_fwhm < max_fwhm"),
    ({"max_fwhm": 40}, "2×fit_radius"),
    ({"thin_fwhm": 20}, "thin_fwhm"),
])
def test_bad_settings_are_rejected_with_a_hint(bad: dict, word: str) -> None:
    set_language("zh_CN")
    with pytest.raises(ValueError, match=word):
        AutoInitParams.from_settings({"auto_init": bad})


def test_settings_roundtrip() -> None:
    prm = thick_recipe(20.0)
    assert AutoInitParams.from_settings({"auto_init": prm.as_settings()}) == prm


# ---- 项目文件 ----


def test_project_file_carries_auto_init(tmp_path: Path) -> None:
    images = tmp_path / "images"
    images.mkdir()
    for k in range(2):
        g, _t = stripe_scene(amp=90.0, seed=10 + k)                 # 偏暗
        cv2.imencode(".png", g.astype(np.uint8))[1].tofile(str(images / f"img_{k}.png"))
    recipe = dim_recipe(90.0).as_settings()
    for tag, auto_init in (("plain", None), ("dim", recipe)):
        settings = {"definition": "midline", "annotator": "t"} | ({"auto_init": auto_init} if auto_init else {})
        proj = Project(images_dir=images, labels_dir=tmp_path / f"labels_{tag}",
                       meta_dir=tmp_path / f"labels_{tag}" / "_meta", settings=settings, base_dir=tmp_path)
        proj = load_project(save_project(proj, tmp_path / f"{tag}.stripelabel.json"))
        imgs = scan_images(proj)
        doc = open_document(proj, imgs[0], 0, imgs)
        assert (doc.st.valid_cols().size > 100) is bool(auto_init)
        assert doc.aip == (dim_recipe(90.0) if auto_init else AutoInitParams())


def test_load_project_rejects_bad_auto_init(tmp_path: Path) -> None:
    pf = tmp_path / "p.stripelabel.json"
    (tmp_path / "images").mkdir()
    pf.write_text(json.dumps({"version": 1, "images_dir": "images",
                              "settings": {"auto_init": {"prominence": "low"}}}), encoding="utf-8")
    set_language("zh_CN")
    with pytest.raises(ValueError, match="有限数字"):
        load_project(pf)
    set_language("en")
    with pytest.raises(ValueError, match="finite number"):
        load_project(pf)


@pytest.mark.parametrize("label_set, expect", [(None, False), ("set_a", True)])
def test_label_set_comment_only_when_configured(tmp_path: Path, label_set, expect: bool) -> None:
    settings = {"definition": "midline"} | ({"label_set": label_set} if label_set else {})
    tag = str(expect)
    images = tmp_path / f"images_{tag}"
    images.mkdir()
    g, _t = stripe_scene(seed=1)
    cv2.imencode(".png", g.astype(np.uint8))[1].tofile(str(images / "a.png"))
    proj = Project(images_dir=images, labels_dir=tmp_path / f"labels_{tag}",
                   meta_dir=tmp_path / f"labels_{tag}" / "_meta", settings=settings, base_dir=tmp_path)
    imgs = scan_images(proj)
    lp = open_document(proj, imgs[0], 0, imgs).save(reviewed=False)
    assert any(ln.startswith("# label_set:") for ln in lp.read_text(encoding="utf-8").splitlines()) is expect
