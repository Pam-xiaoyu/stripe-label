"""命令行子命令的实现（不开界面）：auto / stats / merge / audit。"""

from __future__ import annotations

import csv
import json
import shutil
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

from .core import io as lio
from .core.batch import STATE_LABELED, STATE_NONE, STATE_REVIEWED, batch_auto, project_status
from .core.doc import open_document
from .core.project import Project, dir_writable, label_path_for, load_project, scan_images

META_DIR = "_meta"


def _load(project_path: str) -> tuple[Project, list[Path]]:
    project = load_project(project_path)
    return project, scan_images(project)


def _eprint(msg: str) -> None:
    print(msg, file=sys.stderr)


def cmd_auto(args) -> int:
    """批量自动初值。没有标注文件的图都会算；``--overwrite-unreviewed`` 时纯自动值的未复核标注也重算。"""
    project, images = _load(args.project)
    total = len(images)
    print(f"{total} images")
    for d in (project.labels_dir, project.meta_dir_resolved()):
        if not dir_writable(d):
            _eprint(f"cannot create files in {d} - fix the folder (permissions / integrity level) first")
            return 2
    ticks = {"n": 0}

    def tick(n: int) -> None:
        if n == total or n - ticks["n"] >= 25:
            print(f"\r{n}/{total}", end="", flush=True)
            ticks["n"] = n

    res = batch_auto(project, images, progress=tick, overwrite_unreviewed=args.overwrite_unreviewed)
    print()
    print(f"auto-init: {res.done} computed, {res.skipped} skipped, {len(res.failed)} failed / no stripe found")
    for line in res.failed[:20]:
        print("   ", line)
    if len(res.failed) > 20:
        print(f"    ... {len(res.failed) - 20} more")
    return 0


def cmd_stats(args) -> int:
    """总数 / 已复核 / 已标未复核 / 无标注，可按标注人或按子目录分组。"""
    project, images = _load(args.project)
    rows = project_status(project, images)

    def key(rel: str, annotator: str) -> str:
        if args.by == "annotator":
            return annotator or "(unknown)"
        if args.by == "dir":
            return rel.rsplit("/", 1)[0] if "/" in rel else "(top)"
        return "all"

    groups: dict[str, dict[str, int]] = defaultdict(lambda: {STATE_REVIEWED: 0, STATE_LABELED: 0, STATE_NONE: 0})
    for r in rows:
        groups[key(r.rel, r.annotator)][r.state] += 1
    if args.json:
        print(json.dumps(groups, ensure_ascii=False, indent=1))
        return 0

    w = max([len(g) for g in groups] + [len("group")])
    print(f"{'group':<{w}}  {'images':>6}  {'reviewed':>8}  {'labeled':>7}  {'none':>4}  {'done':>5}")
    for g in sorted(groups):
        d = groups[g]
        n = sum(d.values())
        print(f"{g:<{w}}  {n:>6}  {d[STATE_REVIEWED]:>8}  {d[STATE_LABELED]:>7}  "
              f"{d[STATE_NONE]:>4}  {100 * d[STATE_REVIEWED] / n:>4.0f}%")
    return 0


def _pick(cands: list[tuple], rel: str, keep_first: bool, conflicts: list[dict]) -> tuple:
    """多个来源里选一份：已复核优先，其次有元数据，再次 saved_at 新的。已复核且内容不同算冲突。"""
    def rank(c):
        si, txt, meta_file, meta = c
        if keep_first:
            return (0 if meta.get("reviewed") else 1, -si)          # 先出现的优先（倒序排时大的在前）
        return (1 if meta.get("reviewed") else 0, 1 if meta else 0, str(meta.get("saved_at") or ""), -si)

    ordered = sorted(cands, key=rank, reverse=True)
    reviewed = [c for c in cands if c[3].get("reviewed")]
    texts = {c[1].read_text(encoding="utf-8") for c in reviewed}
    if len(texts) > 1:
        best = ordered[0]
        conflicts.append({
            "label": rel,
            "chosen": str(best[1]),
            "annotator": best[3].get("annotator", ""),
            "saved_at": best[3].get("saved_at", ""),
            "others": [{"source": str(c[1]), "annotator": c[3].get("annotator", ""), "saved_at": c[3].get("saved_at", "")}
                       for c in reviewed if c[1] != best[1]],
        })
    return ordered[0]


def cmd_merge(args) -> int:
    """合并几个标注目录（镜像结构相同）。按相对路径取并集；同一张图多人已复核且内容不同时记冲突。"""
    out = Path(args.out)
    sources = [Path(s) for s in args.sources]
    for s in sources:
        if not s.is_dir():
            _eprint(f"not a directory: {s}")
            return 2
    entries: dict[str, list[tuple]] = defaultdict(list)
    for si, src in enumerate(sources):
        for txt in sorted(src.rglob("*.txt")):
            rel = txt.relative_to(src)
            if rel.parts[0] == META_DIR:
                continue
            meta_file = src / META_DIR / rel.with_suffix(".json")
            meta = lio.load_meta(txt, meta_file=meta_file if meta_file.is_file() else None) or {}
            entries[rel.as_posix()].append((si, txt, meta_file, meta))

    (out / META_DIR).mkdir(parents=True, exist_ok=True)
    conflicts: list[dict] = []
    n = 0
    for rel, cands in sorted(entries.items()):
        _si, txt, meta_file, _meta = _pick(cands, rel, args.keep_first, conflicts)
        dst = out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(txt, dst)
        if meta_file.is_file():
            dst_meta = out / META_DIR / rel
            dst_meta = dst_meta.with_suffix(".json")
            dst_meta.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(meta_file, dst_meta)
        n += 1
    cf = out / "_merge_conflicts.json"
    if conflicts:
        cf.write_text(json.dumps(conflicts, ensure_ascii=False, indent=1), encoding="utf-8")
    elif cf.exists():
        cf.unlink()
    print(f"merged {n} labels from {len(sources)} folders into {out}; conflicts: {len(conflicts)}"
          + (f" (see {cf.name})" if conflicts else ""))
    return 0


def cmd_audit(args) -> int:
    """逐图审计并导出 CSV：有效列占比、孔洞数、人工占比、控制点、告警数、最大跳变。"""
    project, images = _load(args.project)
    rows: list[dict] = []
    for i, p in enumerate(images):
        rel = p.relative_to(project.images_dir).as_posix()
        lp = label_path_for(project, p)
        row: dict = {"image": rel, "has_label": int(lp.is_file())}
        rows.append(row)
        if not lp.is_file():
            continue
        try:
            doc = open_document(project, p, i, images, with_prev=False)
        except (ValueError, OSError) as e:
            row["error"] = f"{type(e).__name__}: {e}"
            continue
        ok = np.isfinite(doc.st.y)
        cols = np.flatnonzero(ok)
        row.update(reviewed=int(doc.st.reviewed), annotator=doc.annotator)
        if cols.size:
            x1, x2 = int(cols[0]), int(cols[-1])
            inside = ok[x1:x2 + 1]
            jumps = np.abs(np.diff(doc.st.y[cols]))
            row.update(
                valid_cols=int(ok.sum()), first=x1, last=x2,
                valid_share=round(float(inside.mean()), 4),
                invalid_runs=int((inside[1:] & ~inside[:-1]).sum()),
                manual_share=round(float((doc.st.src == lio.SRC_MANUAL).sum() / ok.sum()), 4),
                interp_share=round(float((doc.st.src == lio.SRC_INTERP).sum() / ok.sum()), 4),
                pinned=int(doc.st.pinned.sum()),
                alerts=int(doc.alerts_mask().sum()),
                jump_max_px=round(float(jumps.max()), 2) if jumps.size else 0.0,
            )

    names: list[str] = []
    for r in rows:
        names += [k for k in r if k not in names]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8-sig") as f:       # 带 BOM：Excel 打开中文不乱码
        w = csv.DictWriter(f, fieldnames=names)
        w.writeheader()
        w.writerows(rows)

    labelled = [r for r in rows if r.get("valid_cols")]
    print(f"{len(rows)} images, {sum(r['has_label'] for r in rows)} with a label file -> {out}")
    if labelled:
        shares = sorted(r["valid_share"] for r in labelled)
        print(f"valid share: median {np.median(shares):.2f}, min {shares[0]:.2f}; "
              f"{sum(r['alerts'] > 0 for r in labelled)} images with alerts; "
              f"{sum(r['invalid_runs'] > 0 for r in labelled)} images with holes")
        worst = sorted(labelled, key=lambda r: (-r["alerts"], -r["invalid_runs"]))[:5]
        for r in worst:
            print(f"   {r['image']}: alerts {r['alerts']}, holes {r['invalid_runs']}, "
                  f"valid {r['valid_share']:.2f}, manual {r['manual_share']:.2f}")
    errs = [r for r in rows if "error" in r]
    for r in errs[:10]:
        print(f"   error {r['image']}: {r['error']}")
    return 0
