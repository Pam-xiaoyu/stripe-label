# stripe-label

[English](README.en.md)

半自动激光条纹中心线标注工具：算法先给出整条中心线，人只改不准的地方。

![界面](docs/screenshot.png)

给一张大致水平的激光条纹图，工具沿每一列算出条纹中心（默认取"半高宽中点"），把线叠在放大视图上。
标注者看一遍，用框选重算、单击设点、控制点连线、重新跟踪、删除、撤销六种操作修正，按空格标记复核并进入下一张。
界面中英双语。

## 适合什么图

- 单相机拍摄的激光条纹图（线结构光）。条纹要**大致水平**、每一列只有一个中心；竖直或很陡的条纹（相邻列跳变超过 8 行）会断开。
- 任意分辨率；彩色图按灰度处理；jpg / jpeg / png / bmp / tif。
- 自动初值的默认参数是为 **1920×1080、条纹半高宽 9–12 行、峰值饱和** 的图调的。条纹更暗、更粗、更细，或者分辨率差得多的图，要先改项目文件里的参数（见"自动初值参数"）；不改的话默认参数可能一条线都找不到。

## 安装

需要 Python 3.10 及以上。

```bash
pip install git+https://github.com/Pam-xiaoyu/stripe-label
stripe-label                      # 打开界面
```

从源码运行：

```bash
git clone https://github.com/Pam-xiaoyu/stripe-label
cd stripe-label
python -m venv .venv
.venv\Scripts\activate            # Windows；Linux / macOS 用 source .venv/bin/activate
pip install -e .
stripe-label
```

Linux 上 PySide6 要用系统的 OpenGL、字体和 xkb 库，精简的服务器或容器里通常要先装：

```bash
sudo apt install libgl1 libegl1 libxkbcommon0 libfontconfig1 libdbus-1-3 libglib2.0-0 libxcb-cursor0
```

在没有显示器的机器上跑测试只要前六项（测试用离屏平台 `QT_QPA_PLATFORM=offscreen`）；要在桌面里打开窗口还得有
X11 的 xcb 库，Ubuntu 上常缺的是 `libxcb-cursor0`。

**Windows 免安装版**：到 [Releases](https://github.com/Pam-xiaoyu/stripe-label/releases) 下载 `StripeLabel-<版本>-win-x64.zip`，解压后双击
`StripeLabel.exe`，不需要 Python。命令行子命令在解压目录里也能用（`StripeLabel.exe auto …`）。程序没有数字签名，
被杀毒软件拦截时把解压目录加进白名单。

## 快速开始

1. 启动后点 **打开图像文件夹**，选图像所在的文件夹（子文件夹会递归读入）。
2. 确认标注目录（默认是图像文件夹同级的 `<文件夹名>_labels`），填标注人姓名。
3. 每张图的循环：**看** → **修** → **空格**。
   - 看：绿线是不是贴着亮带的正中间。滚轮缩放，方向键平移，`0` 回到整图。
   - 修：见下面的操作表。
   - 空格：标记为已复核并保存，进入下一张。有告警时第一次按只跳到告警处，再按一次才保存。
4. 全部标完，标注在标注目录里，与图像同名、目录结构相同。

工具栏的 **批量自动初值** 会给所有还没复核的图先算一遍线（已复核的不动），适合一开始先跑一遍再逐张修。
程序里按 `F1` 有简版说明；完整的用法见 [《标注指南》](docs/labeling-guide.zh.md)。

### 操作表

| 要做的事 | 操作 |
|---|---|
| 平移 / 缩放 | 方向键、中键拖动；滚轮（以光标为中心）；`0` 整图，`1` `2` `3` = 4 / 8 / 16 倍 |
| 框选一段 | 左键拖动；`X` 取消选区 |
| 一小段不准 | 框选 → `F`（在当前位置附近重算） |
| 个别列不对 | 在正确位置 `Ctrl+单击` |
| 一段弧线形状不对 | 沿正确位置 `Ctrl+单击` 点 3–5 个 → 框选 → `I`（连成平滑曲线） |
| 一张图里只有孤立的点 | 框选 → `I`：控制点一次连成线（新设的点本来就会自动和两侧的点连起来） |
| 条纹中间断开 | 断开处两端各 `Ctrl+单击` 一个控制点 → 框选中间那一段 → `B`（只删这一段连线，两端的点保留） |
| 整段跟丢 | 先 `Ctrl+单击` 一处正确位置 → 框选 → `Shift+F`（从这里重新跟踪） |
| 一整段不要了 | 框选 → `Delete`（标为无效） |
| 挪动选中段 | `Shift+↑/↓` 1 px；`Ctrl+Shift+↑/↓` 0.1 px；选区内中键拖动 |
| 标无效 / 恢复 | 右键拖过 / `Ctrl+右键`拖过；`V` 把选区在无效和恢复之间切换 |
| 沿用上一张 | `C` |
| 扩展到整条条纹 | `E` |
| 撤销 / 重做 | `Ctrl+Z` / `Ctrl+Y` |
| 翻图 | `D` / `A` 下一张 / 上一张；`U` 下一张未复核；点文件列表 |
| 其他 | `N` 下一个告警；`T` 平滑选区；`L` 两端补直线；`G` 切换亮度显示；`O` 显示参照旧标注；`K` 另外两种中心定义的参考线 |

控制点之间自动连成一条线（或几条），线经过的列都算标了，不用逐列标。
自动操作（重算、重跟踪、沿用上一张、扩展）不会覆盖人工设的值和控制点；人删掉的列（`Delete`、右键标无效、`B` 断开）也不会被重新连上。

## 输出格式

图像 `images/a/b/c.jpg` 对应两个文件：

- `labels/a/b/c.txt`：标注。第 1 行与图像等宽，每列一个中心行号（两位小数，像素坐标，`-1` 表示该列无效）；
  第 2 行 `x1 y1 x2 y2`，首末有效列及其行号取整；第 3 行起是 `# 键: 值` 注释。
- `labels/_meta/a/b/c.json`：元数据。`reviewed`（是否已复核）、`annotator`（标注人）、`tool_version`、
  `span`（标注范围 `[x1, x2]`）、`pinned`（控制点所在的列）、`src`（每一列的来源，游程编码 `[起点, 终点, 代码]`，
  0 无效 / 1 自动 / 2 人工 / 3 插值 / 4 人删掉的（断开、`Delete`、右键标无效）。

读标注：

```python
import numpy as np

def read_label(path, width):
    lines = [ln.strip() for ln in open(path, encoding="utf-8") if ln.strip()]
    y = np.array([float(v) for v in lines[0].split()])
    assert y.size == width, "图像宽度和标注不一致"
    ok = y != -1
    return np.where(ok, y, np.nan), ok      # 中心行号（无效列是 NaN）、有效列掩码
```

## 项目文件

"打开图像文件夹"会在图像文件夹的上一级生成 `<文件夹名>.stripelabel.json`。它是纯文本，可以手改：

```json
{
 "version": 1,
 "images_dir": "../datasets/demo/images",
 "labels_dir": "../datasets/demo_labels",
 "reference_dir": null,
 "settings": {
  "definition": "midline",
  "annotator": "张三"
 },
 "include": []
}
```

| 字段 | 含义 |
|---|---|
| `images_dir` | 图像文件夹，递归读入 |
| `labels_dir` | 标注目录，与图像同名、同目录结构；元数据在它的 `_meta/` 下（可以用 `meta_dir` 另指） |
| `reference_dir` | 可选。只读的参照旧标注，按 `O` 显示；检测不到条纹时沿用它并给出提示 |
| `settings.definition` | 中心定义：`midline`（半高宽中点，默认）、`band`（带宽范围重心）、`ridge`（一维 Steger 脊） |
| `settings.annotator` | 标注人，写进每张图的元数据 |
| `settings.label_set` | 可选。写进标注文件注释里的名字 |
| `settings.auto_init` | 可选。自动初值参数，见下一节 |
| `include` | 可选。文件名通配符列表（如 `["seq_a/*", "frame_01*"]`），只列出匹配的图 |

路径优先写成相对项目文件的，整个文件夹拷到别处照样能打开。同一个图像文件夹可以有多份项目文件
（比如几个人各一份）：再点"打开图像文件夹"时选"另存新项目"。

## 自动初值参数

自动初值先在每一列找亮带、算出中心候选，再用动态规划选出一条连贯的线。门限类的数值可以按数据集改：
用工具栏的 **自动初值参数…**（带默认值、量到的数和配方按钮），或者手改项目文件的 `settings.auto_init`。
不写就是默认值：

| 参数 | 默认 | 含义 |
|---|---|---|
| `min_contrast` | 140 | 亮带的对比度（峰值减背景，0–255）低于它就不当成条纹 |
| `prominence` | 60 | 找峰的突出度门限 |
| `max_fwhm` | 24 | 候选亮带的半高宽上限（行），超过的直接丢弃 |
| `wide_fwhm` | 16 | 半高宽超过它的候选加罚分（压弧光的饱和宽亮带） |
| `thin_fwhm` | 2.5 | 半高宽不到它的候选加罚分（压镜面反射的细线）；设 0 关闭 |
| `fit_radius` | 14 | 逐列拟合的半窗口（行） |
| `refit_radius` | 8 | 按 `F` 重算时的半窗口（行） |

**先量再调**：平移、缩放主视图，让一段条纹处在视图中间，再在条纹上单击把当前列放到那里。
右侧剖面面板顶上会显示这一列的**对比度**和**半高宽**。

默认参数在这几种情况下会失败，照着改（`c` 是量到的对比度，`f` 是量到的半高宽，单位行）：

| 现象 | 怎么改 |
|---|---|
| 条纹偏暗（`c` 不到 140），一条线都没有 | `min_contrast` = 0.6 `c`，`prominence` = 0.25 `c` |
| 条纹偏粗（`f` 超过约 20），一条线都没有，或按 `F` 之后变空 | `max_fwhm` = 2.5 `f`，`wide_fwhm` = 1.5 `f`，`fit_radius` = 1.5 `f`，`refit_radius` = `f`（取整） |
| 条纹很细（`f` 不到 2.5） | `thin_fwhm` = 0 |
| 分辨率比 1920×1080 高得多 | 同"条纹偏粗"：`f` 会跟着分辨率变大 |

这几组配方在合成图上验证过（对比度 40–200、半高宽 1.6–56 行、分辨率 1–6 倍，有效列都在 95% 以上，
中位误差不超过 0.2 px）。数值要满足 `thin_fwhm < wide_fwhm < max_fwhm < 2 × fit_radius`，
写错了在打开项目时或点确定时就会报错并指出是哪个参数。用对话框改完立即生效；手改项目文件的，要用
**打开项目文件** 重新打开才生效。已经保存的标注不受影响，新参数只用于还没标的图和批量自动初值重算的未复核图。

门限放得越低，弧光、飞溅这些干扰也越容易被当成条纹，调完先抽几张看看。

## 多人协作

每人一份项目文件：`images_dir` 相同，`annotator`、`labels_dir` 不同，`include` 各分一段。标完把各自的标注目录
交给汇总的人，用命令行处理：

```bash
stripe-label stats --project p.stripelabel.json --by annotator     # 每人标了多少、复核了多少
stripe-label auto --project p.stripelabel.json                     # 给还没标的图出自动初值
stripe-label merge --out merged a_labels b_labels                  # 合并；冲突清单在 merged/_merge_conflicts.json
stripe-label audit --project p.stripelabel.json --out audit.csv    # 逐图审计表，挑出可疑的图
```

`merge` 按相对路径取并集。同一张图两个人都复核了而内容不同算冲突：默认保留保存时间较新的，加 `--keep-first`
则保留命令行里先给的目录。完整流程见《标注指南》。

## 已知限制

- 只处理大致水平、每列单值的条纹，竖直段会断开。
- 自动初值的默认参数只在一类图上调过。别的图要先改参数；即使改了，在有些数据集上仍会有孔洞和漏检，要手工修。
  在另外三个公开条纹数据集上抽样试过，默认参数下不少图只能找到条纹的一部分，改参数后有改善但不彻底。
- 彩色图按灰度处理。
- 免安装版目前只有 Windows 的。别的系统从源码安装，或者自己运行 `python packaging/build_exe.py` 打包。

## 开发

```bash
git clone https://github.com/Pam-xiaoyu/stripe-label
cd stripe-label
python -m venv .venv && .venv\Scripts\activate       # Linux / macOS：source .venv/bin/activate
pip install -e ".[dev]"
pytest -q                                           # 离屏界面测试，不需要显示器
python -m ruff check src tests
python tests/selfcheck_gui.py --images 图像文件夹 [--labels 标注文件夹 --meta 元数据文件夹]
                                                    # 真实窗口自检（会弹出窗口），只在标注的副本上操作
python docs/screenshot.py                           # 重新生成 README 的截图（合成图）
stripe-label --screenshot shot.png --project P --lang zh_CN   # 用自己的数据渲染一张界面图，不开窗口
python packaging/build_exe.py                    # 打 Windows 免安装版到 dist/
```

在 Windows 和 Linux（Ubuntu 24.04）、Python 3.10–3.13 上测试过。

## 许可证

MIT。
