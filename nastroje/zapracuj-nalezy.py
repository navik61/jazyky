#!/usr/bin/env python3
"""
zapracuj-nalezy.py — zapíše nálezy z kontrola/nalezy.tsv do slovnik/ a fraze/*-en.tsv.

  nastroje/zapracuj-nalezy.py --nanecisto   # jen spočítá
  nastroje/zapracuj-nalezy.py               # zapíše; neprovedené do kontrola/nezapracovano.tsv

Slovník se upravuje jako první (i z nálezů `words.<jazyk>` u vzorových vět). Text se nahradí, jen
když v datech přesně sedí puvodne (celé, nebo právě jeden výskyt). Ostatní části (slovosled,
přehledy, rozhraní) skript neupravuje.
"""
import argparse
import collections
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NALEZY = ROOT / "kontrola" / "nalezy.tsv"
ZBYTEK = ROOT / "kontrola" / "nezapracovano.tsv"
JAZYKY = ["cs", "de", "en", "it", "fr", "es", "ru", "hi", "ko"]
CLENY = r"^(to|the|a|an|der|die|das|il|lo|la|le|les|el|los|las|un|une|una) |^l'"


class Tabulka:
    def __init__(self, cesta):
        self.cesta = cesta
        self.radky = [r.split("\t") for r in cesta.read_text(encoding="utf-8").split("\n")]
        self.hlava = self.radky[0]
        self.id = {r[0]: r for r in self.radky[1:]}
        self.zmena = False

    def uloz(self):
        if self.zmena:
            self.cesta.write_text("\n".join("\t".join(r) for r in self.radky), encoding="utf-8")


def obsahuje(veta, slovo):
    """Hrubě: aspoň jedna varianta slova (podle kmenů) je ve větě."""
    veta = veta.lower()
    holé = re.sub(r"\(.*?\)", "", slovo.lower())
    for varianta in re.split(r"[,/;]", holé):
        casti = re.sub(CLENY, "", varianta.strip()).split()
        if casti and all((c if len(c) <= 4 else c[:max(4, len(c) - 2)]) in veta for c in casti):
            return True
    return False


def nova_hodnota(ted, puvodne, navrh):
    """(nový text, None), nebo (None, důvod neprovedení)."""
    if not navrh:
        return None, "bez návrhu"
    if ted == puvodne:
        return navrh, None
    if not puvodne or ted.count(puvodne) != 1:
        return None, "původní text nesedí"
    if len(navrh) > 0.7 * len(ted) and len(puvodne) < 0.5 * len(ted):
        return None, "úryvek nahrazovaný celou větou"
    return ted.replace(puvodne, navrh), None


def podezrele(jazyk, ted, novy, veta):
    if jazyk == "hi" and re.search("[A-Za-z]{2}", novy) and not re.search("[A-Za-z]{2}", ted):
        return "latinka v hindštině"
    if jazyk == "ru" and re.search("[a-z][а-я]|[а-я][a-z]", novy, re.I):
        return "smíšená abeceda"
    if veta and not 0.55 <= len(novy) / max(len(ted), 1) <= 1.8:
        return "délka se hodně liší"
    return None


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--nanecisto", action="store_true")
    args = p.parse_args()

    nalezy = [r.split("\t") for r in NALEZY.read_text(encoding="utf-8").splitlines()[1:]]
    nalezy = [(x + [""] * 7)[:7] for x in nalezy]
    tabulky, zbytek, pocty = {}, [], collections.Counter()
    zmenena_slova = {}                                  # (sada, id, jazyk) → nové slovo

    def tab(cesta):
        if cesta not in tabulky:
            tabulky[cesta] = Tabulka(ROOT / cesta)
        return tabulky[cesta]

    def neprovest(x, duvod):
        zbytek.append([duvod] + x)
        pocty[duvod] += 1

    def zapis(x, t, ident, jazyk, veta):
        radek = t.id.get(ident)
        if radek is None or jazyk not in t.hlava:
            return neprovest(x, "neznámé id nebo sloupec")
        i = t.hlava.index(jazyk)
        novy, duvod = nova_hodnota(radek[i], x[4], x[5])
        duvod = duvod or podezrele(jazyk, radek[i], novy, veta)
        if duvod:
            return neprovest(x, duvod)
        radek[i] = novy
        t.zmena = True
        pocty["věty" if veta else "slovník"] += 1
        return novy

    def jazyk_slova(x):
        m = re.fullmatch(r"words[. ](\w\w)|(\w\w) \(?words\)?", x[2])
        return (m.group(1) or m.group(2)) if m else None

    # 1. slovník: nejdřív jeho vlastní nálezy, pak words.* z vět (ty nepřepisují už opravené)
    for x in nalezy:
        if x[0].startswith("slovnik/"):
            sada = Path(x[0]).stem
            if novy := zapis(x, tab(x[0]), x[1], x[2], False):
                zmenena_slova[sada, x[1], x[2]] = (x[4], novy)
    for x in nalezy:
        if x[0].startswith("fraze/") and (j := jazyk_slova(x)):
            sada = Path(x[0]).stem.rsplit("-", 1)[0]
            if (sada, x[1], j) in zmenena_slova:
                pocty["slovník už opraven"] += 1
            elif novy := zapis(x, tab(f"slovnik/{sada}.tsv"), x[1], j, False):
                zmenena_slova[sada, x[1], j] = (x[4], novy)

    # 2. věty; návrh postavený na starém slově (jiný než opravené) se neprovádí
    for x in nalezy:
        if x[0].startswith("fraze/") and not jazyk_slova(x):
            sada = Path(x[0]).stem.rsplit("-", 1)[0]
            zmena = zmenena_slova.get((sada, x[1], x[2]))
            if zmena and x[5] and obsahuje(x[5], zmena[0]) and not obsahuje(x[5], zmena[1]):
                neprovest(x, "ke slovu přišla oprava slovníku")
                continue
            zapis(x, tab(x[0]), x[1], x[2], True)

    if not args.nanecisto:
        for t in tabulky.values():
            t.uloz()
        hlava = ["proc", "soubor", "id", "pole", "zavaznost", "puvodne", "navrh", "duvod"]
        ZBYTEK.write_text("".join("\t".join(r) + "\n" for r in [hlava] + zbytek), encoding="utf-8")
    for k, v in pocty.most_common():
        print(f"{v:>6}  {k}")


if __name__ == "__main__":
    main()
