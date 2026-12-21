#!/usr/bin/env python3
"""Pokus: cs → význam → en, de. Kontext = předchozích 10 vět."""
import re
import sys
from dataclasses import dataclass

from slovnik import PODSTATNA, SLOVESA

OKNO = 10

JMENA = {}      # cs tvar → {(index, pád, číslo)}
for i, (_, cs, _, _) in enumerate(PODSTATNA):
    for tvar, (pad, cislo) in zip(cs.split(), [(p, c) for c in ("sg", "pl") for p in (1, 4, 7)]):
        JMENA.setdefault(tvar, set()).add((i, pad, cislo))

SLOVESNE = {}   # cs tvar → {(index, čas, číslo, rod)}
def _pridej(tvar, *rozbor):
    SLOVESNE.setdefault(tvar, set()).add(rozbor)
for i, (dokonave, cs, _, _) in enumerate(SLOVESA):
    sg, pl, kmen, inf = cs.split()
    cas = "bud" if dokonave else "prit"
    _pridej(sg, i, cas, "sg", None)
    _pridej(pl, i, cas, "pl", None)
    for koncovka, cislo, rody in (("l", "sg", ("ma", "mi")), ("la", "sg", ("f",)), ("lo", "sg", ("n",)),
                                  ("li", "pl", ("ma",)), ("ly", "pl", ("mi", "f")), ("la", "pl", ("n",))):
        for rod in rody:
            _pridej(kmen + koncovka, i, "min", cislo, rod)
    if not dokonave:
        _pridej("bude " + inf, i, "bud", "sg", None)
        _pridej("budou " + inf, i, "bud", "pl", None)


@dataclass
class Fraze:
    slovo: int
    cislo: str
    urcita: bool = False

    @property
    def rod(self):
        return PODSTATNA[self.slovo][0]


@dataclass
class Veta:
    sloveso: int
    cas: str
    cislo: str              # číslo podmětu
    podmet: Fraze = None
    rod: str = None         # rod nevyjádřeného podmětu
    predmet: Fraze = None
    s: Fraze = None


def vyber(kandidati, kontext, pozn, co):
    """Z možných (slovo, číslo) vybere podle poslední zmínky v kontextu."""
    if len(kandidati) == 1:
        return next(iter(kandidati))
    for f in reversed(kontext):
        if (f.slovo, f.cislo) in kandidati:
            pozn.append(f"{co}: číslo/význam podle dřívější zmínky")
            return f.slovo, f.cislo
    pozn.append(f"NEJISTÉ {co}: kontext nerozhodl, beru jednotné číslo")
    return sorted(kandidati, key=lambda k: k[1] != "sg")[0]


def rozbor(text, historie):
    slova = re.findall(r"\w+", text.lower())
    kontext = [f for v in historie[-OKNO:] for f in (v.podmet, v.predmet, v.s) if f]
    pozn = []
    misto, delka, rozbory = None, 1, None
    for j, w in enumerate(slova):
        if w in ("bude", "budou"):
            for k in range(j + 1, len(slova)):
                if f"{w} {slova[k]}" in SLOVESNE:
                    rozbory = SLOVESNE[f"{w} {slova[k]}"]
                    del slova[k]
                    misto = j
                    break
        elif w in SLOVESNE:
            misto, rozbory = j, SLOVESNE[w]
        if rozbory:
            break
    if not rozbory:
        raise ValueError("neznám sloveso")
    sloveso, cas = next(iter(rozbory))[:2]

    skupiny, s_predlozkou = [], False
    for j, w in enumerate(slova):
        if j == misto:
            continue
        if w in ("s", "se"):
            s_predlozkou = True
        elif w in JMENA:
            skupiny.append((j, JMENA[w], s_predlozkou))
            s_predlozkou = False
        else:
            raise ValueError(f"neznám slovo „{w}“")

    v = Veta(sloveso, cas, "sg")
    zbyvaji = []
    for j, moznosti, predl in skupiny:
        sedmy = {(i, c) for i, p, c in moznosti if p == 7}
        if sedmy and (predl or all(p == 7 for _, p, _ in moznosti)):
            v.s = Fraze(*vyber(sedmy, kontext, pozn, "7. pád"))
        else:
            zbyvaji.append((j, moznosti))

    cisla = {r[2] for r in rozbory}
    rody = {r[3] for r in rozbory if r[3]}

    def jako_podmet(m):
        return {(i, c) for i, p, c in m if p == 1 and c in cisla
                and (not rody or PODSTATNA[i][0] in {r[3] for r in rozbory if r[2] == c})}

    def jako_predmet(m):
        return {(i, c) for i, p, c in m if p == 4}

    podmet = predmet = None
    if len(zbyvaji) == 2:
        (_, a), (_, b) = zbyvaji
        ab = jako_podmet(a) and jako_predmet(b)
        ba = jako_podmet(b) and jako_predmet(a)
        if ab and ba:
            pozn.append("NEJISTÉ kdo koho: oba tvary dovolují obojí, beru první jako podmět")
        if ab:
            podmet, predmet = jako_podmet(a), jako_predmet(b)
        elif ba:
            podmet, predmet = jako_podmet(b), jako_predmet(a)
        else:
            raise ValueError("neumím určit podmět a předmět")
    elif len(zbyvaji) == 1:
        j, m = zbyvaji[0]
        p, o = jako_podmet(m), jako_predmet(m)
        if p and (not o or j < misto):
            podmet = p
            if o:
                pozn.append("NEJISTÉ: jméno může být i předmět, podle slovosledu beru podmět")
        elif o:
            predmet = o
        else:
            raise ValueError("tvar nesedí ke slovesu")
    elif zbyvaji:
        raise ValueError("moc jmen na tento typ věty")

    if predmet:
        v.predmet = Fraze(*vyber(predmet, kontext, pozn, "předmět"))
    if podmet:
        v.podmet = Fraze(*vyber(podmet, kontext, pozn, "podmět"))
        v.cislo = v.podmet.cislo
    else:
        # nevyjádřený podmět: rod a číslo ze slovesa, zbytek z kontextu
        shody = [f for h in reversed(historie[-OKNO:]) for f in [h.podmet] if f
                 and f.cislo in cisla and (not rody or f.rod in rody)]
        if shody:
            v.cislo, v.rod = shody[0].cislo, shody[0].rod
            if len({(f.slovo, f.cislo) for f in shody}) > 1:
                pozn.append("NEJISTÉ podmět: v kontextu je víc kandidátů, beru poslední")
            else:
                pozn.append("podmět doplněn z kontextu")
        else:
            v.cislo = "sg" if "sg" in cisla else "pl"
            moznosti = {r[3] for r in rozbory if r[2] == v.cislo}
            v.rod = "f" if moznosti == {"f"} else "n" if moznosti == {"n"} else "ma"
            pozn.append("NEJISTÉ podmět: v kontextu nic nesedí, odhad on/oni")

    zname = {f.slovo for f in kontext}
    for f in (v.podmet, v.predmet, v.s):
        if f:
            f.urcita = f.slovo in zname
    return v, pozn


def en_fraze(f):
    slovo = PODSTATNA[f.slovo][2].split()[f.cislo == "pl"]
    if f.urcita:
        return "the " + slovo
    if f.cislo == "pl":
        return slovo
    return ("an " if slovo[0] in "aeiou" else "a ") + slovo


def en(v):
    inf, treti, minuly = SLOVESA[v.sloveso][2].split()
    if v.podmet:
        kdo = en_fraze(v.podmet)
    else:
        kdo = "they" if v.cislo == "pl" else {"ma": "he", "f": "she"}.get(v.rod, "it")
    jednotne = v.cislo == "sg"
    sloveso = {"min": minuly, "bud": "will " + inf, "prit": treti if jednotne else inf}[v.cas]
    if inf == "have" and v.cas == "prit":
        sloveso = "has" if jednotne else "have"
    casti = [kdo, sloveso]
    if v.predmet:
        casti.append(en_fraze(v.predmet))
    if v.s:
        casti.append("with " + en_fraze(v.s))
    return veta(casti)


def de_fraze(f, pad):
    clen, sg, sg_nepr, pl, pl_dat = PODSTATNA[f.slovo][3].split()
    if f.cislo == "pl":
        slovo = pl_dat if pad == 3 else pl
        cl = ("den" if pad == 3 else "die") if f.urcita else ""
    else:
        slovo = sg if pad == 1 else sg_nepr
        k = ("der", "die", "das").index(clen)
        if f.urcita:
            cl = {1: ("der", "die", "das"), 4: ("den", "die", "das"), 3: ("dem", "der", "dem")}[pad][k]
        else:
            cl = {1: ("ein", "eine", "ein"), 4: ("einen", "eine", "ein"), 3: ("einem", "einer", "einem")}[pad][k]
    return f"{cl} {slovo}".strip()


def de(v):
    treti, mnozne, pricesti, inf = SLOVESA[v.sloveso][3].split()
    jednotne = v.cislo == "sg"
    if v.podmet:
        kdo = de_fraze(v.podmet, 1)
    elif not jednotne:
        kdo = "sie"
    else:
        # německé zájmeno se řídí rodem NĚMECKÉHO slova, bez předlohy odhad podle cs
        kdo = {"ma": "er", "f": "sie"}.get(v.rod, "es")
    stred = []
    predmet = de_fraze(v.predmet, 4) if v.predmet else None
    s = "mit " + de_fraze(v.s, 3) if v.s else None
    poradi = (predmet, s) if v.predmet and (v.predmet.urcita or v.cas == "prit") else (s, predmet)
    stred = [x for x in poradi if x]
    if v.cas == "prit":
        return veta([kdo, treti if jednotne else mnozne, *stred])
    if v.cas == "min":
        return veta([kdo, "hat" if jednotne else "haben", *stred, pricesti])
    return veta([kdo, "wird" if jednotne else "werden", *stred, inf])


def veta(casti):
    text = " ".join(casti)
    return text[0].upper() + text[1:] + "."


def preloz(text):
    """Vrací [(cs, en, de, poznámky)]."""
    historie, vystup = [], []
    for cs in filter(None, (x.strip() for x in re.split(r"[.!?]+", text))):
        try:
            v, pozn = rozbor(cs, historie)
        except ValueError as chyba:
            vystup.append((cs, None, None, [str(chyba)]))
            continue
        historie.append(v)
        vystup.append((cs, en(v), de(v), pozn))
    return vystup


if __name__ == "__main__":
    text = " ".join(sys.argv[1:]) or sys.stdin.read()
    for cs, a, b, pozn in preloz(text):
        print(f"cs  {cs}.")
        if a:
            print(f"en  {a}\nde  {b}")
        for p in pozn:
            print(f"    · {p}")
