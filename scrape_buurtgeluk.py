#!/usr/bin/env python3
"""Leest de activiteiten van huizen.buurtgeluk.nl en schrijft buurtgeluk_activiteiten.json.
Gebruik: python3 scrape_buurtgeluk.py"""
import json, re, sys, time, html, datetime as dt, urllib.request
from html.parser import HTMLParser

BASE = "https://huizen.buurtgeluk.nl"
UA = "BuurtzoekerDemo/0.1 (Buurten met Buren Huizen; contact: huizen@buurtenmetburen.nl)"
DAGEN_VOORUIT = 60
WD = {"maandag": 0, "dinsdag": 1, "woensdag": 2, "donderdag": 3, "vrijdag": 4, "zaterdag": 5, "zondag": 6}
MND = {m: i + 1 for i, m in enumerate("januari februari maart april mei juni juli augustus september oktober november december".split())}
MND.update({"jan": 1, "feb": 2, "mrt": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "sept": 9, "okt": 10, "nov": 11, "dec": 12})
LABELS = ["Locatie", "Datum", "Tijd", "Kosten", "Categorie", "Doelgroep", "Wijk"]
NTH = {"1e": 1, "eerste": 1, "2e": 2, "tweede": 2, "3e": 3, "derde": 3, "4e": 4, "vierde": 4, "laatste": -1}


def get(url, pogingen=3):
    for p in range(pogingen):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60) as r:
                return r.read().decode("utf-8", "replace")
        except Exception:
            if p == pogingen - 1: raise
            time.sleep(3 * (p + 1))


class Tekst(HTMLParser):
    BLOK = {"li", "p", "div", "br", "h1", "h2", "h3", "h4", "tr", "section", "span", "dt", "dd", "a"}
    def __init__(self):
        super().__init__(); self.d = []; self.skip = 0
    def handle_starttag(self, t, a):
        if t in ("script", "style"): self.skip += 1
        if t in self.BLOK: self.d.append("\n")
    def handle_endtag(self, t):
        if t in ("script", "style"): self.skip -= 1
        if t in self.BLOK: self.d.append("\n")
    def handle_data(self, s):
        if not self.skip: self.d.append(s)


def regels(htmltekst):
    p = Tekst(); p.feed(htmltekst)
    return [r.strip() for r in re.sub(r"[ \t\xa0]+", " ", html.unescape("".join(p.d))).splitlines() if r.strip()]


def urls():
    u = set(re.findall(r"<loc>(" + re.escape(BASE) + r"/activiteit/[^<]+)</loc>", get(BASE + "/sitemap.xml")))
    if not u:
        u = set(re.findall(r'href="(' + re.escape(BASE) + r'/activiteit/[^"/?#]+)"', get(BASE + "/wat-is-er-te-doen")))
    return sorted(u)


def velden(rgl):
    """Zoekt na de kop 'Overzicht' de labels en pakt de regels die erop volgen."""
    start = next((i for i, r in enumerate(rgl) if r == "Overzicht"), 0)
    uit, label = {}, None
    for r in rgl[start + 1:]:
        if r in LABELS: label = r; uit[label] = []
        elif label:
            if r.startswith(("Open in", "Deel ", "Aanmelden")): label = None
            else: uit[label].append(r)
    return uit


def datums(tekst, vandaag, dagen=DAGEN_VOORUIT):
    """-> (lijst ISO-datums, soort). Onbekende notaties geven ([], 'onbekend')."""
    t = tekst.lower()
    tot = vandaag + dt.timedelta(days=dagen)
    gevonden = [dt.date(int(j), MND[m], int(d)) for d, m, j in re.findall(r"(\d{1,2})\s+([a-z]+)\.?\s+(\d{4})", t) if m in MND]
    if not gevonden:  # datum zonder jaar, bijvoorbeeld '28 jan': het eerstvolgende jaar waarin die datum nog komt
        for d, m in re.findall(r"(\d{1,2})\s+([a-z]+)\b", t):
            if m in MND:
                for jaar in (vandaag.year, vandaag.year + 1):
                    try: x = dt.date(jaar, MND[m], int(d))
                    except ValueError: continue
                    if x >= vandaag: gevonden.append(x); break
    if gevonden and not re.search(r"elke|iedere|wekelijks|maandelijks", t):
        return [d.isoformat() for d in gevonden if d >= vandaag], "data"
    dag_namen = [WD[w] for w in re.findall(r"[a-z]+", t) if w in WD]
    if "elke dag" in t or "dagelijks" in t: dag_namen, soort = list(range(7)), "dagelijks"
    elif dag_namen and re.search(r"elke|iedere|wekelijks|maandelijks", t): soort = "wekelijks"
    else: return [], "onbekend"
    nth = next((NTH[w] for w in re.findall(r"[a-z0-9]+", t) if w in NTH), None)
    uit, d = [], vandaag
    while d <= tot:
        if d.weekday() in dag_namen:
            if nth is None or (nth > 0 and (d.day - 1) // 7 + 1 == nth) or (nth == -1 and (d + dt.timedelta(days=7)).month != d.month):
                uit.append(d.isoformat())
        d += dt.timedelta(days=1)
    return uit, ("maandelijks" if nth else soort)


def dag_maand(d, m, vandaag):
    """'19 dec' -> de datum in het jaar dat het dichtst bij vandaag ligt."""
    if m not in MND: return None
    kand = []
    for j in (vandaag.year - 1, vandaag.year, vandaag.year + 1):
        try: kand.append(dt.date(j, MND[m], int(d)))
        except ValueError: pass
    return min(kand, key=lambda x: abs((x - vandaag).days)) if kand else None


def titel_grenzen(titel, beschrijving, vandaag):
    """'vanaf 4 jan - Expositie' -> ('Expositie', 4 jan, None); 'tm 19 dec- Expositie' -> (.., None, 19 dec)."""
    van = tot = None
    m = re.match(r"^(vanaf|tm|t\.?m\.?)\s+(\d{1,2})\s+([a-z]+)\.?\s*-\s*", titel, re.I)
    if m:
        x = dag_maand(m.group(2), m.group(3).lower(), vandaag)
        if m.group(1).lower() == "vanaf": van = x
        else: tot = x
        titel = titel[m.end():]
    if tot is None:
        e = re.search(r"t/m\s+(\d{1,2})\s+([a-z]+)\s+(\d{4})", beschrijving.lower())
        if e and e.group(2) in MND: tot = dt.date(int(e.group(3)), MND[e.group(2)], int(e.group(1)))
    return titel.strip(), van, tot


def parse(htmltekst, url, vandaag):
    h1 = re.search(r"<h1[^>]*>(.*?)</h1>", htmltekst, re.S)
    titel = html.unescape(re.sub(r"<[^>]+>", "", h1.group(1))).strip() if h1 else ""
    titel = re.sub(r"^vanaf \d{1,2}-\d{1,2}\s*-\s*", "", titel)
    desc = re.search(r'<meta property="og:description" content="([^"]*)"', htmltekst)
    beschr = html.unescape(html.unescape(desc.group(1))) if desc else ""
    titel, van, tot = titel_grenzen(titel, beschr, vandaag)
    f = velden(regels(htmltekst))
    loc = f.get("Locatie", [])
    datum_tekst = " ".join(f.get("Datum", []))
    d, soort = datums(datum_tekst, vandaag)
    d = [x for x in d if (not van or x >= van.isoformat()) and (not tot or x <= tot.isoformat())]
    tijd = re.sub(r"\s*[–-]\s*", "-", " ".join(f.get("Tijd", [])))
    a, _, b = tijd.partition("-")
    if a and a == b: tijd = a
    return {"titel": titel, "locatie": ", ".join(loc), "locatie_naam": loc[0] if loc else "",
            "adres": ", ".join(loc[1:]), "dag": "", "tijd": tijd, "frequentie": soort, "datums": d,
            "datum_tekst": datum_tekst, "start": d[0] if d else "", "loopt_tot": d[-1] if d else "",
            "prijs": (f.get("Kosten") or [""])[0], "leeftijd": ", ".join(x for x in f.get("Doelgroep", []) if x.strip("—– ")),
            "categorie": " ".join(f.get("Categorie", [])), "wijk": (f.get("Wijk") or [""])[0][:60],
            "beschrijving": beschr, "bron": "Buurtgeluk", "bron_url": url,
            "laatst_gecontroleerd": vandaag.isoformat()}


def main():
    vandaag = dt.date.today()
    lijst = urls()
    print(f"{len(lijst)} activiteitpagina's gevonden")
    uit = []
    for u in lijst:
        try: uit.append(parse(get(u), u, vandaag))
        except Exception as e: print("overgeslagen:", u, e)
        time.sleep(1)
    json.dump(uit, open("buurtgeluk_activiteiten.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"{len(uit)} activiteiten opgeslagen in buurtgeluk_activiteiten.json")
    print(f"{sum(bool(r['datums']) for r in uit)} met concrete datums in de komende {DAGEN_VOORUIT} dagen")
    onb = sorted({r["datum_tekst"] for r in uit if r["frequentie"] == "onbekend"})
    if onb:
        print(f"{len(onb)} datumnotaties die ik nog niet begrijp:")
        for x in onb[:25]: print("  -", x)


if __name__ == "__main__":
    main()
