# stripe-label

半自动激光条纹中心线标注工具：算法给出初值，人工只改不准的地方。

给一张大致水平的激光条纹图（任意分辨率），工具沿条纹逐列算出中心（默认"半高宽中点"），
在放大视图里叠加显示；标注者用框选重算、单击设点、控制点连线、重新跟踪、删除、撤销
六个操作修正，按空格复核并进入下一张。界面中英双语。

## 目录

```
src/stripe_label/
  core/        与界面无关：中心定义（defs）、自动初值（autoinit）、编辑操作（edit）、
               标注读写（io）、项目文件与路径映射（project）、单张图的文档模型（doc）
  i18n/        中英文案
  ui/          界面：主视图（view）、概览条、剖面、文件列表、编辑动作（actions）、
               主窗口（app）、后台任务（tasks）、对话框、主题、几何约定（geometry）
tests/         pytest；selfcheck_gui.py 是真实窗口下的手动自检
```

约定：

- 图像 `images_dir/a/b/c.jpg` 的标注写到 `labels_dir/a/b/c.txt`，元数据写到 `meta_dir/a/b/c.json`
  （与图像严格同名，镜像目录结构）。项目文件 `*.stripelabel.json` 记录这几个目录。
- 标注文件三行：第 1 行每列一个中心行号（两位小数，`-1` = 该列无效），第 2 行首末有效列，
  第 3 行起是注释。旧的两行整数格式也能读。
- 装载和保存都在后台线程，界面线程只负责绘制和响应输入。
- `reference_dir`（可选）是只读的参照旧标注，工具从不往那里写。

## 开发

```bash
uv venv && uv pip install -e ".[dev]"
pytest -q                                    # 离屏界面测试，不需要显示器
python -m ruff check src tests
python tests/selfcheck_gui.py                # 真实窗口自检（会弹出窗口）
```

## 许可证

MIT。
