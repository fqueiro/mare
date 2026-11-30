"""Series computed from other tracked series, once those are fetched.

fetch = { source = "derived", op = "<op>", of = ["<id>", ...], n = <window>, k = <factor> }

    sub            of[0] - of[1], on the periods both have (a spread)
    ratio          100 * of[0] / of[1], on the periods both have
    rolling_sum    sum over the last n periods of of[0]
    rolling_ratio  100 * (sum of of[0]) / (sum of of[1]) over the last n periods
    scale          k * of[0]
    ytd            the total of monthly of[0] since January of each year; a year
                   whose months do not run from January without a gap is left
                   out where it starts mid-year, and a gap inside a year fails
    pct_change     100 * (of[0] / its previous period - 1), on consecutive periods:
                   a quarter's growth from a seasonally adjusted level
    ytd12          the total of the last 12 months from monthly totals since
                   January (of[0]): this year's total so far, plus last year's
                   December total, less last year's total at the same month; a
                   month lacking either of last year's values is left out
    real           the growth of of[0] relative to of[1] on a year earlier, in %:
                   100 * ((1 + g0/100) / (1 + g1/100) - 1), where each g is the
                   input's own year-on-year rate (kinds = "rate") or computed
                   from its level (kinds = "level"); kinds = ["level", "rate"]
                   deflates earnings by the CPI, for instance. mean = [1, 3]
                   (optional) averages each input's rate over that many
                   consecutive periods first: INE's earnings are an average over
                   the quarter ending in the month, so the CPI rate is averaged
                   over the same three months (the mean of three year-on-year
                   rates, which differs from the rate of the three-month average
                   index by hundredths of a point)

Rolling windows use only runs of consecutive periods. Inputs are read from the
data folder's series/<id>.json, Portugal only; `mare.fetch` runs derived series
after all others. A monthly input to a quarterly result is read at the months
that end quarters (March, June, September, December).
"""

import json

from .. import periods, sources

NAME = "Maré"
OPS = ("sub", "ratio", "rolling_sum", "rolling_ratio", "scale", "real", "ytd", "ytd12", "pct_change")


def page(spec: dict) -> str:
    return "https://github.com/fqueiro/mare/blob/main/tracking.toml"


def inputs(spec: dict) -> list[str]:
    return list(spec["of"])


def _doc(sid: str) -> dict:
    if sources.DATA is None:
        raise RuntimeError("mare.sources.DATA is not set")
    path = sources.DATA / "series" / f"{sid}.json"
    if not path.exists():
        raise ValueError(f"input series {sid} has no data file")
    return json.loads(path.read_text(encoding="utf-8"))


def _read(sid: str) -> list[tuple[str, float]]:
    return [(p, float(v)) for p, v in _doc(sid)["values"]["PT"]]


def _year_rate(obs, freq: str) -> dict[str, float]:
    """Year-on-year % change of a level series with monthly, quarterly or annual periods."""
    if freq not in ("M", "Q", "A"):
        raise ValueError(f"the real op takes M, Q or A inputs, not {freq}")
    d = dict(obs)
    out = {}
    for p, v in obs:
        b = d.get(str(int(p[:4]) - 1) + p[4:])
        if b:
            out[p] = 100 * (v / b - 1)
    return out


def _to(freq_in: str, freq_out: str, rates: dict[str, float]) -> dict[str, float]:
    """Re-key an input's periods to the result's frequency."""
    if freq_in == freq_out:
        return rates
    if freq_in == "M" and freq_out == "Q":
        ends = {"03": "Q1", "06": "Q2", "09": "Q3", "12": "Q4"}
        return {f"{p[:4]}-{ends[p[5:7]]}": v for p, v in rates.items() if p[5:7] in ends}
    raise ValueError(f"the real op cannot read a {freq_in} input as {freq_out}")


def _real(series, spec) -> list[tuple[str, float]]:
    kinds = spec.get("kinds")
    if not kinds or len(kinds) != 2 or any(k not in ("level", "rate") for k in kinds):
        raise ValueError(f"{series.id}: the real op needs kinds = [\"level\"|\"rate\", \"level\"|\"rate\"]")
    means = spec.get("mean", [1, 1])
    if len(means) != 2 or any(not isinstance(n, int) or n < 1 for n in means):
        raise ValueError(f"{series.id}: mean needs two positive whole numbers, one per input")
    gs = []
    for sid, kind, n in zip(spec["of"], kinds, means):
        doc = _doc(sid)
        freq = doc["meta"]["freq"]
        obs = [(p, float(v)) for p, v in doc["values"]["PT"]]
        rates = _year_rate(obs, freq) if kind == "level" else dict(obs)
        if n > 1:
            rates = {p: v / n for p, v in _rolling(sorted(rates.items()), n, freq)}
        gs.append(_to(freq, series.freq, rates))
    a, b = gs
    return [(p, 100 * ((1 + a[p] / 100) / (1 + b[p] / 100) - 1)) for p in sorted(a) if p in b]


def _consecutive(a: str, b: str, freq: str) -> bool:
    return periods.next_end(a, freq) == periods.end(b, freq)


def _rolling(obs, n: int, freq: str):
    out = []
    for i in range(n - 1, len(obs)):
        win = obs[i - n + 1 : i + 1]
        if all(_consecutive(win[j][0], win[j + 1][0], freq) for j in range(n - 1)):
            out.append((obs[i][0], sum(v for _, v in win)))
    return out


def fetch(series, geos):
    if geos:
        raise ValueError(f"{series.id}: derived series have no comparators")
    spec = series.fetch
    op = spec["op"]
    if op not in OPS:
        raise ValueError(f"{series.id}: unknown op {op!r}; expected one of {OPS}")
    f = series.freq
    if op == "real":
        out = _real(series, spec)
        for p, _ in out:
            periods.check(p, f)
        return {"PT": sorted((p, round(v, 10)) for p, v in out)}
    xs = [_read(s) for s in spec["of"]]
    if op == "scale":
        out = [(p, spec["k"] * v) for p, v in xs[0]]
    elif op == "ytd":
        if f != "M":
            raise ValueError(f"{series.id}: the ytd op adds up months; set freq = 'M'")
        out, total, prev = [], 0.0, None
        for p, v in xs[0]:
            if p[5:7] == "01":
                total = 0.0
            elif prev is None:
                continue  # the input starts after January: its first year is incomplete
            elif not _consecutive(prev, p, "M"):
                raise ValueError(f"{series.id}: {spec['of'][0]} jumps from {prev} to {p} inside a year")
            total += v
            out.append((p, total))
            prev = p
    elif op == "pct_change":
        out = [(p, 100 * (v / a - 1)) for (q, a), (p, v) in zip(xs[0], xs[0][1:])
               if a and _consecutive(q, p, f)]
    elif op == "ytd12":
        if f != "M":
            raise ValueError(f"{series.id}: the ytd12 op reads monthly totals; set freq = 'M'")
        d = dict(xs[0])
        out = []
        for p, v in xs[0]:
            last = str(int(p[:4]) - 1)
            dec, same = d.get(f"{last}-12"), d.get(f"{last}-{p[5:7]}")
            if dec is not None and same is not None:
                out.append((p, v + dec - same))
    elif op == "rolling_sum":
        out = _rolling(xs[0], spec["n"], f)
    elif op in ("sub", "ratio"):
        b = dict(xs[1])
        out = [(p, (v - b[p]) if op == "sub" else 100 * v / b[p]) for p, v in xs[0] if p in b and (op == "sub" or b[p])]
    else:  # rolling_ratio
        num = dict(_rolling(xs[0], spec["n"], f))
        den = dict(_rolling(xs[1], spec["n"], f))
        out = [(p, 100 * num[p] / den[p]) for p in sorted(num) if p in den and den[p]]
    for p, _ in out:
        periods.check(p, f)
    # Round away binary noise (0.4500000000000002) so files and diffs stay clean.
    return {"PT": sorted((p, round(v, 10)) for p, v in out)}
