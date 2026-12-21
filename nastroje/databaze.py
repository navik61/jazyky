#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["anthropic"]
# ///
"""Vygeneruje z TSV databázi SQLite jen na dotazování (databaze/jazyky.db).

Zdrojem jsou TSV; databáze se při každém spuštění vytvoří celá znovu a změny
v ní se nikam nepřenášejí.

  nastroje/databaze.py                    # vytvoří databázi a vypíše přehled
  nastroje/databaze.py "SELECT …"         # vytvoří a spustí dotaz
"""
import importlib.util
import sqlite3
import sys
from pathlib import Path

zde = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("kontrola", zde / "kontrola.py")
k = importlib.util.module_from_spec(spec)
spec.loader.exec_module(k)
KOREN = k.ADRESAR
DB = KOREN / "databaze" / "jazyky.db"

SCHEMA = """
CREATE TABLE slova (sada TEXT, id TEXT, jazyk TEXT, text TEXT, PRIMARY KEY (id, jazyk));
CREATE TABLE vety (sada TEXT, id TEXT, jazyk TEXT, text TEXT, PRIMARY KEY (id, jazyk));
CREATE TABLE slovosled (soubor TEXT, zdroj TEXT, cil TEXT, id TEXT, tvar TEXT,
                        veta_zdroj TEXT, veta_cil TEXT, doslovne TEXT);
-- 1 = současné znění prošlo kontrolou (Opus: celý řádek; qwen: dvojice cs–jazyk)
CREATE TABLE kontrola (id TEXT, jazyk TEXT, opus INTEGER, qwen INTEGER, PRIMARY KEY (id, jazyk));
CREATE TABLE nalezy (soubor TEXT, id TEXT, jazyk TEXT, veta1 TEXT, veta2 TEXT, nalez TEXT);

CREATE VIEW prehled AS
  SELECT v.sada, v.id, v.jazyk, cs.text AS cs, v.text, s.text AS slovo, c.opus, c.qwen
  FROM vety v
  JOIN vety cs ON cs.id = v.id AND cs.jazyk = 'cs'
  LEFT JOIN slova s ON s.id = v.id AND s.jazyk = v.jazyk
  LEFT JOIN kontrola c ON c.id = v.id AND c.jazyk = v.jazyk;
CREATE VIEW nezkontrolovane AS
  SELECT * FROM prehled WHERE jazyk <> 'cs' AND opus = 0;
CREATE VIEW duplicity AS
  SELECT s.sada, s.jazyk, cs.text AS cs, s.text, group_concat(s.id) AS id
  FROM slova s JOIN slova cs ON cs.id = s.id AND cs.jazyk = 'cs'
  WHERE s.jazyk <> 'cs' AND s.text <> ''
  GROUP BY s.sada, s.jazyk, cs.text, s.text HAVING count(*) > 1;
CREATE VIEW bez_vety AS
  SELECT sada, id, text AS cs FROM slova
  WHERE jazyk = 'cs' AND id NOT IN (SELECT id FROM vety WHERE jazyk = 'cs' AND text <> '');
"""


def tsv(cesta):
    radky = [r.split("\t") for r in cesta.read_text(encoding="utf-8").splitlines() if r]
    return radky[0], radky[1:]


def vytvor():
    DB.parent.mkdir(exist_ok=True)
    DB.unlink(missing_ok=True)
    db = sqlite3.connect(DB)
    db.executescript(SCHEMA)
    jazyky = k.gen.JAZYKY
    for tabulka, slozka, koncovka in (("slova", "slovnik", ""), ("vety", "fraze", "-en")):
        for sada in ("obecne", "golf"):
            hlava, radky = tsv(KOREN / slozka / f"{sada}{koncovka}.tsv")
            db.executemany(f"INSERT INTO {tabulka} VALUES (?,?,?,?)",
                           [(sada, r[0], j, v) for r in radky for j, v in zip(hlava, r) if j in jazyky])

    for soubor in sorted((KOREN / "slovosled").glob("*.tsv")):
        cil, zdroj = soubor.stem.split("-")
        _, radky = tsv(soubor)
        db.executemany("INSERT INTO slovosled VALUES (?,?,?,?,?,?,?,?)",
                       [(soubor.name, zdroj, cil, *(r + [""] * 5)[:5]) for r in radky])

    hotove = {}
    for jmeno in ("hotovo.txt", "hotovo-qwen.txt"):
        cesta = k.VYSTUP / jmeno
        hotove[jmeno] = set(cesta.read_text().split()) if cesta.exists() else set()
    stav = []
    for soubor, ident, text in k.polozky("fraze", 100):
        h = k.otisk(soubor, text)
        for j in jazyky:
            if j != "cs":
                klic = h if j == "en" else f"{h}:{j}"
                stav.append((ident, j, h in hotove["hotovo.txt"], klic in hotove["hotovo-qwen.txt"]))
    db.executemany("INSERT INTO kontrola VALUES (?,?,?,?)", stav)

    cesta = k.VYSTUP / "nalezy-qwen.tsv"
    if cesta.exists():
        for r in cesta.read_text(encoding="utf-8").splitlines()[1:]:
            p = r.split("\t")
            if len(p) in (5, 6):
                jazyk = p[5] if len(p) == 6 else "en" if p[0].startswith("fraze") else Path(p[0]).stem.split("-")[0]
                db.execute("INSERT INTO nalezy VALUES (?,?,?,?,?,?)", (p[0], p[1], jazyk, p[2], p[3], p[4]))
    db.commit()
    db.close()


if __name__ == "__main__":
    vytvor()
    db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    if len(sys.argv) > 1:
        try:
            kurzor = db.execute(sys.argv[1])
        except sqlite3.Error as chyba:
            sys.exit(f"Chyba dotazu: {chyba}")
        print("\t".join(s[0] for s in kurzor.description or []))
        for radek in kurzor:
            print("\t".join("" if x is None else str(x) for x in radek))
    else:
        for t in ("slova", "vety", "slovosled", "kontrola", "nalezy", "nezkontrolovane", "duplicity", "bez_vety"):
            print(f"{t:16} {db.execute(f'SELECT count(*) FROM {t}').fetchone()[0]:>7}")
        print(f"→ {DB.relative_to(KOREN)}")
