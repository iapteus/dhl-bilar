import json, tempfile, unittest
from contextlib import closing
from pathlib import Path

import auto, dhl


def arende(nr, text, roll="OWNER"):
    return {"number": nr, "body": text, "author_association": roll,
            "created_at": "2026-12-29T23:30:00Z"}


class Test(unittest.TestCase):
    def test_hela_flodet(self):
        with tempfile.TemporaryDirectory() as t:
            rot = Path(t)
            (rot / "import").mkdir()
            (rot / "import" / "a.csv").write_text("regnr;typ\nTST001;lastbil\nFEL;\n", encoding="utf-8")
            text = ("### Registreringsnummer\r\n\r\ntst 002\r\nTST001\r\nQQQ1\r\n\r\n### Ort\r\n\r\nUmeå\r\n\r\n"
                    "### Datum\r\n\r\n_No response_\r\n\r\n### Fordonstyp\r\n\r\nokänd")
            alla = [arende(1, text), arende(2, text.replace("002", "003"), "NONE"), arende(3, "Hej"),
                    arende(4, None)]
            fil = rot / "in.jsonl"
            fil.write_text("\n".join(map(json.dumps, alla)), encoding="utf-8")
            for _ in range(2):  # omkörning får inte skapa dubbletter
                auto.kor(fil, rot / "svar", rot)
            self.assertEqual([p.name for p in (rot / "svar").iterdir()], ["1.md"])
            self.assertIn("Inte sparat", (rot / "svar" / "1.md").read_text(encoding="utf-8"))
            self.assertFalse((rot / "import" / "a.csv").exists())
            self.assertIn("rad 3", (rot / "import" / "a.fel.txt").read_text(encoding="utf-8"))
            with closing(dhl.anslut(rot / "dhl.db")) as db:
                self.assertEqual([tuple(r) for r in db.execute(
                    "SELECT regnr, typ, datum, ort FROM fordon JOIN observationer ON fordon_id=fordon.id"
                    " ORDER BY regnr")],
                    [("TST001", "lastbil", "2026-12-30", "Umeå"), ("TST002", "okänd", "2026-12-30", "Umeå")])
            self.assertIn("2 fordon", (rot / "OVERSIKT.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
