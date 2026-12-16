"""Small, dependency-free meta-analysis helpers used to summarize comparisons.

The REML estimator matches metafor's ``rma(method="REML")`` on the BCG and
writing-to-learn datasets to six decimals (see benchmarks/real).
"""

from __future__ import annotations

import math
from collections.abc import Sequence

Z95 = 1.959963984540054


def from_ci(
    estimate: float, low: float, high: float, *, ratio: bool, level: float = 0.95
) -> tuple[float, float]:
    """Convert a reported estimate and symmetric CI into (analysis-scale estimate, SE).

    Ratio measures (OR, RR, HR, rate ratio) are analysed on the log scale.
    Only 95% intervals use the exact constant. Other levels use a normal quantile.
    """
    if not low < high:
        raise ValueError("confidence limits must be ordered")
    z = Z95 if level == 0.95 else _normal_quantile(0.5 + level / 2)
    if ratio:
        if min(estimate, low, high) <= 0:
            raise ValueError("ratio measures must be positive")
        return math.log(estimate), (math.log(high) - math.log(low)) / (2 * z)
    return estimate, (high - low) / (2 * z)


def _normal_quantile(p: float) -> float:
    # Acklam's rational approximation, accurate to about 1e-9.
    a = [
        -39.69683028665376,
        220.9460984245205,
        -275.9285104469687,
        138.357751867269,
        -30.66479806614716,
        2.506628277459239,
    ]
    b = [
        -54.47609879822406,
        161.5858368580409,
        -155.6989798598866,
        66.80131188771972,
        -13.28068155288572,
    ]
    c = [
        -0.007784894002430293,
        -0.3223964580411365,
        -2.400758277161838,
        -2.549732539343734,
        4.374664141464968,
        2.938163982698783,
    ]
    d = [0.007784695709041462, 0.3224671290700398, 2.445134137142996, 3.754408661907416]
    if p < 0.02425:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1
        )
    if p > 1 - 0.02425:
        return -_normal_quantile(1 - p)
    q = p - 0.5
    r = q * q
    return (
        (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5])
        * q
        / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)
    )


def reml(yi: Sequence[float], vi: Sequence[float]) -> dict[str, float]:
    """Random-effects REML pooling by Fisher scoring.

    Returns the estimate, its standard error, a 95% CI, tau^2, I^2 and Q.
    """
    k = len(yi)
    if k != len(vi) or k < 2 or min(vi) <= 0:
        raise ValueError("need at least two estimates with positive variances")
    tau2 = 0.0
    for _ in range(1000):
        w = [1 / (v + tau2) for v in vi]
        sw = sum(w)
        mu = sum(wi * y for wi, y in zip(w, yi, strict=True)) / sw
        sw2 = sum(wi * wi for wi in w)
        score = sum(wi * wi * (y - mu) ** 2 for wi, y in zip(w, yi, strict=True)) - (sw - sw2 / sw)
        info = sw2 - 2 * sum(wi**3 for wi in w) / sw + (sw2 / sw) ** 2
        new = max(0.0, tau2 + score / info)
        done = abs(new - tau2) < 1e-12
        tau2 = new
        if done:
            break
    w = [1 / (v + tau2) for v in vi]
    mu = sum(wi * y for wi, y in zip(w, yi, strict=True)) / sum(w)
    se = math.sqrt(1 / sum(w))
    fixed = [1 / v for v in vi]
    mu_fe = sum(wi * y for wi, y in zip(fixed, yi, strict=True)) / sum(fixed)
    q = sum(wi * (y - mu_fe) ** 2 for wi, y in zip(fixed, yi, strict=True))
    i2 = max(0.0, (q - (k - 1)) / q) if q > 0 else 0.0
    return {
        "estimate": mu,
        "se": se,
        "ci_low": mu - Z95 * se,
        "ci_high": mu + Z95 * se,
        "tau2": tau2,
        "i2": i2,
        "q": q,
    }
