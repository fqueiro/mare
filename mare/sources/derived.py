"""Series computed from other tracked series, once those are fetched.

fetch = { source = "derived", op = "<op>", of = ["<id>", ...], n = <window>, k = <factor> }

    sub            of[0] - of[1], on the periods both have (a spread)
    ratio          100 * of[0] / of[1], on the periods both have
    rolling_sum    sum over the last n periods of of[0]
    rolling_ratio  100 * (sum of of[0]) / (sum of of[1]) over the last n periods
    scale          k * of[0]

Rolling windows use only runs of consecutive periods. Inputs are read from the
data folder's series/<id>.json, Portugal only; `mare.fetch` runs derived series
after all others.
"""

import json

from .. import periods, sources

NAME = "Maré"
OPS = ("sub", "ratio", "rolling_sum", "rolling_ratio", "scale")


def page(spec: dict) -> str:
    return "https://github.com/fqueiro/mare/blob/main/tracking.toml"


def inputs(spec: dict) -> list[str]:
    return list(spec["of"])


def _read(sid: str) -> list[tuple[str, float]]:
    if sources.DATA is None:
        raise RuntimeError("mare.sources.DATA is not set")
    path = sources.DATA / "series" / f"{sid}.json"
    if not path.exists():
        raise ValueError(f"input series {sid} has no data file")
    obs = json.loads(path.read_text(encoding="utf-8"))["values"]["PT"]
    return [(p, float(v)) for p, v in obs]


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
    xs = [_read(s) for s in spec["of"]]
    f = series.freq
    if op == "scale":
        out = [(p, spec["k"] * v) for p, v in xs[0]]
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
