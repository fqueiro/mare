"""One module per data source, found by name: fetch = { source = "<module>", ... }.

Each module defines

    NAME                      the source as the page credits it, e.g. "INE"
    page(spec) -> str         a URL where a reader can see the series at its source
    fetch(series, geos) -> {geo: [(period, value), ...]}

with periods in the canonical form of `mare.periods`, sorted, Portugal under "PT".
A module whose credit depends on the spec (a reference file names its source)
also defines credit(spec) -> str, which the page shows instead of NAME.
`geos` lists the comparator countries when the series has `compare = true`, else
it is empty. A source that cannot deliver what the spec asks for raises.

A new source is a new module here; nothing else needs registering. The module
`derived` computes series from others already fetched and runs after them.
"""

import importlib
from pathlib import Path
from types import ModuleType

# The first period fetched; charts start here or at the series' own start.
START = "2000-01-01"

# The data folder of the current run, set by mare.fetch. A source that publishes
# one file per day may read its previous series/<id>.json here and fetch only
# the days after it, returning the old and new observations together.
DATA: Path | None = None


def module(name: str) -> ModuleType:
    if not name.isidentifier():
        raise ValueError(f"bad source name {name!r}")
    try:
        return importlib.import_module(f"{__name__}.{name}")
    except ModuleNotFoundError as e:
        if e.name == f"{__name__}.{name}":
            raise ValueError(f"no source module mare/sources/{name}.py") from e
        raise
