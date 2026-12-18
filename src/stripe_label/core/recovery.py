"""标注目录写不进去时的暂存与恢复（不依赖界面）。

暂存位置按项目分开。Windows 用 ``%USERPROFILE%\\AppData\\LocalLow\\stripe-label\\Recovery\\<项目键>\\``
——LocalLow 是连"低完整性"级别的进程也写得进去的地方；其他系统用 ``~/.cache/stripe-label/Recovery/<项目键>/``。
打开项目时 `pending_recovery` 找出暂存副本，界面层问一句，再 `restore_recovery` 写回标注目录。
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import io as lio
from .project import Project

INFO_SUFFIX = ".info.json"


def recovery_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "AppData" / "LocalLow"
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache")))
    return base / "stripe-label" / "Recovery"


def _folder(project: Project | None, labels_dir: Path | str) -> Path:
    proj = str(project.path) if project is not None and project.path is not None else ""
    key = hashlib.sha1(f"{proj}|{Path(labels_dir).absolute()}".encode("utf-8")).hexdigest()[:16]
    return recovery_dir() / key


def _stem(label_file: Path, labels_dir: Path | None) -> str:
    """暂存文件的主名：标注相对标注目录的路径，各段用 ``__`` 连起来（不同子目录里同名的图不会串）。"""
    try:
        if labels_dir is None:
            raise ValueError
        rel = label_file.resolve().relative_to(labels_dir.resolve()).with_suffix("")
        return "__".join(rel.parts)
    except ValueError:
        return label_file.stem


def _files(folder: Path, stem: str) -> tuple[Path, Path, Path]:
    return folder / f"{stem}.txt", folder / f"{stem}.json", folder / f"{stem}{INFO_SUFFIX}"


def save_recovery_copy(project: Project | None, label_file: Path, meta_file: Path, y: np.ndarray,
                       comment: dict | None, src: np.ndarray, pinned: np.ndarray, defn: str,
                       reviewed: bool, extra: dict | None) -> Path | None:
    """把这份标注原样写到暂存目录，返回暂存目录。

    只是保底：连暂存目录也写不进去时返回 None，绝不抛错（调用方会抛出原来的保存错误）。
    """
    try:
        labels_dir = Path(project.labels_dir) if project is not None else None
        folder = _folder(project, labels_dir if labels_dir is not None else label_file.parent)
        folder.mkdir(parents=True, exist_ok=True)
        txt, js, info = _files(folder, _stem(Path(label_file), labels_dir))
        text, _x1, _x2 = lio.encode_v2(y, comment)
        meta = lio.meta_dict(src, pinned, defn, reviewed, extra)
        txt.write_text(text, encoding="utf-8")
        js.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        info.write_text(json.dumps({"label": str(label_file), "meta": str(meta_file),
                                    "saved_at": str(meta.get("saved_at", ""))}, ensure_ascii=False),
                        encoding="utf-8")
        return folder
    except (OSError, ValueError):
        return None


def discard_recovery_copy(project: Project | None, label_file: Path) -> None:
    """这份标注已经正常保存：它的暂存副本不再需要。"""
    try:
        labels_dir = Path(project.labels_dir) if project is not None else None
        for p in _files(_folder(project, labels_dir if labels_dir is not None else Path(label_file).parent),
                        _stem(Path(label_file), labels_dir)):
            p.unlink(missing_ok=True)
    except OSError:
        pass


@dataclass
class RecoveryEntry:
    label: Path              # 该写回去的标注文件
    meta: Path               # 该写回去的元数据文件
    txt: Path                # 暂存的标注
    js: Path                 # 暂存的元数据
    info: Path
    saved_at: str


def pending_recovery(project: Project | None, labels_dir: Path | str) -> list[RecoveryEntry]:
    """这个项目里所有还留着的暂存副本。"""
    folder = _folder(project, labels_dir)
    out: list[RecoveryEntry] = []
    for info in sorted(folder.glob(f"*{INFO_SUFFIX}")):
        stem = info.name[: -len(INFO_SUFFIX)]
        txt, js = folder / f"{stem}.txt", folder / f"{stem}.json"
        try:
            d = json.loads(info.read_text(encoding="utf-8"))
            entry = RecoveryEntry(label=Path(d["label"]), meta=Path(d["meta"]), txt=txt, js=js, info=info,
                                  saved_at=str(d.get("saved_at", "")))
        except (OSError, ValueError, KeyError):
            continue
        if txt.is_file() and js.is_file():
            out.append(entry)
    return out


def restore_recovery(entries: list[RecoveryEntry]) -> tuple[int, int]:
    """把暂存副本写回标注目录。返回 (成功数, 失败数)；成功的副本删掉，失败的留着下次再试。"""
    done = failed = 0
    for e in entries:
        try:
            e.label.parent.mkdir(parents=True, exist_ok=True)
            e.meta.parent.mkdir(parents=True, exist_ok=True)
            lio.atomic_write_text(e.label, e.txt.read_text(encoding="utf-8"))
            lio.atomic_write_text(e.meta, e.js.read_text(encoding="utf-8"))
        except OSError:
            failed += 1
            continue
        for p in (e.txt, e.js, e.info):
            p.unlink(missing_ok=True)
        done += 1
    return done, failed
