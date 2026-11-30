"""The European Commission's tax statistics (DG TAXUD), served by the same
software as Eurostat's and in the same format (JSON-stat 2.0), so the Eurostat
source reads them; only the address and the upper-case dimension names differ.

fetch = { source = "taxud", dataset = "VAP_COMPL_GAP", filters = { UNIT = "MIO_EUR" },
          share = { dim = "INDIC_VAT_COMPL_GAP", num = { VAT_COMPL_GAP = 1 }, den = { VTTL = 1 } },
          ea = "members", since = "2019" }

Every option of mare/sources/eurostat.py applies. The VAT gap's table publishes
no euro-area figure (its EU aggregate leaves out Luxembourg, whose estimate the
Commission flags as unreliable), so the euro area is built from the members:
their gaps added up over their total VAT due, in millions of euros.
"""

from . import eurostat

URL = "https://webgate.ec.europa.eu/taxation_customs/redisstat/api/dissemination/statistics/1.0/data/"
NAME = "Comissão Europeia, DG TAXUD"
PAGE = "https://taxation-customs.ec.europa.eu/taxation/vat/fight-against-vat-fraud/vat-gap_en"


def page(spec: dict) -> str:
    return PAGE


def fetch(series, geos):
    return eurostat.fetch(series, geos, url=URL, time="TIME_PERIOD", country_dim="GEO")
