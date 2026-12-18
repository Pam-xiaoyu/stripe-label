"""命令行子命令：auto / stats / merge / audit / --screenshot。"""

import csv
import json
import time

import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from stripe_label.cli import build_parser, main
from stripe_label.core.doc import open_document
from stripe_label.core.project import Project, load_project, save_project, scan_images

from tests.helpers import make_project


def test_help_lists_everything() -> None:
    text = build_parser().format_help()
    for word in ("auto", "stats", "merge", "audit", "--screenshot", "--project"):
        assert word in text
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0


def test_auto_then_stats_then_audit(tmp_path, capsys) -> None:
    proj = make_project(tmp_path, n=3)
    images = scan_images(proj)
    pf = proj.path
    open_document(proj, images[0], 0, images).save(reviewed=True)     # 图 0 已复核；图 1、2 还没有标注

    assert main(["auto", "--project", str(pf)]) == 0
    assert "2 computed, 1 skipped, 0 failed" in capsys.readouterr().out
    assert sorted(p.name for p in (proj.labels_dir).glob("*.txt")) == ["img_0.txt", "img_1.txt", "img_2.txt"]
    meta1 = json.loads((proj.meta_dir_resolved() / "img_1.json").read_text(encoding="utf-8"))
    assert meta1["reviewed"] is False and meta1["annotator"] == "tester"

    assert main(["auto", "--project", str(pf)]) == 0                  # 都有标注了：不再算
    assert "0 computed, 3 skipped" in capsys.readouterr().out
    assert main(["auto", "--project", str(pf), "--overwrite-unreviewed"]) == 0   # 重算纯自动值的两张
    assert "2 computed, 1 skipped" in capsys.readouterr().out

    assert main(["stats", "--project", str(pf), "--by", "annotator"]) == 0
    out = capsys.readouterr().out
    assert "tester" in out and "reviewed" in out and "labeled" in out
    assert main(["stats", "--project", str(pf), "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"all": {"reviewed": 1, "labeled": 2, "none": 0}}

    csv_path = tmp_path / "audit.csv"
    assert main(["audit", "--project", str(pf), "--out", str(csv_path)]) == 0
    rows = list(csv.DictReader(csv_path.open(encoding="utf-8-sig")))
    assert [r["image"] for r in rows] == ["img_0.png", "img_1.png", "img_2.png"]
    assert rows[0]["reviewed"] == "1" and rows[1]["reviewed"] == "0"
    assert float(rows[1]["valid_share"]) > 0.9 and float(rows[1]["manual_share"]) == 0.0
    assert "images with alerts" in capsys.readouterr().out


def test_merge_takes_the_union_and_reports_conflicts(tmp_path, capsys) -> None:
    a = make_project(tmp_path, n=3)                                   # 标注人 tester
    images = scan_images(a)
    b_dir = tmp_path / "bob_labels"
    b = load_project(save_project(
        Project(images_dir=a.images_dir, labels_dir=b_dir, meta_dir=b_dir / "_meta",
                settings={"definition": "midline", "annotator": "bob"}, base_dir=tmp_path),
        tmp_path / "bob.stripelabel.json"))
    open_document(a, images[0], 0, images).save(reviewed=True)        # a：img_0
    open_document(a, images[1], 1, images).save(reviewed=True)        # a：img_1（自动值）
    d = open_document(b, images[1], 1, images)                        # b：img_1 改过一处，内容不同
    d.set_point(400, float(d.st.y[400]) + 1.0)
    d.save(reviewed=True)
    mf = b.meta_dir_resolved() / "img_1.json"                         # 两份几乎同时保存：把 b 的时间拨晚，模拟"较新"
    mf.write_text(mf.read_text(encoding="utf-8").replace('"saved_at": "', '"saved_at": "2099-'), encoding="utf-8")
    open_document(b, images[2], 2, images).save(reviewed=True)        # b：img_2

    out = tmp_path / "merged"
    assert main(["merge", "--out", str(out), str(a.labels_dir), str(b_dir)]) == 0
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*.txt")) == ["img_0.txt", "img_1.txt", "img_2.txt"]
    assert json.loads((out / "_meta" / "img_1.json").read_text(encoding="utf-8"))["annotator"] == "bob"
    cf = json.loads((out / "_merge_conflicts.json").read_text(encoding="utf-8"))
    assert len(cf) == 1 and cf[0]["label"] == "img_1.txt" and cf[0]["annotator"] == "bob"
    assert "conflicts: 1" in capsys.readouterr().out

    out2 = tmp_path / "merged2"
    assert main(["merge", "--out", str(out2), "--keep-first", str(a.labels_dir), str(b_dir)]) == 0
    cf2 = json.loads((out2 / "_merge_conflicts.json").read_text(encoding="utf-8"))
    assert cf2[0]["annotator"] == "tester"                            # --keep-first：保留先给的 a

    # 只有一个来源的图直接取并集；一个来源都没有的图不会凭空出现
    assert (out / "img_2.txt").is_file() and (out / "_meta" / "img_0.json").is_file()
    assert main(["merge", "--out", str(tmp_path / "m3"), str(tmp_path / "nope")]) == 2


def test_screenshot_renders_offscreen(tmp_path) -> None:
    pf = make_project(tmp_path, n=2).path
    out = tmp_path / "shot.png"
    rc = main(["--screenshot", str(out), "--project", str(pf), "--lang", "en",
               "--col", "400", "--zoom", "4"])
    assert rc == 0
    img = QImage(str(out))
    assert not img.isNull() and img.width() == 1500
    assert main(["--screenshot", str(tmp_path / "x.png")]) == 2        # 没有 --project：报错退出
    for _ in range(20):
        QApplication.instance().processEvents()
        time.sleep(0.005)
