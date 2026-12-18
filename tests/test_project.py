"""项目文件与路径映射；公共样例标注 fixture（下游读取方的仓库里各放一份相同文件，
两边都解析它——格式走样时至少一边会红）。"""

from pathlib import Path

import cv2
import numpy as np
import pytest

from stripe_label.core import io as lio
from stripe_label.core.doc import open_document
from stripe_label.core.io import decode_rle, parse_annotation
from stripe_label.core.project import (
    Project,
    label_path_for,
    load_project,
    meta_path_for,
    reference_path_for,
    save_project,
    scan_images,
)

from tests.helpers import synthetic_scene

FIXTURES = Path(__file__).parent / "fixtures"
W_SAMPLE = 32


def test_reference_dir_is_never_written(tmp_path: Path) -> None:
    """参照旧标注就放在图像目录里（图像和旧标注同名的常见布局）：工具保存只写 labels_dir。"""
    images = tmp_path / "seq_a"
    images.mkdir()
    g, _y, _a, _b = synthetic_scene(seed=0)
    cv2.imencode(".png", g.astype(np.uint8))[1].tofile(str(images / "a.png"))
    ref_txt = images / "a.txt"
    ref_txt.write_text("1 2 3\n0 0 0 0\n", encoding="utf-8")
    pf = tmp_path / "p.stripelabel.json"
    proj = load_project(save_project(
        Project(images_dir=images, labels_dir=tmp_path / "labels", reference_dir=images,
                base_dir=tmp_path), pf))
    assert proj.path == pf.resolve()
    assert reference_path_for(proj, images / "a.png") == ref_txt
    out = open_document(proj, images / "a.png", 0, [images / "a.png"]).save(reviewed=True)
    assert out == proj.labels_dir / "a.txt" and out.is_file()
    assert ref_txt.read_text(encoding="utf-8") == "1 2 3\n0 0 0 0\n"
    assert sorted(p.name for p in images.iterdir()) == ["a.png", "a.txt"]


def test_sample_fixture_parses() -> None:
    y, col_ok = parse_annotation(FIXTURES / "sample_label_v2.txt", width=W_SAMPLE)
    assert col_ok.sum() == 18                       # 5..9 与 14..26，共 18 列
    assert not col_ok[10:14].any()                  # 10..13 无效
    assert y[5] == pytest.approx(40.25)
    assert y[26] == pytest.approx(45.25)
    assert np.isnan(y[10])
    assert np.isfinite(y[col_ok]).all()


def test_sample_meta_roundtrip(tmp_path: Path) -> None:
    m = lio.load_meta(FIXTURES / "sample_label_v2.txt",
                      meta_file=FIXTURES / "sample_label_meta.json")
    assert m is not None and m["reviewed"] is True
    assert m["pinned"] == [7, 20]
    assert m["annotator"] == "sample"
    src = decode_rle(m["src"], W_SAMPLE)
    assert src[6] == 1 and src[11] == 0 and src[15] == 2


def _make_tree(tmp_path: Path) -> Path:
    """images/a/b/c.jpg、images/top.jpg，外加一个非图像文件。"""
    (tmp_path / "images" / "a" / "b").mkdir(parents=True)
    (tmp_path / "images" / "a" / "b" / "c.jpg").write_bytes(b"\xff\xd8")
    (tmp_path / "images" / "top.png").write_bytes(b"\x89PNG")
    (tmp_path / "images" / "notes.txt").write_text("skip me", encoding="utf-8")
    return tmp_path


def test_project_scan_and_mapping(tmp_path: Path) -> None:
    root = _make_tree(tmp_path)
    pf = root / "proj.stripelabel.json"
    pf.write_text(json_project(root), encoding="utf-8")
    proj = load_project(pf)
    imgs = scan_images(proj)
    names = [p.name for p in imgs]
    assert names == ["c.jpg", "top.png"]            # 相对路径排序，非图像跳过

    c = imgs[0]
    assert label_path_for(proj, c) == root / "labels" / "a" / "b" / "c.txt"
    assert meta_path_for(proj, c) == root / "labels" / "_meta" / "a" / "b" / "c.json"
    assert reference_path_for(proj, c) is None
    # 严格同名：改后缀不改词干
    assert label_path_for(proj, c).stem == c.stem


def json_project(root: Path) -> str:
    import json

    return json.dumps({
        "version": 1,
        "images_dir": "images",
        "labels_dir": "labels",
        "meta_dir": None,
        "reference_dir": None,
        "settings": {"definition": "midline", "annotator": "张三"},
        "include": [],
    }, ensure_ascii=False)


def test_project_include_and_reference(tmp_path: Path) -> None:
    root = _make_tree(tmp_path)
    proj = Project(
        images_dir=root / "images", labels_dir=root / "labels",
        reference_dir=root / "ref", include=["a/*"], base_dir=root,
    )
    imgs = scan_images(proj)
    assert [p.name for p in imgs] == ["c.jpg"]      # include 过滤
    (root / "ref" / "a" / "b").mkdir(parents=True)
    (root / "ref" / "a" / "b" / "c.txt").write_text("x\n0 0 0 0\n", encoding="utf-8")
    assert reference_path_for(proj, imgs[0]) == root / "ref" / "a" / "b" / "c.txt"


def test_project_roundtrip_relative_paths(tmp_path: Path) -> None:
    root = _make_tree(tmp_path)
    proj = Project(images_dir=root / "images", labels_dir=root / "labels",
                   meta_dir=root / "custom_meta", base_dir=root)
    pf = save_project(proj, root / "sub" / "p.json")
    # 相对 root 存：images_dir 存成 ../images
    text = pf.read_text(encoding="utf-8")
    assert "../images" in text
    proj2 = load_project(pf)
    assert proj2.images_dir == root / "images"
    assert proj2.labels_dir == root / "labels"
    assert proj2.meta_dir_resolved() == root / "custom_meta"
    assert proj2.settings == {}


def test_project_missing_images_dir(tmp_path: Path) -> None:
    import json as _json

    pf = tmp_path / "p.json"
    pf.write_text(_json.dumps({"version": 1}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_project(pf)
