"""Country codes. The site and tracking.toml use Eurostat's (Greece is EL); other
sources use ISO 3166 codes, which these maps translate."""

EU27 = ("AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "EL", "ES", "FI", "FR", "HR", "HU", "IE", "IT", "LT",
        "LU", "LV", "MT", "NL", "PL", "PT", "RO", "SE", "SI", "SK")

# The euro area's members since Bulgaria joined on 1 January 2026: Eurostat's EA21.
EA21 = ("AT", "BE", "BG", "CY", "DE", "EE", "EL", "ES", "FI", "FR", "HR", "IE", "IT", "LT", "LU", "LV", "MT", "NL",
        "PT", "SI", "SK")

# ISO alpha-2 codes that differ from Eurostat's.
_ISO2 = {"GR": "EL", "GB": "UK"}
_ISO3 = {
    "AUT": "AT", "BEL": "BE", "BGR": "BG", "CYP": "CY", "CZE": "CZ", "DEU": "DE", "DNK": "DK", "EST": "EE",
    "GRC": "EL", "ESP": "ES", "FIN": "FI", "FRA": "FR", "HRV": "HR", "HUN": "HU", "IRL": "IE", "ITA": "IT",
    "LTU": "LT", "LUX": "LU", "LVA": "LV", "MLT": "MT", "NLD": "NL", "POL": "PL", "PRT": "PT", "ROU": "RO",
    "SWE": "SE", "SVN": "SI", "SVK": "SK", "GBR": "UK", "NOR": "NO", "CHE": "CH", "ISL": "IS",
}


def from_iso2(code: str) -> str:
    return _ISO2.get(code, code)


def from_iso3(code: str) -> str | None:
    """Eurostat's code for an ISO alpha-3 code, or None for a country the map does not hold."""
    return _ISO3.get(code)
