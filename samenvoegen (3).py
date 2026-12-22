#!/usr/bin/env python3
"""Voegt de activiteiten van Versa Welzijn, Haven 5 en Buurtgeluk samen tot data/activiteiten_samen.json.

- Dubbelingen: een Buurtgeluk-activiteit die al bij Versa of Haven 5 staat (zelfde titel en een dag die past), wordt niet
  nog eens getoond. Weet Buurtgeluk de dagen van een Versa-activiteit waar Versa alleen '2x per week' zegt, dan vult het die aan.
- Veiligheid: levert een bron vandaag niets (of veel minder dan eerder) op, dan blijven de oude gegevens van die bron staan
  en eindigt dit script met een foutmelding, zodat GitHub een mail stuurt.
"""
import difflib, json, os, re, sys, datetime as dt

BRONNEN = {"Versa Welzijn": "activiteiten.json", "Haven 5": "haven5_activiteiten.json", "Buurtgeluk": "buurtgeluk_activiteiten.json"}
UIT, STATUS = "data/activiteiten_samen.json", "data/status.json"
DREMPEL = 0.5   # minder dan de helft van de vorige keer = verdacht
DAGNAMEN = ["maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag", "zondag"]
VELDEN = ("titel", "bron", "bron_url", "locatie_naam", "adres", "dag", "tijd", "frequentie", "datums", "start", "loopt_tot",
          "prijs", "leeftijd", "beschrijving", "datum_tekst", "categorie", "laatst_gecontroleerd", "laatst_gezien")


def laad(pad):
    try:
        with open(pad, encoding="utf-8") as f: return json.load(f)
    except Exception:
        return []


def norm(t): return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()
def starttijd(t): return t.split("-")[0].strip()
def slug(url): return re.sub(r"/\d{4}-\d{2}-\d{2}/?$", "", url).rstrip("/").rsplit("/", 1)[-1]
def weekdagen(datums): return {dt.date.fromisoformat(d).weekday() for d in datums}


def maak(r, **extra):
    rec = {k: r.get(k, "") for k in VELDEN}
    rec["datums"] = list(r.get("datums", []))
    rec["id"] = slug(rec["bron_url"]) or norm(rec["titel"]).replace(" ", "-")
    rec.update(extra)
    return rec


def versa_records(rijen, vandaag):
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


def buurtgeluk_records(rijen, vandaag):
    uit = []
    for r in rijen:
        rec = maak(r)
        rec["datums"] = [d for d in rec["datums"] if d >= vandaag]
        rec["dag"] = ", ".join(DAGNAMEN[i] for i in sorted(weekdagen(rec["datums"])))
        uit.append(rec)
    return uit


def zelfde_titel(a, b):
    na, nb = norm(a), norm(b)
    if na == nb: return True
    if min(len(na), len(nb)) >= 10 and (na in nb or nb in na): return True
    return difflib.SequenceMatcher(None, na, nb).ratio() >= 0.8


def ontdubbel(versa, haven):
    """Haal Haven 5-data weg die al bij Versa staan (zelfde titel, datum en starttijd)."""
    bekend = {(norm(r["titel"]), d, starttijd(r["tijd"])) for r in versa for d in r["datums"]}
    uit = []
    for g in haven:
        g["datums"] = [d for d in g["datums"] if (norm(g["titel"]), d, starttijd(g["tijd"])) not in bekend]
        if g["datums"]: uit.append(g)
    return uit


def voeg_buurtgeluk_toe(bg, versa, haven):
    """Buurtgeluk-activiteiten die al bestaan vervallen (en vullen ontbrekende dagen aan); de rest is nieuw."""
    nieuw, aangevuld, dubbel = [], 0, 0
    for g in bg:
        wg = weekdagen(g["datums"])
        treffer = None
        for r in versa + haven:
            if not zelfde_titel(g["titel"], r["titel"]): continue
            wr = weekdagen(r["datums"])
            if wr and wg and not (wr & wg): continue   # andere dagen: waarschijnlijk een andere activiteit
            treffer = r; break
        if treffer is None:
            nieuw.append(g); continue
        dubbel += 1
        treffer.setdefault("ook_op", []).append({"bron": "Buurtgeluk", "bron_url": g["bron_url"]})
        if not treffer["datums"] and g["datums"]:   # bijvoorbeeld Versa: '2x per week'
            treffer.update(datums=g["datums"], dag=g["dag"], start=g["start"], loopt_tot=g["loopt_tot"],
                           tijd=treffer["tijd"] if "-" in treffer["tijd"] else (g["tijd"] or treffer["tijd"]),
                           aangevuld_door="Buurtgeluk")
            aangevuld += 1
    return nieuw, dubbel, aangevuld


RESPIJT_DAGEN = 3
ALARM_NA = 2   # een bron moet twee nachten achter elkaar mislukken voordat de run rood wordt


def respijt(nieuw, oud, vandaag):
    """Een activiteit die vannacht niet gevonden werd (bijvoorbeeld door een time-out) blijft nog 3 dagen staan."""
    ids = {r["id"] for r in nieuw}
    grens = (dt.date.fromisoformat(vandaag) - dt.timedelta(days=RESPIJT_DAGEN)).isoformat()
    for r in nieuw: r["laatst_gezien"] = vandaag
    behouden = []
    for r in oud:
        if r["id"] in ids: continue
        gezien = r.get("laatst_gezien") or r.get("laatst_gecontroleerd") or ""
        if gezien >= grens and any(d >= vandaag for d in r.get("datums", [])) or (gezien >= grens and not r.get("datums")):
            r["niet_gevonden"] = True; behouden.append(r)
    return nieuw + behouden, len(behouden)


def main():
    vandaag = dt.date.today().isoformat()
    vorig = laad(UIT)
    vorig = vorig.get("activiteiten", []) if isinstance(vorig, dict) else []
    nieuw = {"Versa Welzijn": versa_records(laad(BRONNEN["Versa Welzijn"]), vandaag),
             "Haven 5": haven_records(laad(BRONNEN["Haven 5"]), vandaag),
             "Buurtgeluk": buurtgeluk_records(laad(BRONNEN["Buurtgeluk"]), vandaag)}
    vorige_status = laad(STATUS)
    vorige_status = vorige_status.get("bronnen", {}) if isinstance(vorige_status, dict) else {}
    status, problemen, waarschuwingen, resultaat = {}, [], [], {}
    for bron, recs in nieuw.items():
        oud = [r for r in vorig if r["bron"] == bron]
        slecht = len(recs) == 0 or (len(oud) >= 5 and len(recs) < DREMPEL * len(oud))
        teller = vorige_status.get(bron, {}).get("mislukt_achtereen", 0) + 1 if slecht else 0
        if slecht:
            tekst = f"{bron}: {len(recs)} activiteiten tegenover {len(oud)} de vorige keer, oude gegevens behouden ({teller}e nacht op rij)"
            (problemen if teller >= ALARM_NA else waarschuwingen).append(tekst)
            recs = oud
        if not slecht:
            recs, behouden = respijt(recs, oud, vandaag)
        else:
            behouden = 0
        resultaat[bron] = recs
        status[bron] = {"aantal": len(recs), "vorig": len(oud), "ok": not slecht, "mislukt_achtereen": teller, "tijdelijk_niet_gevonden": behouden}
    resultaat["Haven 5"] = ontdubbel(resultaat["Versa Welzijn"], resultaat["Haven 5"])
    resultaat["Buurtgeluk"], dubbel, aangevuld = voeg_buurtgeluk_toe(resultaat["Buurtgeluk"], resultaat["Versa Welzijn"], resultaat["Haven 5"])
    status["Buurtgeluk"].update(dubbel_met_andere_bron=dubbel, dagen_aangevuld=aangevuld, nieuw=len(resultaat["Buurtgeluk"]))
    alles = [r for recs in resultaat.values() for r in recs]
    os.makedirs("data", exist_ok=True)
    nu = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(UIT, "w", encoding="utf-8") as f:
        json.dump({"bijgewerkt": nu, "activiteiten": alles}, f, ensure_ascii=False, indent=1)
    with open(STATUS, "w", encoding="utf-8") as f:
        json.dump({"bijgewerkt": nu, "bronnen": status, "problemen": problemen, "waarschuwingen": waarschuwingen}, f, ensure_ascii=False, indent=1)
    print(f"{len(alles)} activiteiten opgeslagen:", {b: len(r) for b, r in resultaat.items()},
          f"| Buurtgeluk: {dubbel} al bekend, {aangevuld} met aangevulde dagen")
    if waarschuwingen:
        print("WAARSCHUWING (nog geen alarm):\n  " + "\n  ".join(waarschuwingen))
    if problemen:
        print("PROBLEMEN:\n  " + "\n  ".join(problemen)); sys.exit(1)


if __name__ == "__main__":
    main()
