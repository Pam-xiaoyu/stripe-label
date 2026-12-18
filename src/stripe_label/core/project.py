"""项目文件：数据集文件夹 <-> 标注文件夹的映射（可分享的核心）。

一个项目就是一个 JSON（扩展名 ``.stripelabel.json``）：

    {
      "version": 1,
      "images_dir": "../datasets/demo/images",
      "labels_dir": "../datasets/demo_labels",
      "meta_dir": "_meta",
      "reference_dir": "../datasets/demo/old_labels",
      "settings": {"definition": "midline", "annotator": "张三"},
      "include": []
    }

- 路径相对项目文件所在目录解析，能写相对就写相对——整个文件夹拷给别人或放
  共享盘，项目照样能打开。
- 图像 ``images_dir/a/b/c.jpg`` -> 标注 ``labels_dir/a/b/c.txt``，
  元数据 ``meta_dir/a/b/c.json``。镜像目录结构，重名也不会串。
- ``reference_dir`` 是只读的参照旧标注（同一种镜像映射），工具从不往那里写。
- ``settings``：`definition`（中心定义）、`annotator`（标注人）、可选的 `label_set`
  （写进标注文件注释的名字）和 `auto_init`（自动初值参数，见 `params.py`）。
- ``include`` 是文件名通配符（匹配文件名或相对路径），多人分工时每人一份
  项目文件、不同的 include 和不同的 labels_dir。
"""

from __future__ import annotations

import fnmatch
import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .params import AutoInitParams

IMG_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff"}
PROJECT_VERSION = 1


@dataclass
class Project:
    """一个标注项目：图像在哪、标注写到哪、每张图的状态怎么记。"""

    images_dir: Path
    labels_dir: Path
    meta_dir: Path | None = None            # None -> labels_dir/_meta
    reference_dir: Path | None = None       # 参照旧标注（可选，只读）
    settings: dict = field(default_factory=dict)
    include: list[str] = field(default_factory=list)
    base_dir: Path = Path(".")              # 项目文件所在目录（相对路径的基准）
    path: Path | None = None                # 项目文件本身（新建尚未保存时为 None）

    def resolve(self, p: Path | str | None) -> Path | None:
        """相对路径 -> 相对 base_dir 的绝对路径；None 原样返回。"""
        if p is None:
            return None
        p = Path(p)
        return p if p.is_absolute() else (self.base_dir / p)

    def meta_dir_resolved(self) -> Path:
        return self.resolve(self.meta_dir) or (self.resolve(self.labels_dir) / "_meta")

    def matches_include(self, rel: Path) -> bool:
        if not self.include:
            return True
        name = rel.name
        relp = rel.as_posix()
        return any(fnmatch.fnmatch(name, pat) or fnmatch.fnmatch(relp, pat)
                   for pat in self.include)


def load_project(path: str | Path) -> Project:
    """读项目文件。路径字段可以是相对项目文件的。"""
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    base = path.resolve().parent

    def r(key: str) -> Path | None:
        v = data.get(key)
        if not v:
            return None
        p = Path(v)
        # resolve() 归并 "../"，保证路径可比较
        return p if p.is_absolute() else (base / p).resolve()

    if not data.get("images_dir"):
        raise ValueError(f"项目文件缺 images_dir：{path}")
    settings = dict(data.get("settings") or {})
    AutoInitParams.from_settings(settings)       # auto_init 写错键名或越界，在这里就报出来
    return Project(
        images_dir=r("images_dir"),
        labels_dir=r("labels_dir") or (r("images_dir").parent / "labels"),
        meta_dir=r("meta_dir"),
        reference_dir=r("reference_dir"),
        settings=settings,
        include=list(data.get("include") or []),
        base_dir=base,
        path=path.resolve(),
    )


def save_project(proj: Project, path: str | Path) -> Path:
    """写项目文件。绝对路径原样存，相对路径相对项目文件存。"""
    path = Path(path)
    base = path.resolve().parent

    def rel_or_abs(p: Path | None) -> str | None:
        if p is None:
            return None
        p = Path(p)
        rp = p.resolve()
        try:
            return rp.relative_to(base).as_posix()
        except ValueError:
            # 不在项目文件目录下（如 ../images）：用 os.path.relpath 给出 ../ 形式
            return Path(os.path.relpath(rp, base)).as_posix()

    data = {
        "version": PROJECT_VERSION,
        "images_dir": rel_or_abs(proj.images_dir),
        "labels_dir": rel_or_abs(proj.labels_dir),
        "meta_dir": rel_or_abs(proj.meta_dir),
        "reference_dir": rel_or_abs(proj.reference_dir),
        "settings": proj.settings,
        "include": list(proj.include),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    proj.path = path.resolve()
    return path


def scan_images(proj: Project) -> list[Path]:
    """递归列出项目里的图像（相对 images_dir 排序；include 过滤）。"""
    root = proj.images_dir
    if not root.is_dir():
        raise FileNotFoundError(f"图像文件夹不存在：{root}")
    out = []
    for p in sorted(root.rglob("*")):
        if p.suffix.lower() in IMG_EXTS:
            rel = p.relative_to(root)
            if proj.matches_include(rel):
                out.append(p)
    return out


def dir_writable(path: Path) -> bool:
    """这个目录现在能不能新建文件（不存在就试着建）。打开项目时用它提前发现"存不了"。"""
    try:
        path.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix=".writable-check-", dir=str(path))
        os.close(fd)
        os.remove(name)
        return True
    except OSError:
        return False


def rel_to_images(proj: Project, img_path: str | Path) -> Path:
    return Path(img_path).resolve().relative_to(Path(proj.images_dir).resolve())


def label_path_for(proj: Project, img_path: str | Path) -> Path:
    """图像 -> 标注路径：``labels_dir/<相对路径>.txt``（镜像目录，严格同名）。"""
    rel = rel_to_images(proj, img_path)
    return proj.resolve(proj.labels_dir) / rel.with_suffix(".txt")


def meta_path_for(proj: Project, img_path: str | Path) -> Path:
    """图像 -> 元数据路径：``meta_dir/<相对路径>.json``。"""
    rel = rel_to_images(proj, img_path)
    return proj.meta_dir_resolved() / rel.with_suffix(".json")


def reference_path_for(proj: Project, img_path: str | Path) -> Path | None:
    """图像 -> 参照旧标注路径（可选；未配置返回 None）。"""
    if proj.reference_dir is None:
        return None
    rel = rel_to_images(proj, img_path)
    return proj.resolve(proj.reference_dir) / rel.with_suffix(".txt")
