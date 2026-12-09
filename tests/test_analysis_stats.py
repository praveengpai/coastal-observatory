import json

import numpy as np
import pytest

from app.analysis import stats as S


def test_fisher():
    assert S.fisher_exact(1, 3, 3, 1) == pytest.approx(0.4857, abs=1e-4)
    assert S.fisher_exact(8, 2, 1, 5) == pytest.approx(0.03497, abs=1e-5)


def test_chi2_sf():
    assert S.chi2_sf(3.841459, 1) == pytest.approx(0.05, abs=1e-5)
    assert S.chi2_sf(5.991465, 2) == pytest.approx(0.05, abs=1e-5)
    assert S.chi2_sf(0, 3) == 1.0


def test_norm():
    assert S.norm_cdf(0) == pytest.approx(0.5)
    assert S.norm_sf_two_sided(1.96) == pytest.approx(0.05, abs=1e-3)


def test_chi2_contingency():
    r = S.chi2_contingency([[10, 20], [20, 10], [0, 0]])
    assert r["dof"] == 1 and r["chi2"] == pytest.approx(6.6667, abs=1e-3)
    assert r["cramers_v"] == pytest.approx(0.3333, abs=1e-3)
    assert S.chi2_contingency([[1, 2]]) is None


def test_wilson():
    w = S.wilson(5, 10)
    assert (w["pct"], w["lo"], w["hi"]) == (50.0, 23.7, 76.3)
    assert S.wilson(0, 0)["pct"] is None


def test_two_by_two():
    r = S.two_by_two(10, 20, 5, 40)
    assert r["or"] == 4.0
    assert r["rr"] == pytest.approx((10 / 30) / (5 / 45), abs=1e-3)
    assert r["or_ci"][0] < 4.0 < r["or_ci"][1]
    assert r["paf"] > 0 and r["p"] < 0.05
    assert S.two_by_two(0, 0, 3, 4) is None
    z = S.two_by_two(0, 5, 3, 4)
    assert z["small"] and z["or"] is not None
    json.dumps(r)


def test_bh():
    assert S.bh_adjust([0.01, 0.04, 0.03, 0.2]) == [0.04, 0.0533, 0.0533, 0.2]
    assert S.bh_adjust([0.01, None, 0.03]) == [0.02, None, 0.03]


def test_logistic_binary_matches_cross_product():
    # exposed: 30 with / 20 without ; unexposed: 10 with / 40 without
    x = [1] * 50 + [0] * 50
    y = [1] * 30 + [0] * 20 + [1] * 10 + [0] * 40
    r = S.fit_glm(np.array(x).reshape(-1, 1), y, ["exp"])
    assert r["fitted"] and r["converged"]
    t = r["terms"][1]
    assert t["effect"] == round((30 * 40) / (20 * 10), 3)
    assert t["effect_name"] == "OR"
    assert 0.5 < r["fit"]["auc"] < 1
    json.dumps(r)


def test_guards():
    r = S.fit_glm([[0], [1]], [0, 1], ["x"])
    assert r["fitted"] is False and r["n"] == 2
    r = S.fit_glm([[0], [1], [0], [1], [1]], [1, 1, 1, 1, 1], ["x"])
    assert r["fitted"] is False and "variation" in r["reason"]
    r = S.fit_glm([[0, 1], [1, 2], [0, 1], [1, 2], [0, 1], [1, 2]], [0, 1, 0, 1, 1, 0], ["a", "b"])
    assert r["fitted"] is False and "singular" in r["reason"]
    X = np.column_stack([np.ones(20), np.arange(20) % 2])
    r = S.fit_glm(X, [0, 1] * 10, ["const", "x"])
    assert "dropped constant: const" in r["warnings"]


def test_separation_and_firth():
    x = np.array([0, 0, 0, 0, 0, 1, 1, 1, 1, 1], dtype=float).reshape(-1, 1)
    y = [0, 0, 0, 0, 0, 1, 1, 1, 1, 1]
    plain = S.fit_glm(x, y, ["x"])
    assert "possible separation: use Firth" in plain["warnings"]
    f = S.fit_glm(x, y, ["x"], firth=True)
    assert f["fitted"]
    for t in f["terms"]:
        assert t["coef"] is not None and abs(t["coef"]) < 10
        assert t["se"] is not None
    assert "possible separation: use Firth" not in f["warnings"]
    assert f["terms"][1]["coef"] > 0


def test_poisson_binary_irr():
    x = [1] * 6 + [0] * 6
    y = [4, 6, 5, 7, 3, 5] + [2, 1, 2, 3, 1, 3]
    r = S.fit_glm(np.array(x).reshape(-1, 1), y, ["g"], family="poisson")
    assert r["fitted"] and r["events"] == sum(y)
    assert r["terms"][1]["effect"] == pytest.approx((30 / 6) / (12 / 6), abs=1e-3)
    assert r["terms"][1]["effect_name"] == "IRR"
    assert "dispersion" in r["fit"]
    json.dumps(r)


def test_poisson_offset():
    x = [1] * 4 + [0] * 4
    y = [10, 12, 8, 10, 5, 5, 4, 6]
    off = np.log([100.0] * 4 + [50.0] * 4)
    r = S.fit_glm(np.array(x).reshape(-1, 1), y, ["g"], family="poisson", offset=off)
    assert r["terms"][1]["effect"] == pytest.approx((40 / 400) / (20 / 200), abs=1e-3)


def test_linear_noiseless():
    xv = np.arange(10, dtype=float)
    r = S.fit_glm(xv.reshape(-1, 1), 1 + 2 * xv, ["x"], family="linear")
    assert r["fitted"] and r["events"] is None
    assert r["terms"][0]["coef"] == pytest.approx(1.0, abs=1e-6)
    assert r["terms"][1]["coef"] == pytest.approx(2.0, abs=1e-6)
    assert r["fit"]["r2"] == pytest.approx(1.0, abs=1e-6)


def test_auc():
    assert S.auc([0, 0, 1, 1], [0.1, 0.4, 0.35, 0.8]) == 0.75
    assert S.auc([0, 1], [0.5, 0.5]) == 0.5
    assert S.auc([1, 1], [0.1, 0.2]) is None


def test_mann_kendall():
    r = S.mann_kendall(list(range(1, 11)))
    assert r["direction"] == "rising" and r["sen_slope"] == 1.0 and r["s"] == 45
    assert S.mann_kendall([5, 4, 3, 2, 1, None])["direction"] == "falling"
    assert S.mann_kendall([1, 2, 3])["direction"] == "too few points"
    assert S.mann_kendall([1, 2, 3])["p"] is None
    assert S.mann_kendall([3, 1, 4, 1, 5, 9, 2, 6])["direction"] in ("rising", "no trend")


def test_haversine():
    assert S.haversine_km(0, 0, 0, 1) == pytest.approx(111.19, abs=0.1)
    assert S.haversine_km(10, 20, 10, 20) == 0


def _clusters():
    coords = [(0.0 + 0.001 * i, 0.0 + 0.001 * (i % 3)) for i in range(8)]
    coords += [(1.0 + 0.001 * i, 1.0 + 0.001 * (i % 3)) for i in range(8)]
    vals = [10, 11, 12, 10, 11, 13, 12, 10] + [1, 0, 2, 1, 0, 1, 2, 1]
    return coords, vals


def test_morans_and_gi_star():
    coords, vals = _clusters()
    assert S.distance_weights(coords).sum() > 0  # default band works
    W = S.distance_weights(coords, band_km=5)
    assert W.shape == (16, 16) and np.trace(W) == 0
    assert W[0, 1] == 1 and W[0, 8] == 0
    m = S.morans_i(vals, W)
    assert m["I"] > 0.5 and m["p"] < 0.01 and m["expected"] == pytest.approx(-1 / 15, abs=1e-4)
    gi = S.getis_ord_gi_star(vals, W)
    assert len(gi) == 16
    assert gi[0]["z"] > 0 and gi[0]["class"].startswith("hot")
    assert gi[12]["z"] < 0 and gi[12]["class"].startswith("cold")
    assert S.morans_i([1, 1, 1, 1], np.ones((4, 4))) is None
    assert S.morans_i([1, 2], np.ones((2, 2))) is None
    json.dumps([m, gi])


def test_summary_quantiles():
    s = S.summary([1, 2, None, float("nan"), 3, 4])
    assert s["n"] == 4 and s["mean"] == 2.5 and s["median"] == 2.5 and s["max"] == 4
    assert S.quantiles([], (0.5,)) == [None]
    assert S.quantiles([1, 2, 3], (0.5,)) == [2.0]
    assert S.summary([])["n"] == 0
