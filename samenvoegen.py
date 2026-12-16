#!/usr/bin/env python3
"""Voegt de activiteiten van Versa Welzijn en Haven 5 samen tot data/activiteiten_samen.json.

Veiligheid: levert een bron vandaag niets (of veel minder dan eerder) op, dan blijven de oude gegevens van die
bron staan en eindigt dit script met een foutmelding, zodat GitHub een mail stuurt.
"""
import json, os, re, sys, datetime as dt

VERSA, HAVEN = "activiteiten.json", "haven5_activiteiten.json"
UIT, STATUS = "data/activiteiten_samen.json", "data/status.json"
DREMPEL = 0.5   # minder dan de helft van de vorige keer = verdacht
VELDEN = ("titel", "bron", "bron_url", "locatie_naam", "adres", "dag", "tijd", "frequentie", "datums",
          "start", "loopt_tot", "prijs", "leeftijd", "beschrijving", "laatst_gecontroleerd")


def laad(pad):
    try:
        with open(pad, encoding="utf-8") as f: return json.load(f)
    except Exception:
        return []


def norm(t): return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()
def starttijd(t): return t.split("-")[0].strip()
def slug(url): return re.sub(r"/\d{4}-\d{2}-\d{2}/?$", "", url).rstrip("/").rsplit("/", 1)[-1]


def maak(r, **extra):
    rec = {k: r.get(k, "") for k in VELDEN}
    rec["datums"] = list(r.get("datums", []))
    rec["id"] = slug(rec["bron_url"]) or norm(rec["titel"]).replace(" ", "-")
    rec.update(extra)
    return rec


def versa_records(rijen):
    return [maak(r) for r in rijen if r.get("actief", True)]


def haven_records(rijen, vandaag):
    groepen = {}
    for r in rijen:
        if "gesloten" in r["titel"].lower() or r["start"] < vandaag: continue
        g = groepen.setdefault((r["titel"], r["tijd"]), maak(r, datums=[], frequentie="Losse data"))
        g["datums"].append(r["start"])
    uit = list(groepen.values())
    for g in uit:
        g["start"], g["loopt_tot"] = min(g["datums"]), max(g["datums"])
    return uit


def ontdubbel(versa, haven):
    """Haal Haven 5-data weg die al bij Versa staan (zelfde titel, datum en starttijd)."""
    bekend = {(norm(r["titel"]), d, starttijd(r["tijd"])) for r in versa for d in r["datums"]}
    uit = []
    for g in haven:
        g["datums"] = [d for d in g["datums"] if (norm(g["titel"]), d, starttijd(g["tijd"])) not in bekend]
        if g["datums"]: uit.append(g)
    return uit


def main():
    vandaag = dt.date.today().isoformat()
    vorig = laad(UIT)
    vorig = vorig.get("activiteiten", []) if isinstance(vorig, dict) else []
    nieuw = {"Versa Welzijn": versa_records(laad(VERSA)), "Haven 5": haven_records(laad(HAVEN), vandaag)}
    status, problemen, resultaat = {}, [], {}
    for bron, recs in nieuw.items():
        oud = [r for r in vorig if r["bron"] == bron]
        slecht = len(recs) == 0 or (len(oud) >= 5 and len(recs) < DREMPEL * len(oud))
        if slecht:
            problemen.append(f"{bron}: {len(recs)} activiteiten tegenover {len(oud)} de vorige keer, oude gegevens behouden")
            recs = oud
        resultaat[bron] = recs
        status[bron] = {"aantal": len(recs), "vorig": len(oud), "ok": not slecht}
    resultaat["Haven 5"] = ontdubbel(resultaat["Versa Welzijn"], resultaat["Haven 5"])
    alles = [r for recs in resultaat.values() for r in recs]
    os.makedirs("data", exist_ok=True)
    nu = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(UIT, "w", encoding="utf-8") as f:
        json.dump({"bijgewerkt": nu, "activiteiten": alles}, f, ensure_ascii=False, indent=1)
    with open(STATUS, "w", encoding="utf-8") as f:
        json.dump({"bijgewerkt": nu, "bronnen": status, "problemen": problemen}, f, ensure_ascii=False, indent=1)
    print(f"{len(alles)} activiteiten opgeslagen:", {b: s["aantal"] for b, s in status.items()})
    if problemen:
        print("PROBLEMEN:\n  " + "\n  ".join(problemen)); sys.exit(1)


if __name__ == "__main__":
    main()
