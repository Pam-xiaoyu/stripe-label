"""文档模型（不碰界面）：装载、六个核心操作、保存路径、标注范围的处理。"""

import json
from pathlib import Path

import numpy as np
import pytest

import stripe_label
from stripe_label.core.doc import SPAN_MARGIN, open_document
from stripe_label.core.edit import SRC_CUT, SRC_INVALID, SRC_LINE, SRC_MANUAL
from stripe_label.core.io import load_v2, save_v2
from stripe_label.core.project import (
    Project, load_project, meta_path_for, save_project, scan_images,
)

from tests.helpers import make_project, synthetic_scene

W, H = 800, 300
FULL = (SPAN_MARGIN, W - 1 - SPAN_MARGIN)


def truth(seed: int = 0) -> np.ndarray:
    return synthetic_scene(h=H, w=W, seed=seed)[1]


def test_open_document_auto_init(tmp_path: Path) -> None:
    proj = make_project(tmp_path)
    imgs = scan_images(proj)
    doc = open_document(proj, imgs[0], 0, imgs)
    assert doc.W == W and doc.H == H
    assert doc.st.valid_cols().size > W * 0.5
    assert doc.annotator == "tester"
    ok = np.isfinite(doc.st.y) & np.isfinite(truth())
    assert np.median(np.abs(doc.st.y[ok] - truth()[ok])) <= 0.5
    assert doc.span == FULL and not doc.dirty


def test_core_ops_and_save_paths(tmp_path: Path) -> None:
    proj = make_project(tmp_path)
    imgs = scan_images(proj)
    doc = open_document(proj, imgs[0], 0, imgs)
    y0 = doc.st.y.copy()

    doc.set_point(400, float(doc.st.y[400]) + 2.0)           # Ctrl+单击
    assert doc.st.pinned[400] and doc.st.src[400] == SRC_MANUAL
    doc.selection = (200, 260)
    assert doc.delete_sel() == 61                            # Delete
    assert (doc.st.src[200:261] == SRC_CUT).all()
    assert doc.st.undo()                                     # Ctrl+Z
    assert np.allclose(doc.st.y[200:261], y0[200:261])
    doc.selection = (300, 360)
    doc.cur_col = 330
    doc.st.y[330] = float(truth()[330])
    assert doc.retrack_span()                                # Shift+F
    doc.selection = (100, 180)                               # F：先把线挪偏再重算
    doc.shift_sel(4.0, taper=0)
    assert doc.refit_span() > 40
    seg = slice(110, 170)
    assert np.median(np.abs(doc.st.y[seg] - truth()[seg])) <= 0.5

    lp = doc.save(reviewed=True)
    assert lp == proj.labels_dir / "img_0.txt"                # 与图像严格同名
    assert lp.stem == imgs[0].stem
    assert doc.meta_file == meta_path_for(proj, imgs[0])
    meta = json.loads(doc.meta_file.read_text(encoding="utf-8"))
    assert meta["reviewed"] is True and meta["annotator"] == "tester"
    assert meta["tool_version"] == stripe_label.__version__      # 哪个版本的工具写的
    assert meta["span"] == list(FULL)                         # 记的是范围（意图）


def test_open_document_keeps_stored_annotator(tmp_path: Path) -> None:
    """已有标注的标注人来自元数据：别人打开、修改、再保存都不改写。"""
    proj = make_project(tmp_path)
    imgs = scan_images(proj)
    doc = open_document(proj, imgs[0], 0, imgs, annotator="alice")
    doc.save(reviewed=True)

    again = open_document(proj, imgs[0], 0, imgs, annotator="bob")   # bob 的项目设置
    assert again.annotator == "alice"
    again.set_point(400, float(again.st.y[400]))
    again.save()
    meta = json.loads(again.meta_file.read_text(encoding="utf-8"))
    assert meta["annotator"] == "alice"
    assert "# annotator: alice" in again.label_file.read_text(encoding="utf-8")

    del meta["annotator"]                                  # 没记标注人的旧元数据：退回项目设置
    again.meta_file.write_text(json.dumps(meta), encoding="utf-8")
    assert open_document(proj, imgs[0], 0, imgs, annotator="bob").annotator == "bob"


def test_saved_file_is_the_displayed_line(tmp_path: Path) -> None:
    """显示的线就是标注：只有控制点时，点之间按显示的直线写进文件；
    Ctrl+D 删掉的那一段不写，两侧到控制点的线还在，重开后还断着。"""
    proj = make_project(tmp_path)
    imgs = scan_images(proj)
    doc = open_document(proj, imgs[0], 0, imgs)
    doc.st.y[:] = np.nan
    doc.st.src[:] = SRC_INVALID
    for x, v in ((100, 100.0), (200, 120.0), (300, 110.0), (400, 130.0)):
        doc.set_point(x, v)
    assert np.isnan(doc.st.y[101:200]).all()                 # 内存里只有控制点，画面上连成折线

    doc.selection = (220, 280)
    assert doc.delete_sel() == 61                            # Ctrl+D：选中的这一段线删掉（本来就没有值，也要记上）
    assert (doc.st.src[220:281] == SRC_CUT).all() and doc.st.pinned[200] and doc.st.pinned[300]

    doc.save(reviewed=True)
    y, _x1, _x2 = load_v2(proj.labels_dir / "img_0.txt", width=W)
    assert np.isnan(y[:100]).all() and np.isnan(y[401:]).all()
    assert np.isfinite(y[100:220]).all() and np.isfinite(y[281:401]).all()
    assert np.isnan(y[220:281]).all()                        # 删掉的那段没写
    assert y[150] == pytest.approx(110.0, abs=0.011) and y[350] == pytest.approx(120.0, abs=0.011)   # 显示的直线
    meta = json.loads(meta_path_for(proj, imgs[0]).read_text(encoding="utf-8"))
    src = np.zeros(W, np.uint8)
    for a, b, c in meta["src"]:
        src[a:b] = c
    assert src[150] == SRC_LINE and src[150] != SRC_MANUAL and (src[220:281] == SRC_CUT).all()

    again = open_document(proj, imgs[0], 0, imgs)
    assert np.isnan(again.st.y[220:281]).all() and (again.st.src[220:281] == SRC_CUT).all()
    assert np.isfinite(again.st.y[201:220]).all() and np.isfinite(again.st.y[281:300]).all()


def test_full_width_file_with_undetected_ends_is_not_dirty_on_open(tmp_path: Path) -> None:
    """全宽标注在图像两端可以没有条纹：首末有效列比范围窄，但打开时不能被当成
    "窄标注"去扩展、变脏——否则每次切到这张图都会重写文件。"""
    proj = make_project(tmp_path)
    imgs = scan_images(proj)
    doc = open_document(proj, imgs[0], 0, imgs)
    doc.st.y[:60] = np.nan
    doc.st.y[700:] = np.nan
    doc.span = FULL
    doc.save(reviewed=False)
    _y, xa, xb = load_v2(proj.labels_dir / "img_0.txt", width=W)
    assert (xa, xb) == (60, 699)
    again = open_document(proj, imgs[0], 0, imgs)
    assert again.span == FULL and not again.dirty and again.status == "loaded"


def _with_reference(proj: Project, tmp_path: Path) -> Project:
    """给项目配一份参照旧标注：只在 [100, 599] 有值（模拟只标了一段的旧文件）。"""
    ref = tmp_path / "ref"
    ref.mkdir(exist_ok=True)
    y = np.full(W, np.nan)
    y[100:600] = truth()[100:600]
    save_v2(ref / "img_0.txt", y)
    return load_project(save_project(
        Project(images_dir=proj.images_dir, labels_dir=proj.labels_dir, meta_dir=proj.meta_dir,
                reference_dir=ref, settings=proj.settings, base_dir=proj.base_dir),
        tmp_path / "with_ref.stripelabel.json"))


def _save_legacy_narrow(proj: Project, imgs, reviewed: bool) -> None:
    """造一个只标了一段的旧式文件：端点与参照旧标注相同，元数据里没有 span。"""
    doc = open_document(proj, imgs[0], 0, imgs)
    doc.st.y[:100] = np.nan
    doc.st.y[600:] = np.nan
    doc.span = (100, 599)
    doc.save(reviewed=reviewed)
    mf = meta_path_for(proj, imgs[0])
    meta = json.loads(mf.read_text(encoding="utf-8"))
    meta.pop("span")                                          # 旧工具的元数据没有 span
    mf.write_text(json.dumps(meta), encoding="utf-8")
    assert load_v2(proj.labels_dir / "img_0.txt", width=W)[1:] == (100, 599)


def test_legacy_narrow_file_is_recognized(tmp_path: Path) -> None:
    proj = _with_reference(make_project(tmp_path), tmp_path)
    imgs = scan_images(proj)
    _save_legacy_narrow(proj, imgs, reviewed=True)
    doc = open_document(proj, imgs[0], 0, imgs)
    assert doc.status == "narrow_span" and doc.span == (100, 599)   # 已复核：只提示
    assert not doc.dirty
    _save_legacy_narrow(proj, imgs, reviewed=False)
    doc = open_document(proj, imgs[0], 0, imgs)
    assert doc.span == FULL and doc.dirty                          # 未复核：自动扩展
    assert doc.st.valid_cols()[0] < 100


def test_without_reference_a_legacy_file_counts_as_full_width(tmp_path: Path) -> None:
    """没有参照旧标注时无从判断是不是旧式窄文件：按全宽算，打开时不扩展、不变脏。"""
    proj = make_project(tmp_path)
    imgs = scan_images(proj)
    doc = open_document(proj, imgs[0], 0, imgs)
    doc.st.y[:100] = np.nan
    doc.st.y[600:] = np.nan
    doc.span = (100, 599)
    doc.save(reviewed=False)
    mf = meta_path_for(proj, imgs[0])
    meta = json.loads(mf.read_text(encoding="utf-8"))
    meta.pop("span")
    mf.write_text(json.dumps(meta), encoding="utf-8")
    again = open_document(proj, imgs[0], 0, imgs)
    assert again.span == FULL and not again.dirty and again.status == "loaded"


def test_prev_labels_and_copy(tmp_path: Path) -> None:
    proj = make_project(tmp_path)
    imgs = scan_images(proj)
    d0 = open_document(proj, imgs[0], 0, imgs)
    d0.save(reviewed=False)
    d1 = open_document(proj, imgs[1], 1, imgs)
    assert d1.prev_y is not None and d1.prev_y.shape == (W,)
    assert d1.copy_prev() is not None
    assert open_document(proj, imgs[1], 1, imgs, with_prev=False).prev_y is None


def test_refresh_quality_skips_manual_columns(tmp_path: Path) -> None:
    proj = make_project(tmp_path)
    imgs = scan_images(proj)
    doc = open_document(proj, imgs[0], 0, imgs)
    assert doc.quality_nearby[doc.st.src == SRC_MANUAL].sum() == 0
    x = int(np.flatnonzero(doc.quality_nearby)[0]) if doc.quality_nearby.any() else 150
    doc.set_point(x, float(doc.st.y[x]))
    assert not doc.quality_nearby[x]                            # 人工列不参与告警
