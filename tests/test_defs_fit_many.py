"""`fit_many`（向量化多列拟合）必须与逐列 `fit_at` 同结果。"""

import numpy as np
import pytest

from stripe_label.core.defs import R_FIT, fit_at, fit_many, prep_derivs

from tests.helpers import synthetic_scene


def _compare(g, cols, rows, r):
    g1 = prep_derivs(g)
    fc = fit_many(g, g1, cols, rows, r=r)
    for k, (x, y) in enumerate(zip(cols, rows)):
        f = fit_at(g, g1, int(x), float(y), r=r)
        assert f is not None
        for name in ("midline", "band", "ridge", "fwhm"):
            a, b = getattr(f, name), getattr(fc, name)[k]
            assert (np.isnan(a) and np.isnan(b)) or a == pytest.approx(b, abs=1e-9), (name, x, y)
        assert f.contrast == pytest.approx(fc.contrast[k], abs=1e-9)
        assert bool(f.nearby_bright) == bool(fc.nearby_bright[k])
        assert bool(f.ok) == bool(fc.ok[k])


@pytest.mark.parametrize("r", [R_FIT, 8])
def test_fit_many_matches_fit_at(r):
    g, y_truth, _x1, _x2 = synthetic_scene(seed=1)
    rng = np.random.default_rng(0)
    cols = rng.integers(0, g.shape[1], size=400)
    rows = rng.uniform(0.0, g.shape[0] - 1.0, size=400)        # 含贴近上下边缘的行
    _compare(g, cols, rows, r)


def test_fit_many_matches_on_true_line():
    g, y_truth, _x1, _x2 = synthetic_scene(seed=2)
    cols = np.arange(g.shape[1])
    _compare(g, cols, y_truth, R_FIT)


def test_fit_many_center_fallback_and_empty():
    g, y_truth, _x1, _x2 = synthetic_scene(seed=3)
    g1 = prep_derivs(g)
    fc = fit_many(g, g1, [10, 400, 790], y_truth[[10, 400, 790]])
    c = fc.center("midline")
    assert np.isfinite(c[0]) and np.isfinite(c[2])
    # 算不出的列回退后仍是 NaN；空输入不报错
    empty = fit_many(g, g1, [], [])
    assert empty.midline.size == 0 and empty.center("band").size == 0


def test_fit_many_is_fast():
    import time

    g, y_truth, _x1, _x2 = synthetic_scene(h=1080, w=1920, seed=4)
    g1 = prep_derivs(g)
    cols = np.arange(1920)
    t = time.perf_counter()
    fit_many(g, g1, cols, y_truth, r=R_FIT)
    assert time.perf_counter() - t < 0.05          # 1920 列 50 毫秒以内
