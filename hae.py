#!/usr/bin/env python3
"""Sporttiviikko – hakee kuluvan viikon (ma–su Suomen aikaa) ottelut
ja kirjoittaa ne tiedostoon viikko.json.

Ajo:  python3 hae.py            -> kuluva viikko
      python3 hae.py 2026-12-07 -> viikko, johon annettu päivä kuuluu (testaus)
"""
import json
import sys
import urllib.request
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Helsinki")
UA = {"User-Agent": "Mozilla/5.0 (Sporttiviikko; github.com/peirani/sporttiviikko)",
      "Accept": "application/json"}

# Valioliiga: kaikki ottelut (3.12.2026 alkaen). Jos halutaan taas rajata suosikkeihin,
# laita tähän FPL:n joukkue-id:t, esim. {1, 2, 12, 14, 15, 16}. Tyhjä = kaikki joukkueet.
PL_SUOSIKIT = set()

# WRC 2027 -kalenteri (sama kuin Ralli Livessä)
WRC_KAUSI = [
    ("Monte Carlo", "2027-01-21", "2027-01-24"),
    ("Ruotsi", "2027-02-18", "2027-02-21"),
    ("Safari Kenia", "2027-03-18", "2027-03-21"),
    ("Kroatia", "2027-04-08", "2027-04-11"),
    ("Kanariansaaret", "2027-05-06", "2027-05-09"),
    ("Japani", "2027-06-03", "2027-06-06"),
    ("Akropolis", "2027-06-24", "2027-06-27"),
    ("Italia (Rooma)", "2027-07-08", "2027-07-11"),
    ("Viro", "2027-07-22", "2027-07-25"),
    ("Suomi", "2027-07-29", "2027-08-01"),
    ("USA", "2027-08-26", "2027-08-29"),
    ("Skotlanti", "2027-09-30", "2027-10-03"),
    ("Paraguay", "2027-10-21", "2027-10-24"),
    ("Chile", "2027-11-04", "2027-11-07"),
    ("Saudi-Arabia", "2027-11-25", "2027-11-28"),
]


def hae(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def utc(s):
    """ISO-aika -> aware datetime (UTC)."""
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    d = datetime.fromisoformat(s)
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


def iso(d):
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- NHL
def nhl(alku, loppu):
    tulos, nahty = [], set()
    # NHL:n "viikko" alkaa annetusta päivästä (ET). Haetaan kaksi viikkoa,
    # jotta Suomen maanantaiyön pelit (ET sunnuntai-ilta) tulevat mukaan.
    for paiva in (alku.date() - timedelta(days=1), alku.date() + timedelta(days=6)):
        data = hae(f"https://api-web.nhle.com/v1/schedule/{paiva.isoformat()}")
        for vk in data.get("gameWeek", []):
            for g in vk.get("games", []):
                if g["id"] in nahty:
                    continue
                t = utc(g["startTimeUTC"])
                if not (alku <= t < loppu):
                    continue
                nahty.add(g["id"])
                h, a = g["homeTeam"], g["awayTeam"]
                tila = {"FUT": "tulossa", "PRE": "tulossa", "LIVE": "kaynnissa",
                        "CRIT": "kaynnissa", "FINAL": "paattynyt",
                        "OFF": "paattynyt"}.get(g.get("gameState"), "tulossa")
                lisa = ""
                last = (g.get("gameOutcome") or {}).get("lastPeriodType")
                if last == "OT":
                    lisa = "ja"
                elif last == "SO":
                    lisa = "vl"
                tulos.append({
                    "laji": "NHL",
                    "alku": iso(t),
                    "koti": f'{h["placeName"]["default"]} {h["commonName"]["default"]}',
                    "vieras": f'{a["placeName"]["default"]} {a["commonName"]["default"]}',
                    "kotiLyh": h.get("abbrev"),
                    "vierasLyh": a.get("abbrev"),
                    "tila": tila,
                    "tulos": [h["score"], a["score"]] if tila != "tulossa" and "score" in h and "score" in a else None,
                    "lisa": lisa,
                })
    return tulos


# ---------------------------------------------------------------- Liiga
def liiga(alku, loppu):
    tulos, nahty = [], set()
    for i in range(7):
        pv = (alku + timedelta(days=i)).date().isoformat()
        for sarja in ("runkosarja", "playoffs"):
            try:
                data = hae(f"https://liiga.fi/api/v2/games?tournament={sarja}&date={pv}")
            except Exception:
                if sarja == "runkosarja":
                    raise
                continue  # playoffs-sarjaa ei ole syksyllä
            # Päiväkohtainen haku palauttaa olion {"games": [...], ...},
            # viikkohaku pelkän listan – hyväksytään molemmat.
            if isinstance(data, dict):
                pelit = data.get("games")
                if pelit is None:
                    print(f"  Liiga {sarja} {pv}: tuntematon muoto, avaimet {list(data)[:8]}")
                    pelit = []
            else:
                pelit = data
            for g in pelit:
                if g["id"] in nahty:
                    continue
                t = utc(g["start"])
                if not (alku <= t < loppu):
                    continue
                nahty.add(g["id"])
                h, a = g["homeTeam"], g["awayTeam"]
                if g.get("ended"):
                    tila = "paattynyt"
                elif g.get("started"):
                    tila = "kaynnissa"
                else:
                    tila = "tulossa"
                ft = g.get("finishedType") or ""
                lisa = "vl" if "WINNING_SHOT" in ft else ("ja" if "EXTENDED" in ft or "OVERTIME" in ft else "")
                tulos.append({
                    "laji": "Liiga",
                    "alku": iso(t),
                    "koti": h.get("teamName") or h.get("teamPlaceholder") or "?",
                    "vieras": a.get("teamName") or a.get("teamPlaceholder") or "?",
                    "tila": tila,
                    "tulos": [h.get("goals", 0), a.get("goals", 0)] if tila != "tulossa" else None,
                    "lisa": lisa,
                    "sarja": "Playoffs" if sarja == "playoffs" else "",
                })
    return tulos


# ---------------------------------------------------------------- Valioliiga
def valioliiga(alku, loppu):
    joukkueet = {t["id"]: t["name"] for t in hae(
        "https://fantasy.premierleague.com/api/bootstrap-static/")["teams"]}
    tulos = []
    for f in hae("https://fantasy.premierleague.com/api/fixtures/"):
        if not f.get("kickoff_time"):
            continue
        if PL_SUOSIKIT and f["team_h"] not in PL_SUOSIKIT and f["team_a"] not in PL_SUOSIKIT:
            continue
        t = utc(f["kickoff_time"])
        if not (alku <= t < loppu):
            continue
        if f.get("finished") or f.get("finished_provisional"):
            tila = "paattynyt"
        elif f.get("started"):
            tila = "kaynnissa"
        else:
            tila = "tulossa"
        hs, as_ = f.get("team_h_score"), f.get("team_a_score")
        tulos.append({
            "laji": "Valioliiga",
            "alku": iso(t),
            "koti": joukkueet.get(f["team_h"], "?"),
            "vieras": joukkueet.get(f["team_a"], "?"),
            "tila": tila,
            "tulos": [hs, as_] if hs is not None and as_ is not None else None,
            "lisa": "",
            "aikaAuki": bool(f.get("provisional_start_time")),
        })
    return tulos


# ---------------------------------------------------------------- Mestarien liiga
CL_NIMET = {"Paris": "PSG", "Atleti": "Atlético", "S. Bratislava": "Slovan Bratislava"}


def mestarienliiga(alku, loppu):
    ma = alku.date()
    su = (alku + timedelta(days=6)).date()
    data = hae("https://match.uefa.com/v5/matches?competitionId=1"
               f"&fromDate={ma.isoformat()}&toDate={su.isoformat()}"
               "&order=ASC&offset=0&limit=100")
    tulos = []
    for m in data:
        t = utc(m["kickOffTime"]["dateTime"])
        if not (alku <= t < loppu):
            continue
        h, a = m["homeTeam"], m["awayTeam"]
        st = m.get("status", "")
        tila = {"FINISHED": "paattynyt", "LIVE": "kaynnissa"}.get(st, "tulossa")
        sc = (m.get("score") or {}).get("total")
        syy = ((m.get("winner") or {}).get("match") or {}).get("reason", "")
        lisa = "rp" if "PENALT" in syy else ("ja" if "EXTRA" in syy else "")
        nimi = lambda x: CL_NIMET.get(x["internationalName"], x["internationalName"])
        tulos.append({
            "laji": "Mestarien liiga",
            "alku": iso(t),
            "koti": nimi(h),
            "vieras": nimi(a),
            "tila": tila,
            "tulos": [sc["home"], sc["away"]] if sc and tila != "tulossa" else None,
            "lisa": lisa,
        })
    return tulos


# ---------------------------------------------------------------- Jääkiekon MM 2027
# IIHF:n otteluohjelma (versio 8.9.2026). Ajat paikallista aikaa GMT+2 (= Suomen aika -1 h).
# Muoto: päivä toukokuuta | klo | lohko | koti | vieras  (jatkopeleissä nimi, joukkueet TBD)
MM_2027 = """
13|20:20|A|SUI|GER
14|16:20|B|CZE|NOR
14|16:20|A|UKR|SWE
14|20:20|B|CAN|USA
14|20:20|A|FIN|LAT
15|12:20|B|SVK|DEN
15|16:20|A|SUI|SLO
15|16:20|B|KAZ|CZE
15|20:20|A|AUT|GER
15|20:20|B|HUN|CAN
16|12:20|A|SWE|LAT
16|12:20|B|SVK|KAZ
16|16:20|A|SUI|FIN
16|16:20|B|HUN|DEN
16|20:20|A|GER|UKR
16|20:20|B|NOR|USA
17|16:20|A|SLO|SWE
17|16:20|B|CAN|NOR
17|20:20|A|AUT|FIN
17|20:20|B|USA|CZE
18|16:20|A|UKR|AUT
18|16:20|B|KAZ|DEN
18|20:20|A|LAT|SUI
18|20:20|B|SVK|HUN
19|16:20|A|GER|FIN
19|16:20|B|USA|KAZ
19|20:20|A|SLO|UKR
19|20:20|B|CZE|HUN
20|16:20|A|SWE|AUT
20|16:20|B|CAN|SVK
20|20:20|A|GER|SLO
20|20:20|B|DEN|NOR
21|16:20|A|LAT|UKR
21|16:20|B|CAN|KAZ
21|20:20|A|SWE|SUI
21|20:20|B|USA|HUN
22|12:20|A|AUT|SLO
22|12:20|B|NOR|KAZ
22|16:20|A|LAT|GER
22|16:20|B|DEN|CZE
22|20:20|A|FIN|UKR
22|20:20|B|SVK|USA
23|16:20|A|SUI|AUT
23|16:20|B|HUN|NOR
23|20:20|A|FIN|SWE
23|20:20|B|DEN|CAN
24|16:20|A|SLO|LAT
24|16:20|B|KAZ|HUN
24|20:20|A|UKR|SUI
24|20:20|B|CZE|SVK
25|12:20|A|FIN|SLO
25|12:20|B|USA|DEN
25|16:20|A|LAT|AUT
25|16:20|B|NOR|SVK
25|20:20|A|GER|SWE
25|20:20|B|CZE|CAN
27|16:20|PV|Puolivälierä|
27|16:20|PV|Puolivälierä|
27|20:20|PV|Puolivälierä|
27|20:20|PV|Puolivälierä|
29|14:20|VV|Välierä|
29|18:20|VV|Välierä|
30|15:20|PR|Pronssiottelu|
30|20:20|FI|Finaali|
"""
MM_MAAT = {"SUI": "Sveitsi", "GER": "Saksa", "CZE": "Tšekki", "NOR": "Norja", "UKR": "Ukraina",
           "SWE": "Ruotsi", "CAN": "Kanada", "USA": "USA", "FIN": "Suomi", "LAT": "Latvia",
           "SVK": "Slovakia", "DEN": "Tanska", "SLO": "Slovenia", "KAZ": "Kazakstan",
           "AUT": "Itävalta", "HUN": "Unkari"}


def mm_kisat(alku, loppu):
    tulos = []
    for r in MM_2027.strip().splitlines():
        pv, klo, lohko, a, b = r.split("|")
        h, m = map(int, klo.split(":"))
        t = datetime(2027, 5, int(pv), h, m, tzinfo=timezone(timedelta(hours=2)))
        if not (alku <= t < loppu):
            continue
        if lohko in ("A", "B"):
            koti, vieras = MM_MAAT[a], MM_MAAT[b]
            sarja = f"Lohko {lohko}"
        else:
            koti, vieras, sarja = a, "", ""
        tulos.append({
            "laji": "MM-kiekko",
            "alku": iso(t),
            "koti": koti,
            "vieras": vieras,
            "tila": "tulossa",
            "tulos": None,
            "lisa": "",
            "sarja": sarja,
        })
    return tulos


# ---------------------------------------------------------------- F1
def f1(alku, loppu):
    tulos = []
    data = hae("https://api.jolpi.ca/ergast/f1/current/races.json")
    for r in data["MRData"]["RaceTable"]["Races"]:
        for nimi, osa in (("Aika-ajot", r.get("Qualifying")), ("Kilpailu", r)):
            if not osa or "date" not in osa:
                continue
            t = utc(f'{osa["date"]}T{osa.get("time", "12:00:00Z")}')
            if not (alku <= t < loppu):
                continue
            tulos.append({
                "laji": "F1",
                "alku": iso(t),
                "nimi": r["raceName"],
                "osa": nimi,
                "paikka": r.get("Circuit", {}).get("Location", {}).get("locality", ""),
                "tila": "paattynyt" if t + timedelta(hours=2) < datetime.now(timezone.utc) else "tulossa",
            })
    return tulos


# ---------------------------------------------------------------- WRC
def wrc(alku, loppu):
    tulos = []
    for nimi, a, l in WRC_KAUSI:
        ra = datetime.combine(date.fromisoformat(a), time(0), TZ)
        rl = datetime.combine(date.fromisoformat(l), time(0), TZ) + timedelta(days=1)
        if ra < loppu and rl > alku:
            tulos.append({
                "laji": "WRC",
                "alku": a,          # päivämäärä, ei kellonaikaa
                "loppu": l,
                "nimi": nimi,
                "suomi": nimi == "Suomi",
                "tila": "kokopaiva",
            })
    return tulos


LAHTEET = [("NHL", nhl), ("Liiga", liiga), ("Valioliiga", valioliiga),
           ("Mestarien liiga", mestarienliiga),
           ("MM-kiekko", mm_kisat), ("F1", f1), ("WRC", wrc)]


def hae_viikko(ma, otsikko):
    """Hakee yhden viikon (ma–su) tapahtumat kaikista lähteistä."""
    alku = datetime.combine(ma, time(0), TZ)
    loppu = alku + timedelta(days=7)
    print(f"--- {otsikko}: viikko {ma.isocalendar()[1]} ({ma.isoformat()}) ---")
    tapahtumat, virheet = [], {}
    for nimi, fn in LAHTEET:
        try:
            rivit = fn(alku, loppu)
            tapahtumat += rivit
            print(f"{nimi}: {len(rivit)} kpl")
        except Exception as e:
            virheet[nimi] = f"{type(e).__name__}: {e}"
            print(f"{nimi}: VIRHE {virheet[nimi]}")
    tapahtumat.sort(key=lambda x: (x["alku"], x["laji"]))
    return {
        "viikko": {
            "alku": ma.isoformat(),
            "loppu": (ma + timedelta(days=6)).isoformat(),
            "numero": ma.isocalendar()[1],
        },
        "tapahtumat": tapahtumat,
        "virheet": virheet,
    }


def main():
    nyt = datetime.now(TZ)
    paiva = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else nyt.date()
    ma = paiva - timedelta(days=paiva.weekday())

    ulos = hae_viikko(ma, "Tämä viikko")
    ulos["seuraava"] = hae_viikko(ma + timedelta(days=7), "Ensi viikko")
    ulos["paivitetty"] = iso(datetime.now(timezone.utc))

    with open("viikko.json", "w", encoding="utf-8") as f:
        json.dump(ulos, f, ensure_ascii=False, indent=1)
    s = ulos["seuraava"]
    print(f"Valmis: tämä viikko {len(ulos['tapahtumat'])} tapahtumaa, "
          f"ensi viikko {len(s['tapahtumat'])} tapahtumaa, "
          f"virheitä {len(ulos['virheet']) + len(s['virheet'])}")


if __name__ == "__main__":
    main()
