#!/usr/bin/env python3
"""Körs av GitHub Actions: läser ärenden och import/*.csv till databasen."""
import csv, json, re, sys
from contextlib import closing
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import dhl

ROT = Path(__file__).resolve().parent
BETRODDA = {"OWNER", "MEMBER", "COLLABORATOR"}
FALT = {"Registreringsnummer": "regnr", "Ort": "ort", "Datum": "datum", "Landskod": "land",
        "Fordonstyp": "typ", "Ägartyp": "agartyp", "Ägarföretag": "agare"}


def tolka(text):
    delar = re.split(r"^### (.+?)\s*$", text.replace("\r\n", "\n"), flags=re.M)
    svar = {}
    for rubrik, varde in zip(delar[1::2], delar[2::2]):
        if rubrik in FALT:
            varde = varde.strip()
            svar[FALT[rubrik]] = "" if varde == "_No response_" else varde
    return svar


def behandla(db, arende):
    """Returnerar svarstext, eller None om ärendet inte är en bilregistrering."""
    if arende["author_association"] not in BETRODDA:
        return None
    rad = tolka(arende.get("body") or "")
    if "regnr" not in rad:
        return None
    if not rad.get("datum"):
        skapad = datetime.fromisoformat(arende["created_at"].replace("Z", "+00:00"))
        rad["datum"] = skapad.astimezone(ZoneInfo("Europe/Stockholm")).date().isoformat()
    svar, fel = [], False
    for nr in filter(None, map(str.strip, re.split(r"[\n,;]", rad["regnr"]))):
        try:
            regnr, nytt, obs = dhl.spara(db, {**rad, "regnr": nr, "logga_bekraftad": "1"})
            svar.append(f"- {regnr}: " + ("nytt fordon" if nytt else
                        "fanns redan, ny observation" if obs else "fanns redan"))
        except ValueError as e:
            fel = True
            svar.append(f"- Inte sparat: {e}")
    if fel:
        svar.append("\nRätta genom att redigera ärendet och öppna det igen.")
    return "\n".join(svar)


def importera_mapp(db, mapp):
    for fil in sorted(mapp.glob("*.csv")):
        try:
            fel = dhl.importera(db, fil)[2]
        except (ValueError, csv.Error) as e:
            fel = [str(e)]
        rapport = fil.with_suffix(".fel.txt")
        if fel:
            rapport.write_text("\n".join(fel) + "\n", encoding="utf-8")
        elif rapport.exists():
            rapport.unlink()
        fil.unlink()  # originalet finns kvar i git-historiken


def oversikt(db):
    c = lambda x: re.sub(r"([\\|<>\[\]`*_])", r"\\\1", str(x or "–")).replace("\n", " ")
    rader = db.execute("""SELECT f.*, count(o.id) n, max(o.datum) senast FROM fordon f
        LEFT JOIN observationer o ON o.fordon_id=f.id GROUP BY f.id
        ORDER BY senast DESC, regnr""").fetchall()
    ut = [f"# DHL-bilar: {len(rader)} fordon", "",
          "| Nummer | Land | Typ | Ägartyp | Ägare | Obs. | Senast |", "|---|---|---|---|---|---|---|"]
    ut += ["| " + " | ".join(c(r[k]) for k in ("regnr", "land", "typ", "agartyp", "agare"))
           + f" | {r['n']} | {c(r['senast'])} |" for r in rader]
    return "\n".join(ut) + "\n"


def kor(arendefil, svarsmapp, rot=ROT):
    svarsmapp.mkdir(parents=True, exist_ok=True)
    with closing(dhl.anslut(rot / "dhl.db")) as db:
        importera_mapp(db, rot / "import")
        for rad in arendefil.read_text(encoding="utf-8").splitlines():
            arende = json.loads(rad)
            svar = behandla(db, arende)
            if svar is not None:
                (svarsmapp / f"{int(arende['number'])}.md").write_text(svar or "Inget nummer angivet.",
                                                                     encoding="utf-8")
        dhl.exportera(db, rot / "fordon.csv")
        (rot / "OVERSIKT.md").write_text(oversikt(db), encoding="utf-8")


if __name__ == "__main__":
    kor(Path(sys.argv[1]), Path(sys.argv[2]))
