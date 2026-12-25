#!/usr/bin/env python3
"""
preklad-ko-google.py — korejština slov a vět z češtiny přes neoficiální Google Translate.

  nastroje/preklad-ko-google.py               # vzorek 100 vět a jejich hesel
  nastroje/preklad-ko-google.py --vzorek 20   # menší vzorek
  nastroje/preklad-ko-google.py --vse         # všechno (~110 požadavků)
  nastroje/preklad-ko-google.py --vse --zapis # navíc doplní prázdné sloupce ko

Vzorek se vypíše do kontrola/vzorek-ko.tsv. Přeložené texty se ukládají do
nastroje/.preklad-ko-google/cache.json, další spuštění doplní jen chybějící.
Po chybě serveru (např. 429) skript skončí; stačí ho pustit později znovu.
"""

import argparse
import json
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ADRESAR = Path(__file__).resolve().parent.parent
CACHE = ADRESAR / "nastroje" / ".preklad-ko-google" / "cache.json"
VZOREK = ADRESAR / "kontrola" / "vzorek-ko.tsv"
URL = "https://translate.googleapis.com/translate_a/single?client=gtx&sl=cs&tl=ko&dt=t"
SADY = ("obecne", "golf")
HANGUL = re.compile("[가-힣]")
MAX_ZNAKU, MAX_RADKU = 3000, 50


def nacti(cesta: Path) -> list[dict]:
    hlava, *radky = [r.split("\t") for r in cesta.read_text(encoding="utf-8").split("\n") if r]
    return [dict(zip(hlava, r)) for r in radky]


def pozadavek(texty: list[str]) -> list[str]:
    data = urllib.parse.urlencode({"q": "\n".join(texty)}).encode()
    with urllib.request.urlopen(urllib.request.Request(URL, data=data), timeout=30) as odpoved:
        casti = json.load(odpoved)[0]
    return str("".join(c[0] for c in casti if c[0])).split("\n")


def davky(texty: list[str]):
    davka, znaku = [], 0
    for t in texty:
        if davka and (len(davka) >= MAX_RADKU or znaku + len(t) > MAX_ZNAKU):
            yield davka
            davka, znaku = [], 0
        davka.append(t)
        znaku += len(t)
    if davka:
        yield davka


def pauza() -> None:
    time.sleep(random.uniform(5, 10))


def preloz(davka: list[str], cache: dict) -> None:
    vysledek = pozadavek(davka)
    if len(vysledek) != len(davka):                   # řádky se slily → po polovinách
        if len(davka) == 1:
            vysledek = [" ".join(vysledek)]
        else:
            print(f"  nesedí počet řádků ({len(vysledek)}/{len(davka)}), dělím dávku")
            for cast in (davka[:len(davka) // 2], davka[len(davka) // 2:]):
                pauza()
                preloz(cast, cache)
            return
    cache.update({cs: ko.strip() for cs, ko in zip(davka, vysledek) if HANGUL.search(ko)})
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=0), encoding="utf-8")


def vyber(pocet: int | None) -> list[tuple[str, str, str, str]]:
    """(sada, id, heslo, věta); vzorek je napůl z obou sad a pořád stejný."""
    vysledek = []
    for sada in SADY:
        hesla = {p["id"]: p["cs"] for p in nacti(ADRESAR / "slovnik" / f"{sada}.tsv")}
        radky = [(sada, r["id"], hesla[r["id"]], r["cs"])
                 for r in nacti(ADRESAR / "fraze" / f"{sada}-en.tsv") if r["cs"] and r["id"] in hesla]
        if pocet:
            radky = sorted(random.Random(1).sample(radky, pocet // 2), key=lambda r: r[1])
        vysledek += radky
    return vysledek


def doplnit(cesta: Path, cache: dict) -> int:
    """Doplní prázdný sloupec ko podle češtiny ve stejném souboru."""
    radky = cesta.read_text(encoding="utf-8").split("\n")
    hlava = radky[0].split("\t")
    cs, ko = hlava.index("cs"), hlava.index("ko")
    n = 0
    for i, r in enumerate(radky[1:], 1):
        pole = r.split("\t")
        if r and not pole[ko] and pole[cs] in cache:
            pole[ko] = cache[pole[cs]]
            radky[i] = "\t".join(pole)
            n += 1
    cesta.write_text("\n".join(radky), encoding="utf-8")
    return n


def main() -> None:
    p = argparse.ArgumentParser(description="Korejština přes Google Translate")
    p.add_argument("--vzorek", type=int, default=100, help="počet vět (a jejich hesel)")
    p.add_argument("--vse", action="store_true")
    p.add_argument("--zapis", action="store_true", help="doplnit do slovnik/ a fraze/")
    args = p.parse_args()

    CACHE.parent.mkdir(exist_ok=True)
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    polozky = vyber(None if args.vse else args.vzorek)
    if args.vse:                                      # i hesla bez vzorové věty
        hesla = [p["cs"] for s in SADY for p in nacti(ADRESAR / "slovnik" / f"{s}.tsv")]
    else:
        hesla = [heslo for _s, _i, heslo, _v in polozky]
    chybi = [t for t in dict.fromkeys(hesla + [v for *_, v in polozky]) if t not in cache]
    vsechny = list(davky(chybi))
    print(f"K překladu {len(chybi)} textů v {len(vsechny)} požadavcích.")
    for i, davka in enumerate(vsechny, 1):
        if i > 1:
            pauza()
        try:
            preloz(davka, cache)
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            sys.exit(f"Server odmítl nebo neodpověděl ({e}). Hotové je uložené, zkus to později.")
        print(f"  {i}/{len(vsechny)}", flush=True)

    if not args.vse:
        VZOREK.parent.mkdir(exist_ok=True)
        VZOREK.write_text("sada\tid\theslo\theslo_ko\tveta\tveta_ko\n" + "".join(
            f"{s}\t{i}\t{h}\t{cache.get(h, '')}\t{v}\t{cache.get(v, '')}\n" for s, i, h, v in polozky),
            encoding="utf-8")
        print(f"Vzorek: {VZOREK.relative_to(ADRESAR)}")
    if args.zapis:
        for sada in SADY:
            for cesta in (ADRESAR / "slovnik" / f"{sada}.tsv", ADRESAR / "fraze" / f"{sada}-en.tsv"):
                print(f"  {cesta.relative_to(ADRESAR)}: doplněno {doplnit(cesta, cache)}")


if __name__ == "__main__":
    main()
