"""文档模型的操作测试（不碰 Qt）：装载、六个核心操作、保存路径、窄范围自动扩展。"""

import json
from pathlib import Path

import cv2
import numpy as np

from stripe_label.core.doc import ImageDoc, open_document
from stripe_label.core.edit import SRC_INVALID, SRC_MANUAL
from stripe_label.core.io import load_v2
from stripe_label.core.project import Project, load_project, save_project, scan_images

from tests.test_core_labeling import _scene   # 复用合成场景（V 形条纹 + 辉光柱 + 暗段）


W, H = 800, 300


def make_project(tmp_path: Path, n: int = 3) -> Project:
    images = tmp_path / "images"
    images.mkdir(parents=True, exist_ok=True)
    for k in range(n):
        g, _y, _x1, _x2 = _scene(h=H, w=W, seed=k)
        cv2.imencode(".png", np.clip(g, 0, 255).astype(np.uint8))[1].tofile(
            str(images / f"img_{k}.png"))
    proj = Project(images_dir=images, labels_dir=tmp_path / "labels",
                   meta_dir=tmp_path / "labels" / "_meta",
                   settings={"definition": "midline", "annotator": "tester",
                             "label_set": "gt_v2"},
                   base_dir=tmp_path)
    save_project(proj, tmp_path / "project.stripelabel.json")
    return load_project(tmp_path / "project.stripelabel.json")


def imgs_of(proj: Project) -> list[Path]:
    return scan_images(proj)


def truth(seed: int = 0) -> np.ndarray:
    _g, y_truth, _x1, _x2 = _scene(h=H, w=W, seed=seed)
    return y_truth


def test_open_document_auto_init(tmp_path: Path) -> None:
    proj = make_project(tmp_path)
    imgs = imgs_of(proj)
    doc = open_document(proj, imgs[0], 0, imgs, annotator="tester")
    assert doc.W == W and doc.H == H
    assert doc.st.valid_cols().size > W * 0.5
    assert doc.annotator == "tester"
    ok = np.isfinite(doc.st.y) & np.isfinite(truth(0))
    err = np.abs(doc.st.y[ok] - truth(0)[ok])
    assert np.median(err) <= 0.5


def test_core_ops_and_save_paths(tmp_path: Path) -> None:
    proj = make_project(tmp_path)
    imgs = imgs_of(proj)
    doc = open_document(proj, imgs[0], 0, imgs)
    y0 = doc.st.y.copy()

    # Ctrl+单击设点（manual，带锁）
    doc.set_point(400, float(doc.st.y[400]) + 2.0)
    assert doc.st.pinned[400] and doc.st.src[400] == SRC_MANUAL
    # 框选 + Delete → 无效
    doc.selection = (200, 260)
    n = doc.delete_sel()
    assert n == 61 and (doc.st.src[200:261] == SRC_INVALID).all()
    # 撤销恢复
    assert doc.st.undo()
    assert np.allclose(doc.st.y[200:261], y0[200:261])
    # Shift+F 重跟踪（种子列）
    doc.selection = (300, 360)
    doc.cur_col = 330
    doc.st.y[330] = float(truth(0)[330])
    assert doc.retrack_span()
    # 保存：标注与图像严格同名 + 元数据在 meta_dir
    lp = doc.save(reviewed=True)
    assert lp == proj.labels_dir / "img_0.txt"
    assert lp.stem == imgs[0].stem
    meta = json.loads((proj.meta_dir_resolved() / "img_0.json").read_text(encoding="utf-8"))
    assert meta["reviewed"] is True and meta["annotator"] == "tester"


def test_narrow_span_auto_extend_for_unreviewed(tmp_path: Path) -> None:
    proj = make_project(tmp_path)
    imgs = imgs_of(proj)
    # 先造一个"只标中间段"的窄标注（未复核）
    doc0 = open_document(proj, imgs[0], 0, imgs)
    doc0.st.y[:300] = np.nan
    doc0.st.y[500:] = np.nan
    doc0.save(reviewed=False)
    _y, xa, xb = load_v2(proj.labels_dir / "img_0.txt", width=W)
    assert xa == 300 and xb == 499                  # 保存的端点就是窄范围
    # 重新打开：自动扩展到全宽
    doc1 = open_document(proj, imgs[0], 0, imgs)
    assert doc1.span == (6, W - 7)
    assert doc1.dirty
    assert doc1.st.valid_cols()[0] < 300


def test_reviewed_narrow_span_not_touched(tmp_path: Path) -> None:
    proj = make_project(tmp_path)
    imgs = imgs_of(proj)
    doc0 = open_document(proj, imgs[0], 0, imgs)
    doc0.st.y[:300] = np.nan
    doc0.st.y[500:] = np.nan
    doc0.save(reviewed=True)
    doc1 = open_document(proj, imgs[0], 0, imgs)
    assert doc1.span[0] == 300                      # 已复核的不动，提示手动扩展
    assert not doc1.dirty


def test_copy_prev_and_extend(tmp_path: Path) -> None:
    proj = make_project(tmp_path)
    imgs = imgs_of(proj)
    d0 = open_document(proj, imgs[0], 0, imgs)
    d0.save(reviewed=False)
    d1 = open_document(proj, imgs[1], 1, imgs)
    assert d1.prev_y is None                        # prev 需要显式传入（窗口层负责）
    py, _xa, _xb = load_v2(proj.labels_dir / "img_0.txt", width=W)
    d1.prev_y = py
    assert d1.copy_prev() is not None
    # E 扩展：清成窄范围再扩展
    d1.st.y[:400] = np.nan
    d1.st.y[600:] = np.nan
    d1.span = (400, 599)
    assert d1.extend_span()
    assert d1.span == (6, W - 7)


def test_document_default_params() -> None:
    d = ImageDoc.__dataclass_fields__
    assert d["params"].default_factory()["taper"] == 20


def test_save_keeps_zone_and_reviewed_state(tmp_path: Path) -> None:
    """图像目录里的原标注（reference_dir）不会被保存写坏；复核状态跟着 save(reviewed=...) 走。"""
    proj = make_project(tmp_path)
    imgs = imgs_of(proj)
    ref_dir = tmp_path / "ref"
    ref_dir.mkdir()
    ref_txt = ref_dir / "img_0.txt"
    ref_txt.write_text("0 0 1 0\n0 0 1 0\n", encoding="utf-8")
    old = ref_txt.read_bytes()
    proj.reference_dir = ref_dir
    doc = open_document(proj, imgs[0], 0, imgs)
    doc.save(reviewed=False)
    assert ref_txt.read_bytes() == old
    assert not doc.st.reviewed
    doc.save(reviewed=True)
    assert doc.st.reviewed
    doc.save(reviewed=None)                    # None = 保持
    assert doc.st.reviewed
