"""批量自动初值与项目状态统计。不依赖界面：命令行（``stripe-label auto`` / ``stats``）和界面共用。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import io as lio
from .doc import open_document
from .project import Project, label_path_for, meta_path_for

#: 文件列表和 stats 用的三种状态
STATE_NONE = "none"            # 没有标注文件
STATE_LABELED = "labeled"      # 有标注，没复核
STATE_REVIEWED = "reviewed"    # 已复核


@dataclass
class BatchResult:
    """一次批量自动初值的结果。``failed`` 是没找到条纹或读不了的图（文件名 + 原因）。"""

    done: int = 0
    skipped: int = 0
    failed: list[str] = field(default_factory=list)


@dataclass
class ImageStatus:
    rel: str                    # 相对 images_dir 的路径（正斜杠）
    state: str                  # STATE_*
    annotator: str = ""
    saved_at: str = ""


def needs_auto_init(project: Project, img_path: Path, overwrite_unreviewed: bool) -> bool:
    """这张图要不要（重新）出自动初值。

    没有标注文件的 always 要；有标注的只在 ``overwrite_unreviewed`` 且这份标注是纯自动值
    （未复核、没有人工 / 插值列和控制点）时重算——人的改动永远不会被批量操作覆盖。
    """
    lp = label_path_for(project, img_path)
    if not lp.is_file():
        return True
    return overwrite_unreviewed and lio.is_pure_auto(
        lio.load_meta(lp, meta_file=meta_path_for(project, img_path)))


def batch_auto(project: Project, images: list[Path], should_stop=None, progress=None,
               overwrite_unreviewed: bool = False, skip=()) -> BatchResult:
    """给 ``images`` 逐张出自动初值并保存（未复核）。``skip`` 里的下标不动（比如界面上正开着的这张）。

    ``progress(已处理张数)`` 每张图调用一次（含跳过的）；``should_stop()`` 为真就停。
    """
    res = BatchResult()
    skip = set(skip)
    for i, p in enumerate(images):
        if should_stop is not None and should_stop():
            break
        if i in skip or not needs_auto_init(project, p, overwrite_unreviewed):
            res.skipped += 1
        else:
            try:
                open_document(project, p, i, images, with_prev=False, reinit=True).save(reviewed=False)
                res.done += 1
            except (ValueError, OSError) as e:
                res.failed.append(f"{p.name}: {e}")
        if progress is not None:
            progress(i + 1)
    return res


def image_status(project: Project, img_path: Path) -> ImageStatus:
    """只读标注文件和元数据（不读图像）。"""
    rel = img_path.resolve().relative_to(Path(project.images_dir).resolve()).as_posix()
    lp = label_path_for(project, img_path)
    if not lp.is_file():
        return ImageStatus(rel, STATE_NONE)
    meta = lio.load_meta(lp, meta_file=meta_path_for(project, img_path)) or {}
    state = STATE_REVIEWED if meta.get("reviewed") else STATE_LABELED
    return ImageStatus(rel, state, str(meta.get("annotator") or ""), str(meta.get("saved_at") or ""))


def project_status(project: Project, images: list[Path]) -> list[ImageStatus]:
    return [image_status(project, p) for p in images]
