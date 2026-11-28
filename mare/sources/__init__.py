"""One module per data source. Each exposes

    fetch(series, geos) -> {geo: [(period, value), ...]}

with periods in the canonical form of `mare.periods`, sorted, Portugal under "PT".
`geos` lists the comparator countries when the series has `compare = true`, else
it is empty. A source that cannot deliver what the spec asks for raises.
"""

# The first period fetched; charts start here or at the series' own start.
# Defined before the imports below, which read it.
START = "2000-01-01"

from . import bpstat, eurostat, ine  # noqa: E402

SOURCES = {"ine": ine.fetch, "bpstat": bpstat.fetch, "eurostat": eurostat.fetch}

PAGES = {
    "ine": lambda f: f"https://www.ine.pt/xurl/indx/{f['code']}",
    "bpstat": lambda f: f"https://bpstat.bportugal.pt/serie/{f['series']}",
    "eurostat": lambda f: f"https://ec.europa.eu/eurostat/databrowser/view/{f['dataset']}/default/table",
}
NAMES = {"ine": "INE", "bpstat": "Banco de Portugal", "eurostat": "Eurostat"}
