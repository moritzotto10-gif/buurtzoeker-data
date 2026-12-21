#!/usr/bin/env python3
"""Leest de iCal-agenda van haven5.nl en schrijft haven5_activiteiten.json.
Gebruik: python3 scrape_haven5.py          (leest de live agenda)
         python3 scrape_haven5.py bestand.ics   (leest een .ics-bestand van schijf, om te testen)"""
import json, re, socket, sys, html, time, datetime as dt, urllib.request
try: from zoneinfo import ZoneInfo
except ImportError: ZoneInfo = None

BASE = "https://haven5.nl/agenda/"
UA = "BuurtzoekerDemo/0.1 (Buurten met Buren Huizen; contact: huizen@buurtenmetburen.nl)"
DAGEN = ["maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag", "zondag"]


def get(url, pogingen=4):
    """Haalt een pagina op. Bij 'Network is unreachable' (bijvoorbeeld een server zonder IPv6) wordt het opnieuw geprobeerd,
    afwisselend gewoon en alleen via IPv4, met een pauze ertussen."""
    laatste = None
    origineel = socket.getaddrinfo
    for poging in range(pogingen):
        if poging % 2 == 1:   # elke tweede poging alleen IPv4
            socket.getaddrinfo = lambda host, port, family=0, type=0, proto=0, flags=0: origineel(host, port, socket.AF_INET, type, proto, flags)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as ex:
            laatste = ex
            time.sleep(5 * (poging + 1))
        finally:
            socket.getaddrinfo = origineel
    raise laatste


def feeds():
    """De standaardfeed plus de komende vier maanden (parameters die de agenda niet kent worden genegeerd)."""
    u = [BASE + "?ical=1"]
    d = dt.date.today().replace(day=1)
    for _ in range(4):
        u.append(f"{BASE}?ical=1&eventDisplay=list&tribe-bar-date={d.isoformat()}")
        d = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return u


def uitvouwen(tekst):
    return re.sub(r"\r?\n[ \t]", "", tekst).splitlines()


def ontsnap(v):
    return v.replace("\\n", "\n").replace("\\N", "\n").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")


def tijd_naar_lokaal(waarde, params):
    """'20261216T100000' (TZID of lokaal) of '...Z' (UTC) of '20261216' (hele dag) -> (datetime of date, heledag)."""
    if re.fullmatch(r"\d{8}", waarde):
        return dt.datetime.strptime(waarde, "%Y%m%d").date(), True
    utc = waarde.endswith("Z")
    d = dt.datetime.strptime(waarde.rstrip("Z"), "%Y%m%dT%H%M%S")
    if utc and ZoneInfo:
        d = d.replace(tzinfo=dt.timezone.utc).astimezone(ZoneInfo("Europe/Amsterdam")).replace(tzinfo=None)
    return d, False


def parse_ics(tekst):
    events, cur = [], None
    for regel in uitvouwen(tekst):
        if regel == "BEGIN:VEVENT": cur = {}
        elif regel == "END:VEVENT":
            if cur is not None: events.append(cur)
            cur = None
        elif cur is not None and ":" in regel:
            naam, waarde = regel.split(":", 1)
            delen = naam.split(";")
            cur[delen[0].upper()] = (ontsnap(waarde), delen[1:])
    return events


def naar_record(e):
    if "DTSTART" not in e: return None
    start, heledag = tijd_naar_lokaal(*e["DTSTART"])
    eind = tijd_naar_lokaal(*e["DTEND"])[0] if "DTEND" in e else None
    datum = start if heledag else start.date()
    tijd = "" if heledag else start.strftime("%H:%M") + (f"-{eind.strftime('%H:%M')}" if isinstance(eind, dt.datetime) else "")
    beschrijving = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", e.get("DESCRIPTION", ("",))[0]))).strip()
    return {"titel": html.unescape(e.get("SUMMARY", ("",))[0]).strip(),
            "locatie": e.get("LOCATION", ("Haven 5",))[0] or "Haven 5", "locatie_naam": "Haven 5",
            "adres": "Havenstraat 5, 1271 AB Huizen", "dag": DAGEN[datum.weekday()], "tijd": tijd,
            "frequentie": "Eenmalig", "datums": [datum.isoformat()], "datum_tekst": datum.isoformat(),
            "start": datum.isoformat(), "loopt_tot": datum.isoformat(), "actief": datum >= dt.date.today(),
            "herhaling": e.get("RRULE", ("",))[0], "beschrijving": beschrijving[:400], "prijs": "", "leeftijd": "",
            "bron": "Haven 5", "bron_url": e.get("URL", (BASE,))[0], "uid": e.get("UID", ("",))[0],
            "laatst_gecontroleerd": dt.date.today().isoformat()}


def main():
    teksten = []
    if len(sys.argv) > 1:
        teksten.append(open(sys.argv[1], encoding="utf-8").read())
    else:
        for u in feeds():
            try: teksten.append(get(u))
            except Exception as ex: print("mislukt:", u, ex)
            time.sleep(1)
    uniek = {}
    for t in teksten:
        for e in parse_ics(t):
            r = naar_record(e)
            if r: uniek[(r["uid"] or r["titel"], r["start"], r["tijd"])] = r
    uit = sorted(uniek.values(), key=lambda r: (r["start"], r["tijd"]))
    json.dump(uit, open("haven5_activiteiten.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"{len(teksten)} feed(s) gelezen, {len(uit)} activiteiten opgeslagen in haven5_activiteiten.json")
    if uit: print(f"van {uit[0]['start']} tot {uit[-1]['start']}")
    for r in uit[:5]: print(" ", r["start"], r["tijd"], r["titel"])
    if any(r["herhaling"] for r in uit): print("let op: sommige activiteiten hebben een herhaalregel (RRULE), die wordt nog niet uitgerekend")


if __name__ == "__main__":
    main()
