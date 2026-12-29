#!/usr/bin/env python3
"""Databas över DHL-märkta fordon. Kräver bara Python 3.8+.

  python3 dhl.py webb            formulär på den här datorn
  python3 dhl.py webb --lan      formulär även för mobilen på samma wifi
  python3 dhl.py import fil.csv  läs in CSV
  python3 dhl.py export fil.csv  skriv ut allt till CSV
"""
import argparse, csv, html, re, secrets, socket, sqlite3, sys
from contextlib import closing
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

DB = Path(__file__).resolve().parent / "dhl.db"
TYPER = ["okänd", "skåpbil", "lastbil", "dragbil", "släp", "personbil", "annat"]
BOLAG = ["okänt", "Express", "Freight", "eCommerce", "Supply Chain", "annat"]
AGARTYPER = ["okänd", "DHL", "underleverantör", "leasingbolag"]
FALT = ["regnr", "land", "typ", "marke_modell", "dhl_bolag", "agartyp", "agare",
        "kalla", "logga_bekraftad", "datum", "ort", "anteckning"]
SCHEMA = """
CREATE TABLE IF NOT EXISTS fordon (
  id INTEGER PRIMARY KEY,
  regnr TEXT NOT NULL,
  land TEXT NOT NULL DEFAULT 'S',
  typ TEXT NOT NULL DEFAULT 'okänd',
  marke_modell TEXT NOT NULL DEFAULT '',
  dhl_bolag TEXT NOT NULL DEFAULT 'okänt',
  agartyp TEXT NOT NULL DEFAULT 'okänd',
  agare TEXT NOT NULL DEFAULT '',
  kalla TEXT NOT NULL DEFAULT 'egen observation',
  logga_bekraftad INTEGER NOT NULL DEFAULT 0 CHECK (logga_bekraftad IN (0,1)),
  UNIQUE (regnr, land)
);
CREATE TABLE IF NOT EXISTS observationer (
  id INTEGER PRIMARY KEY,
  fordon_id INTEGER NOT NULL REFERENCES fordon(id) ON DELETE CASCADE,
  datum TEXT NOT NULL,
  ort TEXT NOT NULL DEFAULT '',
  anteckning TEXT NOT NULL DEFAULT '',
  UNIQUE (fordon_id, datum, ort)
);
"""


def anslut(fil=None):
    db = sqlite3.connect(str(fil or DB))
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA)
    return db


def spara(db, rad):
    """Sparar fordon och eventuell observation. Tomma fält skriver inte över gamla."""
    v = {k: (rad.get(k) or "").strip() for k in FALT}
    land = v["land"].upper() or "S"
    if land == "SE":
        land = "S"
    if not re.fullmatch(r"[A-Z]{1,3}", land):
        raise ValueError(f"ogiltig landskod: {land}")
    regnr = re.sub(r"[\s-]", "", v["regnr"]).upper()
    if land == "S":
        # I, Q, V, Å, Ä och Ö används inte. O används inte som sista tecken.
        if not re.fullmatch(r"[A-HJ-PR-UW-Z]{3}[0-9]{2}[0-9A-HJ-NPR-UW-Z]", regnr):
            raise ValueError(f"ogiltigt svenskt registreringsnummer: {regnr or '(tomt)'}")
    elif not re.fullmatch(r"[^\W_]{2,12}", regnr):
        raise ValueError(f"ogiltigt registreringsnummer: {regnr or '(tomt)'}")
    for falt, val in (("typ", TYPER), ("dhl_bolag", BOLAG), ("agartyp", AGARTYPER)):
        if v[falt] and v[falt] not in val:
            raise ValueError(f"{falt} måste vara något av: {', '.join(val)}")
    logga = v["logga_bekraftad"].lower()
    if logga not in ("", "0", "1", "ja", "nej"):
        raise ValueError("logga_bekraftad måste vara 1/0 eller ja/nej")
    if v["datum"]:
        try:
            v["datum"] = date.fromisoformat(v["datum"]).isoformat()
        except ValueError:
            raise ValueError(f"ogiltigt datum (ÅÅÅÅ-MM-DD): {v['datum']}") from None
    elif v["ort"] or v["anteckning"]:
        raise ValueError("datum saknas för observationen")

    with db:
        nytt = db.execute("INSERT OR IGNORE INTO fordon (regnr, land) VALUES (?,?)",
                          (regnr, land)).rowcount == 1
        fid = db.execute("SELECT id FROM fordon WHERE regnr=? AND land=?",
                         (regnr, land)).fetchone()[0]
        for falt in ("typ", "marke_modell", "dhl_bolag", "agartyp", "agare", "kalla"):
            if v[falt] and v[falt] not in ("okänd", "okänt"):
                db.execute(f"UPDATE fordon SET {falt}=? WHERE id=?", (v[falt], fid))
        if logga:
            db.execute("UPDATE fordon SET logga_bekraftad=? WHERE id=?",
                       (int(logga in ("1", "ja")), fid))
        ny_obs = False
        if v["datum"]:
            ny_obs = db.execute(
                "INSERT OR IGNORE INTO observationer (fordon_id,datum,ort,anteckning)"
                " VALUES (?,?,?,?)", (fid, v["datum"], v["ort"], v["anteckning"])).rowcount == 1
    return regnr, nytt, ny_obs


def importera(db, fil):
    ok = nya = 0
    fel = []
    with open(fil, encoding="utf-8-sig", newline="") as f:
        forsta = f.readline()
        f.seek(0)
        las = csv.DictReader(f, delimiter=";" if ";" in forsta else ",")
        if "regnr" not in (las.fieldnames or []):
            raise ValueError("CSV-filen saknar kolumnen regnr")
        for rad in las:
            try:
                nya += spara(db, rad)[1]
                ok += 1
            except ValueError as e:
                fel.append(f"rad {las.line_num}: {e}")
    return ok, nya, fel


def exportera(db, fil):
    rader = db.execute(f"""SELECT {','.join(FALT)} FROM fordon f
        LEFT JOIN observationer o ON o.fordon_id=f.id ORDER BY regnr, datum""").fetchall()
    with open(fil, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(FALT)
        w.writerows(rader)
    return len(rader)


CSS = """body{font:17px system-ui;max-width:640px;margin:auto;padding:16px;color:#222;background:#fff}
label{display:block;margin:12px 0}input:not([type=checkbox]),select{display:block;width:100%;
box-sizing:border-box;font-size:17px;padding:10px;margin-top:4px}button{font-size:18px;padding:12px;
width:100%;background:#d40511;color:#fff;border:0;border-radius:6px}.r{text-transform:uppercase}
.m{padding:10px;background:#fff3bf}table{width:100%;border-collapse:collapse}
table{font-size:13px}td,th{text-align:left;padding:7px 3px;border-bottom:1px solid #ddd}"""


def sida(db, sok="", medd=""):
    e = html.escape
    val = lambda namn, alla: (f'<select name="{namn}">'
                              + "".join(f"<option>{e(x)}</option>" for x in alla) + "</select>")
    antal = db.execute("SELECT count(*) FROM fordon").fetchone()[0]
    s = re.sub(r"[\s-]", "", sok).upper()
    rader = db.execute("""SELECT f.*, count(o.id) n, max(o.datum) senast FROM fordon f
        LEFT JOIN observationer o ON o.fordon_id=f.id WHERE instr(f.regnr, ?) > 0 OR ?=''
        GROUP BY f.id ORDER BY senast DESC, f.id DESC LIMIT 100""", (s, s)).fetchall()
    tab = "".join(f"<tr><td><b>{e(r['regnr'])}</b> {e(r['land'])}<td>{e(r['typ'])}"
                  f"<td>{e(r['agartyp'])}<td>{r['n']}<td>{e(r['senast'] or '–')}" for r in rader)
    return f"""<!doctype html><html lang="sv"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>DHL-bilar</title>
<style>{CSS}</style><h1>DHL-bilar</h1>{f'<p class="m" role="status">{e(medd)}</p>' if medd else ''}
<form method="post"><label>Registreringsnummer<input class="r" name="regnr" required autofocus
autocomplete="off" autocapitalize="characters"></label>
<label>Datum<input type="date" name="datum" value="{date.today()}" required></label>
<label>Ort<input name="ort"></label>
<label><input type="checkbox" name="logga_bekraftad" value="1" checked> Jag såg DHL-loggan</label>
<details><summary>Fler uppgifter</summary>
<label>Landskod (S, D, PL …)<input name="land" value="S" maxlength="3"></label>
<label>Fordonstyp{val("typ", TYPER)}</label>
<label>Märke/modell<input name="marke_modell"></label>
<label>DHL-bolag{val("dhl_bolag", BOLAG)}</label>
<label>Ägartyp{val("agartyp", AGARTYPER)}</label>
<label>Ägarföretag (inte privatpersoner)<input name="agare"></label>
<label>Anteckning (inga personuppgifter)<input name="anteckning"></label></details>
<p><button>Spara</button></p></form><h2>{antal} fordon</h2>
<form><label>Sök nummer<input class="r" name="sok" value="{e(sok)}"></label></form>
<table><tr><th>Nummer<th>Typ<th>Ägartyp<th>Obs.<th>Senast</tr>{tab}</table></html>"""


def webb(lan, port):
    # Den hemliga adressen hindrar andra på nätverket från att läsa eller ändra.
    vag = "/" + secrets.token_urlsafe(9)

    class H(BaseHTTPRequestHandler):
        def svara(self, kod, text):
            data = text.encode()
            self.send_response(kod)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(data)

        def hantera(self, post):
            u = urlsplit(self.path)
            if u.path != vag:
                return self.svara(404, "Fel adress")
            medd, kod = "", 200
            with closing(anslut()) as db:
                if post:
                    langd = int(self.headers.get("Content-Length") or 0)
                    if not 0 <= langd <= 20000:
                        return self.svara(413, "För mycket data")
                    q = parse_qs(self.rfile.read(langd).decode("utf-8", "replace"))
                    try:
                        nr, nytt, obs = spara(db, {k: x[0] for k, x in q.items()})
                        medd = (f"{nr} sparad som nytt fordon." if nytt else
                                f"{nr} fanns redan. " + ("Ny observation sparad." if obs else
                                "Observationen fanns också redan."))
                    except ValueError as fel:
                        medd, kod = f"Inte sparat: {fel}", 400
                sok = parse_qs(u.query).get("sok", [""])[0]
                self.svara(kod, sida(db, sok, medd))

        def do_GET(self):
            self.hantera(False)

        def do_POST(self):
            self.hantera(True)

        def log_message(self, *a):
            pass

    server = HTTPServer(("0.0.0.0" if lan else "127.0.0.1", port), H)
    print(f"På den här datorn: http://127.0.0.1:{server.server_port}{vag}")
    if lan:
        with closing(socket.socket(socket.AF_INET, socket.SOCK_DGRAM)) as s:
            try:
                s.connect(("192.0.2.1", 9))  # skickar inget, visar bara lokal IP
                print(f"I mobilen:         http://{s.getsockname()[0]}:{server.server_port}{vag}")
            except OSError:
                print("Hittade inte datorns nätverksadress.")
    print("Avsluta med Ctrl+C.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="kommando", required=True)
    w = sub.add_parser("webb")
    w.add_argument("--lan", action="store_true")
    w.add_argument("--port", type=int, default=8000)
    for k in ("import", "export"):
        sub.add_parser(k).add_argument("fil")
    a = p.parse_args()
    if a.kommando == "webb":
        return webb(a.lan, a.port)
    with closing(anslut()) as db:
        try:
            if a.kommando == "export":
                print(f"{exportera(db, a.fil)} rader exporterade.")
            else:
                ok, nya, fel = importera(db, a.fil)
                print(f"{ok} rader inlästa, {nya} nya fordon, {len(fel)} fel.")
                print("\n".join(fel), end="\n" if fel else "")
                return 1 if fel else 0
        except (OSError, ValueError) as e:
            sys.exit(f"Fel: {e}")


if __name__ == "__main__":
    sys.exit(main())
