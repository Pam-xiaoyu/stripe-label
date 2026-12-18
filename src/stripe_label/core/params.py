"""自动初值的可调参数：项目文件 ``settings.auto_init`` 里可以按数据集改，缺省是内置的一套。

内置的一套是在 1920×1080、条纹半高宽约 9–12 行、峰值饱和的图上调出来的。换一类图
（条纹偏暗、偏粗，或者分辨率差得多）时，自动初值可能一条线都找不到——这时改项目文件里
的参数，不用改代码。各参数的含义和调法见 README 的"自动初值参数"一节。
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, fields
from typing import Any, Mapping

#: "无检测"状态每列停留的代价。候选的代价低于它才会被选中；对比度恰好等于
#: ``min_contrast`` 的亮带，候选代价正好也是它。
NO_DETECTION_COST = 0.3
#: 半高宽超过 ``wide_fwhm`` 的候选加这么多代价（弧光饱和的宽亮带）
WIDE_PENALTY = 2.0
#: 半高宽不到 ``thin_fwhm`` 行的候选加 ``THIN_PENALTY``（镜面反射的细线；项目文件里把
#: ``thin_fwhm`` 设成 0 就不惩罚细带）
THIN_PENALTY = 0.5
#: 近旁有更亮结构的候选加的代价
NEARBY_PENALTY = 2.0


@dataclass(frozen=True)
class AutoInitParams:
    """一份数值。行数都是像素行，对比度都是 0–255 灰度级的差。"""

    min_contrast: float = 140.0
    prominence: float = 60.0
    max_fwhm: float = 24.0
    wide_fwhm: float = 16.0
    thin_fwhm: float = 2.5
    fit_radius: int = 14
    refit_radius: int = 8

    @property
    def contrast_scale(self) -> float:
        """候选代价 = 1 − min(对比度, 该尺度) / 该尺度。默认值下恰好是 200（与旧常数一致）。"""
        return self.min_contrast * 10.0 / 7.0

    @classmethod
    def from_settings(cls, settings: Mapping[str, Any] | None) -> AutoInitParams:
        """从项目设置的 ``auto_init`` 读；没写就是缺省值。写错键名、越界都抛 ``ValueError``。"""
        data = (settings or {}).get("auto_init")
        if data is None:
            return cls()
        if not isinstance(data, Mapping):
            raise ValueError("auto_init 必须是一个对象（键值对）")
        names = [f.name for f in fields(cls)]
        unknown = sorted(str(k) for k in data if k not in names)
        if unknown:
            raise ValueError(f"auto_init 里有不认识的参数 {unknown}；可以设的是 {names}")
        kw: dict[str, Any] = {}
        for name in names:
            if name not in data:
                continue
            v = data[name]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                raise ValueError(f"auto_init.{name} 必须是有限数字，现在是 {v!r}")
            if name.endswith("radius"):
                if float(v) != int(v):
                    raise ValueError(f"auto_init.{name} 是行数，必须是整数，现在是 {v!r}")
                kw[name] = int(v)
            else:
                kw[name] = float(v)
        params = cls(**kw)
        params.validate()
        return params

    def validate(self) -> None:
        if self.min_contrast <= 0:
            raise ValueError("auto_init.min_contrast 必须大于 0")
        if self.prominence <= 0:
            raise ValueError("auto_init.prominence 必须大于 0")
        if not 0 < self.wide_fwhm < self.max_fwhm:
            raise ValueError("auto_init 需要 0 < wide_fwhm < max_fwhm")
        if not 0 <= self.thin_fwhm < self.wide_fwhm:
            raise ValueError("auto_init 需要 0 ≤ thin_fwhm < wide_fwhm（thin_fwhm 设 0 表示不惩罚细带）")
        if self.fit_radius < 4 or self.refit_radius < 2:
            raise ValueError("auto_init.fit_radius 至少 4，refit_radius 至少 2（单位是行）")
        if self.max_fwhm >= 2 * self.fit_radius:
            raise ValueError("auto_init.max_fwhm 要小于 2×fit_radius，否则半高交点会落在拟合窗口之外")

    def as_settings(self) -> dict[str, Any]:
        return asdict(self)
