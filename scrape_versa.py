#!/usr/bin/env python3
"""
Leest de activiteiten van versawelzijn.nl en schrijft alleen die in Huizen naar activiteiten.json,
met concrete datums voor de komende 60 dagen.

Gebruik:   python3 scrape_versa.py            (schrijft activiteiten.json)
           python3 scrape_versa.py --geocode  (zoekt ook coordinaten op via PDOK)
Alleen standaardbibliotheek, geen installatie nodig. Draai het dagelijks (cron of GitHub Actions).

Let op: de selectors zijn gebaseerd op de structuur van een detailpagina
(Locatie / Adres / Type / Leeftijd / Dag / Frequentie / Tijd / Prijs / Datum).
Controleer bij de eerste run of het aantal gevonden Huizen-activiteiten klopt.
"""
import html as htmllib, json, re, sys, time, datetime as dt, urllib.request, urllib.parse
from html.parser import HTMLParser

BASE = "https://www.versawelzijn.nl"
UA = "BuurtzoekerDemo/0.1 (Buurten met Buren Huizen; contact: huizen@buurtenmetburen.nl)"
PLAATS = "huizen"
DAGEN_VOORUIT = 60
SITEMAPS = [BASE + "/wp-sitemap.xml", BASE + "/sitemap_index.xml", BASE + "/sitemap.xml"]

MAANDEN = {m: i + 1 for i, m in enumerate(
    "januari februari maart april mei juni juli augustus september oktober november december".split())}
WEEKDAG = {d: i for i, d in enumerate("maandag dinsdag woensdag donderdag vrijdag zaterdag zondag".split())}


def get(url, pogingen=3):
    """Haalt een pagina op en probeert het bij een time-out nog twee keer."""
    for poging in range(pogingen):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read().decode("utf-8", "replace")
        except Exception:
            if poging == pogingen - 1: raise
            time.sleep(3 * (poging + 1))


class Tekst(HTMLParser):
    BLOK = {"li", "p", "div", "br", "h1", "h2", "h3", "h4", "tr", "section"}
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


def naar_tekst(html):
    p = Tekst(); p.feed(html)
    return re.sub(r"[ \t\xa0]+", " ", "".join(p.d))


def _json(url):
    return json.loads(get(url))


def urls_via_rest():
    """WordPress REST API: geeft in een paar verzoeken de links van alle activiteiten."""
    bases = []
    try:
        for t in _json(BASE + "/wp-json/wp/v2/types").values():
            if "activ" in (t.get("slug", "") + t.get("rest_base", "")).lower():
                bases.append(t["rest_base"])
    except Exception as e:
        print("  REST types niet bereikbaar:", e)
    urls = set()
    for base in bases or ["activiteiten"]:
        pagina = 1
        while pagina < 100:
            try: items = _json(f"{BASE}/wp-json/wp/v2/{base}?per_page=100&page={pagina}&_fields=link")
            except Exception as e:
                if pagina == 1: print(f"  REST {base} mislukt:", e)
                break
            if not items: break
            urls.update(i["link"] for i in items if "link" in i)
            pagina += 1
    return urls


def urls_via_sitemap():
    urls, seen, todo = set(), set(), list(SITEMAPS)
    while todo:
        u = todo.pop()
        if u in seen: continue
        seen.add(u)
        try: x = get(u)
        except Exception as e:
            print("  sitemap mislukt:", u, e); continue
        for loc in re.findall(r"<loc>(.*?)</loc>", x):
            if loc.endswith(".xml"): todo.append(loc)
            elif re.match(re.escape(BASE) + r"/activiteiten/[^/]+/?$", loc): urls.add(loc)
    return urls


def urls_via_overzicht():
    """Bladert door het overzicht (FacetWP, 10 per pagina) via ?fwp_paged=N."""
    urls = set()
    for n in range(1, 80):
        try: html = get(f"{BASE}/activiteiten/?fwp_paged={n}")
        except Exception as e:
            print("  overzicht mislukt:", n, e); break
        nieuw = set(re.findall(r'href="(' + re.escape(BASE) + r'/activiteiten/[^"/?#]+/?)"', html)) - urls
        if not nieuw: break
        urls |= nieuw
    return urls


def activiteit_urls():
    for naam, fn in (("REST API", urls_via_rest), ("sitemap", urls_via_sitemap), ("overzichtspagina", urls_via_overzicht)):
        urls = {u for u in fn() if re.match(re.escape(BASE) + r"/activiteiten/[^/]+/?$", u)}
        print(f"{naam}: {len(urls)} activiteitpagina's")
        if len(urls) > 10: return sorted(urls)
    return sorted(urls)


def veld(tekst, label):
    m = re.search(rf"^\s*-?\s*{label}:\s*(.+?)\s*$", tekst, re.M | re.I)
    return m.group(1).strip() if m else ""


def parse_datums(s):
    d = []
    for dag, maand, jaar in re.findall(r"(\d{1,2})\s+([a-z]+)\s+(\d{4})", s.lower()):
        if maand in MAANDEN: d.append(dt.date(int(jaar), MAANDEN[maand], int(dag)))
    return (d[0], d[-1]) if d else (None, None)


def parse_pagina(html, url):
    tekst = naar_tekst(html)
    h1 = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S)
    titel = htmllib.unescape(re.sub(r"<[^>]+>", "", h1.group(1))).strip() if h1 else ""
    a = {k: veld(tekst, k) for k in ["Locatie", "Adres", "Type", "Leeftijd", "Dag", "Frequentie", "Tijd", "Prijs", "Datum"]}
    a["titel"] = titel; a["url"] = url
    return a


def herhalend(freq, dag):
    freq, dag = freq.lower().strip(), dag.lower().strip()
    return ("elke" in freq or "per week" in dag or "per maand" in dag or dag in WEEKDAG
            or freq in WEEKDAG or re.match(r"(\d)e|laatste", freq) is not None)


def bereik(a):
    """Eén datum bij een terugkerende activiteit is de startdatum, geen einddatum."""
    start, eind = parse_datums(a["Datum"])
    if start and start == eind and herhalend(a["Frequentie"], a["Dag"]): eind = None
    return start, eind


def volgende_datums(a, vanaf, dagen=DAGEN_VOORUIT):
    """Zet 'Vrijdag, 3e dag v/d mnd, 19 sep 2025 - 31 dec 2026' om in concrete datums."""
    start, eind = bereik(a)
    freq, dag = a["Frequentie"].lower(), a["Dag"].lower().strip()
    if freq.startswith("eenmalig"):
        return [start.isoformat()] if start and vanaf <= start <= vanaf + dt.timedelta(days=dagen) else []
    if "maand" in freq and not re.match(r"(\d)e|laatste", freq): return []   # elke maand, welke dag onbekend
    wd = WEEKDAG.get(dag, WEEKDAG.get(freq.strip()))
    tot = vanaf + dt.timedelta(days=dagen)
    if eind: tot = min(tot, eind)
    van = max(vanaf, start) if start else vanaf
    if wd is None:  # geen vaste dag
        if herhalend(freq, dag): return []
        return [start.isoformat()] if start and vanaf <= start <= tot else []
    nth = re.match(r"(\d)e", freq)
    laatste = freq.startswith("laatste")
    uit, d = [], van
    while d <= tot:
        if d.weekday() == wd:
            if nth and (d.day - 1) // 7 + 1 != int(nth.group(1)): pass
            elif laatste and (d + dt.timedelta(days=7)).month == d.month: pass
            else: uit.append(d.isoformat())
        d += dt.timedelta(days=1)
    return uit


def schone_locatie(loc):
    """'Huizen, Wijkcentrum Holleblok, het' -> 'Wijkcentrum Holleblok'."""
    naam = re.sub(r"^\s*" + PLAATS + r"\s*,\s*", "", loc, flags=re.I)
    return re.sub(r",\s*(het|de|een)\s*$", "", naam, flags=re.I).strip()


def pdok(adres):
    q = urllib.parse.quote(adres)
    j = json.loads(get(f"https://api.pdok.nl/bzk/locatieserver/search/v3_1/free?q={q}&rows=1&fl=centroide_ll"))
    docs = j["response"]["docs"]
    if not docs: return None
    lon, lat = re.findall(r"[-\d.]+", docs[0]["centroide_ll"])
    return float(lat), float(lon)


def main():
    vandaag = dt.date.today()
    uit = []
    urls = activiteit_urls()
    print(f"{len(urls)} activiteitpagina's gevonden")
    for u in urls:
        try: a = parse_pagina(get(u), u)
        except Exception as e:
            print("overgeslagen:", u, e); continue
        time.sleep(1)  # rustig aan, we zijn te gast
        if not a["Locatie"].lower().startswith(PLAATS): continue
        rec = {"titel": a["titel"], "locatie": a["Locatie"], "adres": a["Adres"], "type": a["Type"],
               "leeftijd": a["Leeftijd"], "prijs": a["Prijs"], "tijd": a["Tijd"], "dag": a["Dag"],
               "frequentie": a["Frequentie"], "datums": volgende_datums(a, vandaag),
               "locatie_naam": schone_locatie(a["Locatie"]),
               "datum_tekst": a["Datum"], "start": bereik(a)[0].isoformat() if bereik(a)[0] else "",
               "loopt_tot": bereik(a)[1].isoformat() if bereik(a)[1] else "",
               "actief": not (bereik(a)[1] and bereik(a)[1] < vandaag),
               "bron": "Versa Welzijn", "bron_url": u, "laatst_gecontroleerd": vandaag.isoformat()}
        if "--geocode" in sys.argv and a["Adres"]:
            try: rec["lat"], rec["lon"] = pdok(a["Adres"])
            except Exception: pass
        uit.append(rec)
    with open("activiteiten.json", "w", encoding="utf-8") as f:
        json.dump(uit, f, ensure_ascii=False, indent=2)
    print(f"{len(uit)} activiteiten in {PLAATS} opgeslagen in activiteiten.json")


if __name__ == "__main__":
    main()
