# stripe-label

半自动激光条纹中心线标注工具：算法自动初值 + 人工细微校正。
（README 的完整版随界面轮次补齐；当前是仓库骨架说明。）

## 现状

- `src/stripe_label/core/`：与界面无关的算法与 IO（中心定义、DP 自动初值、
  编辑操作与撤销、v2 标注读写、项目文件映射）。已与原研究实现做过逐位对拍。
- 界面（Qt）、命令行子命令、exe 打包在后续版本。

## 开发

```bash
uv venv && uv pip install -e ".[dev]"
pytest -q
```

## 许可证

MIT。
