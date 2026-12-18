"""自动初值的可调参数：项目文件 ``settings.auto_init`` 里可以按数据集改，缺省是内置的一套。

内置的一套是在 1920×1080、条纹半高宽约 9–12 行、峰值饱和的图上调出来的。换一类图
（条纹偏暗、偏粗，或者分辨率差得多）时，自动初值可能一条线都找不到——这时改项目文件里
的参数，不用改代码。各参数的含义和调法见 README 的"自动初值参数"一节。
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, fields
from typing import Any, Mapping

from ..i18n import tr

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
        """从项目设置的 ``auto_init`` 读；没写就是缺省值。写错键名、越界都抛 ``ValueError``（文案跟界面语言）。"""
        data = (settings or {}).get("auto_init")
        if data is None:
            return cls()
        if not isinstance(data, Mapping):
            raise ValueError(tr("err_aip_object"))
        names = [f.name for f in fields(cls)]
        unknown = sorted(str(k) for k in data if k not in names)
        if unknown:
            raise ValueError(tr("err_aip_unknown", unknown=unknown, allowed=names))
        kw: dict[str, Any] = {}
        for name in names:
            if name not in data:
                continue
            v = data[name]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                raise ValueError(tr("err_aip_number", name=name, value=repr(v)))
            if name.endswith("radius"):
                if float(v) != int(v):
                    raise ValueError(tr("err_aip_integer", name=name, value=repr(v)))
                kw[name] = int(v)
            else:
                kw[name] = float(v)
        params = cls(**kw)
        params.validate()
        return params

    def validate(self) -> None:
        if self.min_contrast <= 0:
            raise ValueError(tr("err_aip_positive", name="min_contrast"))
        if self.prominence <= 0:
            raise ValueError(tr("err_aip_positive", name="prominence"))
        if not 0 < self.wide_fwhm < self.max_fwhm:
            raise ValueError(tr("err_aip_wide_lt_max"))
        if not 0 <= self.thin_fwhm < self.wide_fwhm:
            raise ValueError(tr("err_aip_thin_lt_wide"))
        if self.fit_radius < 4 or self.refit_radius < 2:
            raise ValueError(tr("err_aip_fit_min"))
        if self.max_fwhm >= 2 * self.fit_radius:
            raise ValueError(tr("err_aip_max_lt_fit"))

    def as_settings(self) -> dict[str, Any]:
        return asdict(self)
