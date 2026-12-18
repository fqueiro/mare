"""Resolve free-text GitHub profile locations to countries, for mare/sources/githubstars.py.

The resolver of explore/innovation/github_superstars/resolve_location.py, as its independent
check left it on 17 December 2026 (that folder's README, "Verification", lists the rules it
fixed and the errors that remain). Only the form differs: its error is a ValueError, and two
lines are written for the repository's linter; every location string of that crawl resolves
as it did there, given the same GeoNames and Innovation Graph files. Placements
depend on the GeoNames files and on the Innovation Graph accounts it reads, which the source
keeps fixed in its cache.

Resolver(geonames_dir, ig_developers_csv).resolve(text) -> dict with
  status:   placed | blank | nonplace | region | multiple | ambiguous | unresolved
  country:  ISO 3166-1 alpha-2 code, with Eurostat's EL for Greece and UK for the United Kingdom (placed only)
  evidence: the phrases matched and how they were read

Method:
1. Empty -> blank. Flag emoji are explicit country evidence.
2. The text is cut into segments at commas, slashes, bars, semicolons, brackets, arrows, line breaks
   and " - ", " & ", " and ", " or ". Each segment is lower-cased, stripped of accents, and matched
   greedily, longest phrase first, against one dictionary holding every reading of a phrase:
   country names (GeoNames English names plus hand-written native names and aliases), regions
   ("Europe"), non-places ("Remote", "Earth"), first-level divisions (GeoNames admin1: states,
   provinces, regions; names shared by three or more countries dropped, except US states and
   Canadian provinces), and towns of 15,000 people or more (GeoNames cities15000: main name, ASCII
   name, and alternate names of four characters or more). A segment that is just two capital letters
   ("CA", "PT", "DE", "BC") is read as a US state or Canadian province code and as an ISO country code;
   "UK", which is neither an ISO code nor a state's or province's, is read as the country's name.
   Text in Chinese, Japanese or Korean script is matched by greedy substring lookup.
3. A phrase that is only part of its segment is read as a town only if the town has at least
   100,000 people and the phrase is not a common English word ("Reading", "Mobile"), and as a
   division only if it is not such a word ("Southern") and its country has at least 1,000,000
   people (Guernsey's parishes "Forest" and "Castel" are not read inside "New Forest" or
   "Castel San Giorgio").
4. US states and Canadian provinces take precedence over towns of the same name elsewhere
   ("Florida", "Ontario").
5. Combination. A country name, alias or flag is explicit; two explicit countries -> multiple
   (except Hong Kong or Macau named with China, read as Hong Kong or Macau).
   Divisions and codes are constraints. A town's candidates are filtered to those consistent with
   every constraint and the explicit country, then attributed by dominance: the country whose
   largest town of that name has at least DOMINANCE times the expected GitHub users (population x
   the country's Innovation Graph accounts per person) of the largest one elsewhere; towns whose
   main name is the phrase come before towns that only list it as an alternate name. If no
   candidate survives the filter and the filter came from a two-letter code, the code is ignored
   ("Porto Alegre/RS" is Rio Grande do Sul, not Serbia). If still no
   candidate survives, the phrase is looked up among towns of 1,000 people or more
   (GeoNames cities1000) consistent with the constraints ("Stanford, CA"); a segment that matched
   nothing gets the same lookup when there is a constraint or explicit country. A town that
   resolves elsewhere than the explicit country makes the location multiple if it has at least
   CONFLICT_MIN_POP people and fills its segment ("Lisbon, Portugal & Berlin"); a town or division
   read inside a longer phrase does not ("Sophia Antipolis, France", "South Tyrol, Italy").
   With no town and no explicit country, the constraints' countries are
   intersected; a tie between a division in one country and towns in others goes to the division.
"""

import re
import unicodedata
from collections import defaultdict
from pathlib import Path

DOMINANCE = 3.0
PARTIAL_CITY_MIN_POP = 100_000
CONFLICT_MIN_POP = 100_000
PARTIAL_DIV_MIN_COUNTRY_POP = 1_000_000  # parishes of Guernsey ("Forest", "Castel") are not read inside longer phrases
ALT_MIN_LEN = 4
MAX_WORDS = 6

TO_EUROSTAT = {"GR": "EL", "GB": "UK"}
CA_PROVINCES = {"AB": "01", "BC": "02", "MB": "03", "NB": "04", "NL": "05", "NS": "07", "ON": "08", "PE": "09",
                "QC": "10", "SK": "11", "YT": "12", "NT": "13", "NU": "14"}

# Native names, short forms and aliases (normalised the same way as the input before use).
COUNTRY_ALIASES = {
    "US": ["usa", "united states of america", "united states", "us of a", "estados unidos", "etats unis",
           "vereinigte staaten", "stati uniti", "bay area", "sf bay area", "silicon valley", "sf",
           "nyc", "new york city", "socal", "norcal", "pacific northwest", "pnw", "new england", "sfo",
           "美国", "美國", "アメリカ", "미국"],
    "GB": ["uk", "united kingdom", "england", "scotland", "wales", "northern ireland", "great britain", "britain",
           "reino unido", "royaume uni", "vereinigtes konigreich", "regno unito", "英国", "イギリス", "영국"],
    "DE": ["deutschland", "germany", "allemagne", "alemania", "germania", "niemcy", "德国", "德國", "ドイツ", "독일"],
    "ES": ["espana", "spain", "espanha", "espagne", "spanien", "catalonia", "catalunya", "西班牙", "スペイン"],
    "PT": ["portugal", "葡萄牙", "ポルトガル", "포르투갈"],
    "IT": ["italia", "italy", "italie", "italien", "意大利", "イタリア"],
    "FR": ["france", "frankreich", "francia", "法国", "法國", "フランス", "프랑스"],
    "NL": ["netherlands", "the netherlands", "nederland", "holland", "pays bas", "niederlande", "paises bajos",
           "荷兰", "オランダ"],
    "PL": ["polska", "poland", "pologne", "polen", "polonia", "波兰"],
    "CZ": ["czechia", "czech republic", "cesko", "ceska republika", "czech", "tschechien", "捷克"],
    "HU": ["magyarorszag", "hungary", "ungarn", "hongrie", "匈牙利"],
    "GR": ["greece", "hellas", "ellada", "ελλαδα", "ελλας", "griechenland", "grece", "grecia", "希腊"],
    "SE": ["sverige", "sweden", "schweden", "suede", "suecia", "瑞典"],
    "FI": ["suomi", "finland", "finnland", "finlande", "芬兰"],
    "DK": ["danmark", "denmark", "danemark", "dinamarca", "丹麦"],
    "EE": ["eesti", "estonia", "estland", "爱沙尼亚"],
    "LT": ["lietuva", "lithuania", "litauen", "lituanie", "立陶宛"],
    "RO": ["romania", "rumanien", "roumanie", "罗马尼亚"],
    "SI": ["slovenija", "slovenia", "slowenien", "slovenie", "斯洛文尼亚"],
    "SK": ["slovensko", "slovakia", "slovak republic", "slowakei", "slovaquie", "斯洛伐克"],
    "AT": ["osterreich", "austria", "autriche"],
    "CH": ["schweiz", "suisse", "svizzera", "switzerland", "瑞士"],
    "BE": ["belgie", "belgique", "belgium", "belgien"],
    "IE": ["eire", "ireland", "republic of ireland"],
    "HR": ["hrvatska", "croatia"],
    "BG": ["bulgaria", "българия"],
    "LV": ["latvija", "latvia"],
    "CY": ["cyprus", "κυπρος"],
    "LU": ["luxembourg", "luxemburg"],
    "MT": ["malta"],
    "NO": ["norge", "noreg", "norway"],
    "IS": ["iceland"],
    "RU": ["russia", "россия", "russian federation", "rossiya", "俄罗斯"],
    "UA": ["ukraine", "украина", "україна", "ukraina"],
    "BY": ["belarus", "беларусь"],
    "TR": ["turkiye", "turkey"],
    "CN": ["china", "prc", "people s republic of china", "mainland china", "中国", "中國", "中华人民共和国", "中國大陸",
           "中国大陆", "zhongguo", "cn", "guang zhou",
           # provinces and municipalities in Chinese script (GeoNames admin1 names are in Latin script only)
           "北京", "上海", "天津", "重庆", "广东", "浙江", "江苏", "四川", "湖北", "湖南", "福建", "山东", "河南", "河北",
           "陕西", "云南", "贵州", "安徽", "江西", "辽宁", "吉林", "黑龙江", "广西", "山西", "内蒙古", "新疆", "西藏", "甘肃",
           "宁夏", "青海", "海南"],
    "TW": ["taiwan", "台湾", "臺灣", "台灣", "republic of china taiwan"],
    "HK": ["hong kong", "hongkong", "香港", "hong kong sar"],
    "MO": ["macau", "macao", "澳门", "澳門"],
    "JP": ["japan", "日本", "nippon", "nihon"],
    "KR": ["south korea", "korea", "republic of korea", "한국", "대한민국", "韩国", "韓国"],
    "KP": ["north korea"],
    "VN": ["viet nam", "vietnam"],
    "BR": ["brasil", "brazil", "巴西"],
    "MX": ["mexico"],
    "IN": ["india", "bharat", "印度"],
    "AE": ["uae", "united arab emirates"],
    "IL": ["israel", "ישראל"],
    "IR": ["iran", "ایران"],
    "CA": ["canada", "加拿大"],
    "AU": ["australia", "澳大利亚", "澳洲"],
    "NZ": ["new zealand", "aotearoa"],
    "SG": ["singapore", "新加坡"],
    "ID": ["indonesia"],
    "PH": ["philippines"],
    "TH": ["thailand", "ประเทศไทย"],
    "MY": ["malaysia"],
    "AR": ["argentina"],
    "CL": ["chile"],
    "CO": ["colombia"],
    "ZA": ["south africa"],
    "EG": ["egypt"],
    "NG": ["nigeria"],
    "PK": ["pakistan"],
    "BD": ["bangladesh"],
    "CI": ["cote d ivoire", "ivory coast"],
}

# Country names that are also major first-level divisions elsewhere: read as a constraint, not as explicit.
AMBIG_COUNTRY = {"georgia"}

REGIONS = ["europe", "eu", "european union", "eurozone", "asia", "africa", "america", "americas", "latin america",
           "south america", "north america", "central america", "middle east", "scandinavia", "nordics", "nordic",
           "balkans", "baltics", "southeast asia", "south east asia", "east asia", "oceania", "emea", "apac", "latam",
           "western europe", "eastern europe", "central europe", "southern europe", "northern europe", "iberia",
           "iberian peninsula", "benelux", "dach", "the world", "europa", "asia pacific"]

NONPLACES = ["remote", "earth", "planet earth", "the earth", "world", "worldwide", "world wide", "global", "globe",
             "internet", "the internet", "online", "everywhere", "anywhere", "nowhere", "somewhere", "localhost",
             "127 0 0 1", "0 0 0 0", "home", "cloud", "the cloud", "cyberspace", "web", "the web", "github",
             "universe", "the universe", "milky way", "solar system", "mars", "moon", "the moon", "space",
             "metaverse", "decentralized", "decentralised", "distributed", "open source", "opensource",
             "fully remote", "remote first", "here", "unknown", "n a", "none", "null", "undefined", "nil",
             "terra", "planet", "the planet", "mother earth", "worldwide remote", "remote worldwide", "global remote",
             "remote global", "on the internet", "the matrix", "matrix", "everywhere remote", "location",
             "your heart", "dev null", "127001", "地球", "全球", "互联网", "火星", "nomad", "digital nomad", "virtual",
             "the internets", "the future", "multiverse", "the multiverse"]

# Common English words that are also names of towns or divisions: never read as such when only part of a segment.
STOPWORDS = set("""
mobile reading bath split nice male hope normal independence orange sale union liberty victoria home open source
data cloud world city port bay area valley north south east west central new san santa saint st university college
school office street road building based living working remote near around from in the and of at on for with
everywhere love made code dev tech labs lab team inc ltd llc gmbh company corp group global international digital
software studio systems solutions network online web app apps media games earth space time life sun moon star sky
sea ocean river lake mountain island islands beach garden park village town county state province district region
capital center centre middle upper lower grand great little big old young royal golden silver green red blue black
white house land institute research foundation mission florence aurora eden jackson lincoln marion madison franklin
hamilton clinton warren troy salem chester lima ur ore paradise unity concord harmony northern southern eastern
western northeast northwest southeast southwest upstate downtown greater metro coast coastal commonwealth man more
""".split())  # noqa: SIM905 -- the word list reads better as text

CJK_RE = re.compile(r"[぀-ヿ㐀-鿿豈-﫿가-힯]")  # kana, CJK ideographs, hangul
SEP_RE = re.compile(r"[,;/|\\·•\n\r\t()\[\]{}<>:!?↔⇄⇆⇌]+|\s[-–—&+~]+\s|\s(?:and|or|und|et|y|e)\s|→|->|=>|\s@\s")
FLAG_RE = re.compile(r"[\U0001F1E6-\U0001F1FF]{2}")
SUBFLAG_RE = re.compile("\U0001F3F4([\U000E0061-\U000E007A]+)\U000E007F")


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if unicodedata.category(c) != "Mn")


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()
    s = strip_accents(s)
    s = re.sub(r"[\W_]+", " ", s)
    return " ".join(s.split())


class Resolver:
    def __init__(self, geodir: Path, developers_csv: Path, dev_period: tuple[int, int] = (2026, 2)):
        geodir = Path(geodir)
        self.phr: dict[str, list[tuple]] = defaultdict(list)
        self.cjk: dict[str, list[tuple]] = defaultdict(list)
        self.small: dict[str, list[tuple]] = defaultdict(list)
        self.iso2 = set()
        self.us_states = {}
        cpop = {}
        for line in (geodir / "countryInfo.txt").read_text(encoding="utf-8").splitlines():
            if line.startswith("#") or not line.strip():
                continue
            f = line.split("\t")
            iso, name = f[0], f[4]
            self.iso2.add(iso)
            cpop[iso] = int(f[7] or 0)
            self._add(norm(name), ("country", iso))
        self.cpop = cpop
        # GitHub accounts per person (Innovation Graph accounts / GeoNames country population), the weight that
        # breaks ties between towns of the same name in different countries. Economies below GitHub's
        # publication threshold get the smallest published ratio.
        dens = {}
        for line in Path(developers_csv).read_text(encoding="utf-8").splitlines()[1:]:
            n, cc, y, q = line.split(",")
            if (int(y), int(q)) == dev_period and cc in cpop and cpop[cc] > 0:
                dens[cc] = int(n) / cpop[cc]
        if len(dens) < 100:
            raise ValueError(f"only {len(dens)} economies with developer counts for {dev_period}")
        floor = min(dens.values())
        self.density = {cc: dens.get(cc, floor) for cc in cpop}
        for iso, names in COUNTRY_ALIASES.items():
            for n in names:
                if CJK_RE.search(n):
                    self._add_cjk(unicodedata.normalize("NFKC", n), ("country", iso))
                else:
                    self._add(norm(n), ("country", iso))
        for n in REGIONS:
            self._add(norm(n), ("region", n))
        for n in NONPLACES:
            if CJK_RE.search(n):
                self._add_cjk(n, ("nonplace", n))
            else:
                self._add(norm(n), ("nonplace", n))
        # admin1; names shared by three or more countries dropped, except US states and Canadian provinces
        a1 = defaultdict(set)
        for line in (geodir / "admin1CodesASCII.txt").read_text(encoding="utf-8").splitlines():
            code, name, ascii_name, _ = line.split("\t")
            cc, a = code.split(".", 1)
            for n in {norm(name), norm(ascii_name)}:
                if len(n) >= 3:
                    a1[n].add((cc, a))
            if cc == "US" and len(a) == 2 and a.isalpha():
                self.us_states[a] = ascii_name
        for n, s in a1.items():
            strong = {(cc, a) for cc, a in s if cc in ("US", "CA")}
            if len({cc for cc, _ in s}) >= 3 and not strong:
                continue
            for cc, a in s:
                self._add(n, ("admin1", cc, a, cc in ("US", "CA")))
        # towns of 15,000 or more
        with open(geodir / "cities15000.txt", encoding="utf-8") as fh:
            for line in fh:
                f = line.rstrip("\n").split("\t")
                gid, name, ascii_name, alts, cc, a1c, pop = f[0], f[1], f[2], f[3], f[8], f[10], int(f[14] or 0)
                rec_main = ("city", cc, a1c, pop, gid, name, True)
                rec_alt = ("city", cc, a1c, pop, gid, name, False)
                main_keys = {norm(name), norm(ascii_name)}
                for k in main_keys:
                    if k and len(k) >= 3:
                        self._add(k, rec_main)
                for alt in alts.split(","):
                    alt = alt.strip()
                    if not alt:
                        continue
                    if CJK_RE.search(alt):
                        if len(alt) >= 2:
                            self._add_cjk(unicodedata.normalize("NFKC", alt), rec_alt)
                        continue
                    k = norm(alt)
                    if len(k) >= ALT_MIN_LEN and k not in main_keys:
                        self._add(k, rec_alt)
        # towns of 1,000 or more, main and ASCII names only: used only when a constraint confirms them
        with open(geodir / "cities1000.txt", encoding="utf-8") as fh:
            for line in fh:
                f = line.rstrip("\n").split("\t")
                for k in {norm(f[1]), norm(f[2])}:
                    if len(k) >= 3:
                        self.small[k].append((f[8], f[10], int(f[14] or 0)))

    def _add(self, k: str, rec: tuple):
        if k and rec not in self.phr[k]:
            self.phr[k].append(rec)

    def _add_cjk(self, k: str, rec: tuple):
        if rec not in self.cjk[k]:
            self.cjk[k].append(rec)

    # ---- matching -------------------------------------------------------------------------
    def _match_segment(self, seg_raw: str) -> list[dict]:
        s = seg_raw.strip()
        if not s:
            return []
        if re.fullmatch(r"[A-Z]{2}", s):
            c = self._code(s)
            if c["recs"]:
                return [c]
        toks = s.split()
        if len(toks) >= 2 and re.fullmatch(r"[A-Z]{2}", toks[-1]):  # "Seattle WA", "Lisbon PT"
            rest = self._match_segment(" ".join(toks[:-1]))
            c = self._code(toks[-1])
            if c["recs"] and any(m.get("unmatched") or any(r[0] in ("city", "admin1") for r in m["recs"]) for m in rest):
                return rest + [c]
        words = norm(s).split()
        out, i = [], 0
        while i < len(words):
            hit = None
            for L in range(min(MAX_WORDS, len(words) - i), 0, -1):
                ph = " ".join(words[i:i + L])
                recs = self.phr.get(ph)
                if not recs:
                    continue
                whole = L == len(words)
                keep = []
                for r in recs:
                    if r[0] == "city" and not whole and (ph in STOPWORDS or len(ph) < 4 or r[3] < PARTIAL_CITY_MIN_POP):
                        continue
                    if r[0] == "admin1" and not whole and (ph in STOPWORDS or len(ph) < 4
                                                           or self.cpop.get(r[1], 0) < PARTIAL_DIV_MIN_COUNTRY_POP):
                        continue
                    keep.append(r)
                if keep:
                    hit = {"phrase": ph, "recs": keep, "whole": whole}
                    i += L
                    break
            if hit:
                out.append(hit)
            else:
                i += 1
        if not out and words:
            out.append({"phrase": " ".join(words), "recs": [], "unmatched": True})
        return out

    def _code(self, c: str) -> dict:
        recs = []
        if c in self.us_states:
            recs.append(("admin1", "US", c, True))
        if c in CA_PROVINCES:
            recs.append(("admin1", "CA", CA_PROVINCES[c], True))
        if c == "UK":  # not an ISO code and no state's or province's code: read as the country's name ("Italy / UK")
            return {"phrase": c, "recs": [("country", "GB")], "whole": True}
        if c in self.iso2:
            recs.append(("country", c))
        return {"phrase": c, "recs": recs, "whole": True, "code": True}

    def _match_cjk(self, text: str) -> list[dict]:
        t = unicodedata.normalize("NFKC", text)
        out, i = [], 0
        while i < len(t):
            for L in range(min(12, len(t) - i), 1, -1):  # greedy, longest key first
                k = t[i:i + L]
                if k in self.cjk:
                    out.append({"phrase": k, "recs": self.cjk[k], "whole": False, "cjk": True})
                    i += L
                    break
            else:
                i += 1
        return out

    # ---- resolution -----------------------------------------------------------------------
    def resolve(self, text) -> dict:
        if text is None or not str(text).strip():
            return {"status": "blank", "country": None, "evidence": ""}
        text = re.sub(r"(?<=\b[A-Z])\.", "", str(text))  # "U.S.A." -> "USA", "D.C." -> "DC"
        explicit, evidence = set(), []
        for fl in FLAG_RE.findall(text):
            cc = "".join(chr(ord(ch) - 0x1F1E6 + 65) for ch in fl)
            if cc in self.iso2:
                explicit.add(cc)
                evidence.append(f"flag:{cc}")
        for tag in SUBFLAG_RE.findall(text):
            if "".join(chr(ord(ch) - 0xE0000) for ch in tag).startswith("gb"):
                explicit.add("GB")
                evidence.append("flag:GB")
        matches = []
        if CJK_RE.search(text):
            matches += self._match_cjk(text)
            text = CJK_RE.sub(" ", text)
        for seg in SEP_RE.split(text):
            if seg:
                matches += self._match_segment(seg)

        constraints, code_cons, cities, unmatched, regions, nonplaces = [], [], [], [], [], []
        for m in matches:
            if m.get("unmatched"):
                unmatched.append(m["phrase"])
                continue
            recs = m["recs"]
            kinds = {r[0] for r in recs}
            if kinds <= {"nonplace"}:
                nonplaces.append(m["phrase"])
                continue
            if kinds <= {"region"}:
                regions.append(m["phrase"])
                continue
            recs = [r for r in recs if r[0] not in ("nonplace", "region")]
            ctry = {r[1] for r in recs if r[0] == "country"}
            if m.get("code") and not ctry:  # a state or province code alone ("VT", "BC")
                group = {(r[1], r[2]) for r in recs}
                code_cons.append({"set": group, "div": set()})
                evidence.append(f"code:{m['phrase']}->{sorted(group)}")
                continue
            if ctry:
                if len(ctry) == 1 and m["phrase"] not in AMBIG_COUNTRY and not m.get("code"):
                    explicit |= ctry
                    evidence.append(f"country:{m['phrase']}->{next(iter(ctry))}")
                else:  # "georgia" (country GE or US state), a code like "CA" (Canada or California)
                    group = {(r[1], r[2] if r[0] == "admin1" else None) for r in recs if r[0] in ("country", "admin1")}
                    (code_cons if m.get("code") else constraints).append({"set": group, "div": set()})
                    evidence.append(f"constraint:{m['phrase']}->{sorted(group)}")
                continue
            adm = [r for r in recs if r[0] == "admin1"]
            cit = [r for r in recs if r[0] == "city"]
            strong = [r for r in adm if r[3]]
            if strong:  # a US state or Canadian province: drop other readings outside its country
                sc = {r[1] for r in strong}
                adm = strong
                cit = [r for r in cit if r[1] in sc]
            whole = m.get("whole", True)
            if adm and not cit:
                constraints.append({"set": {(r[1], r[2]) for r in adm}, "div": {r[1] for r in adm}, "whole": whole})
                evidence.append(f"admin1:{m['phrase']}->{sorted({r[1] for r in adm})}")
            elif cit and not adm:
                cities.append((m["phrase"], cit, whole))
            elif len({r[1] for r in adm}) == 1 and {r[1] for r in adm} <= {r[1] for r in cit}:
                cities.append((m["phrase"], cit, whole))  # "Madrid": division and town in the same country
            else:
                constraints.append({"set": {(r[1], r[2]) for r in adm} | {(r[1], r[2]) for r in cit},
                                    "div": {r[1] for r in adm}, "whole": whole})
                evidence.append(f"division_or_town:{m['phrase']}->{sorted({r[1] for r in adm + cit})}")

        for sar in ("HK", "MO"):  # "Hong Kong, China" is one place
            if explicit == {sar, "CN"}:
                explicit = {sar}
                evidence.append(f"{sar}_with_china->{sar}")
        if len(explicit) >= 2:
            return {"status": "multiple", "country": None, "evidence": "; ".join(evidence)}
        if explicit:  # a code that contradicts an explicit country is ignored ("Italy (VT)")
            code_cons = [g for g in code_cons if any(cc in explicit for cc, _ in g["set"])]
        cons = constraints + code_cons

        def compat(cc, a1, group):
            return any(cc == g[0] and (g[1] is None or g[1] == a1) for g in group["set"])

        def small_lookup(ph):
            if not (cons or explicit):
                return None
            c = {cc for cc, a1, _ in self.small.get(ph, []) if all(compat(cc, a1, g) for g in cons)
                 and (not explicit or cc in explicit)}
            return next(iter(c)) if len(c) == 1 else None

        resolved, ambiguous = set(), False
        for ph, cit, whole in cities:
            dd = {}
            for r in cit:  # one record per town, the main-name reading first
                if r[4] not in dd or r[6]:
                    dd[r[4]] = r
            dedup = list(dd.values())
            kept = self._main_first([r for r in dedup if all(compat(r[1], r[2], g) for g in cons)
                                     and (not explicit or r[1] in explicit)])
            win = self._dominant(kept)
            if not kept:  # a smaller town consistent with the constraints ("Stanford, CA")
                sm = small_lookup(ph)
                if sm:
                    resolved.add(sm)
                    evidence.append(f"small_town:{ph}->{sm}")
                    continue
            if not kept and code_cons:  # a two-letter code is weak: "Porto Alegre/RS" is not Serbia
                kept = self._main_first([r for r in dedup if all(compat(r[1], r[2], g) for g in constraints)
                                         and (not explicit or r[1] in explicit)])
                win = self._dominant(kept)
                if win:
                    evidence.append(f"code_ignored_for:{ph}")
            if win:
                resolved.add(win)
                tag = "" if self._dominant(kept, weighted=False) == win else "[weight decided]"
                evidence.append(f"city:{ph}->{win}{tag}")
                continue
            alone_recs = self._main_first(dedup)
            alone = self._dominant(alone_recs)
            if explicit and not kept and alone and alone not in explicit:
                if not whole:  # a town read inside a longer phrase ("Sophia Antipolis, France") is weak evidence
                    evidence.append(f"fragment_conflict_ignored:{ph}->{alone}")
                elif max(r[3] for r in alone_recs if r[1] == alone) >= CONFLICT_MIN_POP:
                    resolved.add(alone)
                    evidence.append(f"city_conflict:{ph}->{alone}")
                else:
                    evidence.append(f"small_conflict_ignored:{ph}->{alone}")
            elif not kept and (explicit or cons):
                evidence.append(f"city_inconsistent_ignored:{ph}")
            else:
                ambiguous = True
                evidence.append(f"city_ambiguous:{ph}->{sorted({r[1] for r in kept or dedup})}")
        for ph in unmatched:
            sm = small_lookup(ph)
            if sm:
                resolved.add(sm)
                evidence.append(f"small_town:{ph}->{sm}")
        for g in constraints:
            if explicit and not any(cc in explicit for cc, _ in g["set"]):
                cs = {cc for cc, _ in g["set"]}
                if len(cs) == 1 and not g.get("whole", True):  # "South Tyrol, Italy": Tyrol read inside a phrase
                    evidence.append(f"fragment_conflict_ignored->{sorted(cs)}")
                elif len(cs) == 1:
                    resolved |= cs
                    evidence.append(f"constraint_conflict->{sorted(cs)}")
        final = set(explicit) | resolved
        if not final and cons:
            inter = set.intersection(*[{cc for cc, _ in g["set"]} for g in cons])
            if len(inter) > 1:  # a division in one country beats towns of the same name in others
                div = inter & set().union(*[g["div"] for g in cons])
                if len(div) == 1:
                    inter = div
                    evidence.append("division_preferred")
            if len(inter) == 1:
                final = inter
            else:
                ambiguous = True
        ev = "; ".join(evidence + [f"region:{r}" for r in regions] + [f"nonplace:{n}" for n in nonplaces])
        if len(final) == 1:
            cc = next(iter(final))
            return {"status": "placed", "country": TO_EUROSTAT.get(cc, cc), "evidence": ev}
        if len(final) >= 2:
            return {"status": "multiple", "country": None, "evidence": ev}
        if ambiguous:
            return {"status": "ambiguous", "country": None, "evidence": ev}
        if regions:
            return {"status": "region", "country": None, "evidence": ev}
        if nonplaces:
            return {"status": "nonplace", "country": None, "evidence": ev}
        return {"status": "unresolved", "country": None, "evidence": ev}

    def _main_first(self, recs: list[tuple]) -> list[tuple]:
        """Towns whose main GeoNames name is the phrase take priority over towns that only list it among
        their alternate names (which include historical and erroneous names), unless an alternate-name
        town is DOMINANCE times more likely by the weight below."""
        main = [r for r in recs if r[6]]
        alt = [r for r in recs if not r[6]]
        if not main or not alt:
            return recs
        def score(r):
            return r[3] * self.density.get(r[1], 0.0)
        return main if max(map(score, alt)) < DOMINANCE * max(map(score, main)) else recs

    def _dominant(self, recs: list[tuple], weighted: bool = True):
        """Country whose largest town of this name has at least DOMINANCE times the expected GitHub users
        (population x the country's accounts per person) of the largest one in any other country.
        weighted=False uses population alone (kept to count the decisions the weight changes)."""
        if not recs:
            return None
        best = defaultdict(float)
        for r in recs:
            best[r[1]] = max(best[r[1]], r[3] * (self.density.get(r[1], 0.0) if weighted else 1.0))
        ranked = sorted(best.items(), key=lambda kv: kv[1], reverse=True)
        if len(ranked) == 1:
            return ranked[0][0]
        if ranked[0][1] >= DOMINANCE * max(ranked[1][1], 1e-9):
            return ranked[0][0]
        return None
