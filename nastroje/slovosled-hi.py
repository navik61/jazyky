#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["anthropic"]
# ///
"""
slovosled-hi.py — hindština v režimu slovosledu (jaz sl) z hotových vět, přes Batch API.

Nové věty se nevymýšlejí, jen se překládají:
  slovosled/<cíl>-hi.tsv  hindsky mluvící: cílová věta zůstává beze změny (z <cíl>-en.tsv,
                          pro angličtinu z en-cs.tsv), doplní se hindská věta,
                          hindský štítek tvaru a doslovný překlad do hindštiny
  slovosled/hi-<zdroj>.tsv  učení hindštiny: anglické věty z en-cs.tsv se přeloží do
                          hindštiny a do 7 mateřštin (+ štítek a doslovný překlad)

Párové věty p01–p08 se nepřebírají (platí jen pro svou dvojici jazyků).

  nastroje/slovosled-hi.py --nanecisto   # jen plán a odhad ceny
  nastroje/slovosled-hi.py --limit 4     # zkouška na 4 větách
  nastroje/slovosled-hi.py               # odeslat vše, co chybí
Ctrl+C dávku nezruší, další spuštění stáhne výsledky. Chybějící doplní další spuštění.
"""

import argparse
import importlib.util
import json
import re
import sys
import time
from pathlib import Path

ADRESAR = Path(__file__).resolve().parent.parent
SL = ADRESAR / "slovosled"
STAV = SL / ".claude-batch-hi.json"

spec = importlib.util.spec_from_file_location("gen", ADRESAR / "generuj-claude.py")
gen = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(gen)

CILE = ["cs", "de", "en", "es", "fr", "it", "ru"]       # zároveň mateřštiny u cíle hi
N = gen.NAZEV
DEVANAGARI = re.compile(r"[ऀ-ॿ]")

GLOSA = (
    "A literal gloss is a word-by-word rendering of the TARGET sentence, keeping the TARGET word "
    "order, written in the learner's language. Grammar tags are attached with a dot (.acc .dat .gen "
    ".ins .loc .pf .impf .m .f .n .pl .sg .subj .fut); several words standing for one target word are "
    "joined with '-' (never with a dot); words in the gloss that have no counterpart go in brackets."
)


def nacti(cesta: Path) -> list[list[str]]:
    if not cesta.exists():
        return []
    return [r.split("\t") for r in cesta.read_text(encoding="utf-8").splitlines()[1:]]


def sablona(cil: str) -> list[list[str]]:
    """Řádky bez párových p*: [id, tvar, zdrojová věta, cílová věta, glosa]."""
    soubor = SL / ("en-cs.tsv" if cil == "en" else f"{cil}-en.tsv")
    return [r for r in nacti(soubor) if not r[0].startswith("p")]


def schema(pole: list[str]) -> dict:
    return {"type": "object", "additionalProperties": False, "required": ["items"], "properties": {
        "items": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["id"] + pole,
            "properties": {k: {"type": "string"} for k in ["id"] + pole}}}}}


def zadani_pro_hindy(cil: str, radky: list[list[str]]) -> str:
    # u en je šablona en-cs: zdroj (česká věta) + cíl (anglická věta)
    vstup = "\n".join(
        f"{r[0]} | LABEL: {r[1]} | {N[cil]}: {r[3]} | MEANING ({'Czech' if cil == 'en' else 'English'}): {r[2]}"
        for r in radky)
    return (
        f"You prepare sentence flashcards for Hindi speakers learning {N[cil]}.\n"
        "For each entry return:\n"
        f"- veta: a natural Hindi translation of the {N[cil]} sentence (Devanagari, never romanized)\n"
        "- tvar: the grammar label rewritten in Hindi for a Hindi speaker; keep the names of "
        f"{N[cil]} forms and {N[cil]} example words as they are\n"
        "- glosa: literal gloss in Hindi. " + GLOSA + "\n\nEntries:\n" + vstup)


def zadani_hindstina(radky: list[list[str]]) -> str:
    vstup = "\n".join(f"{r[0]} | English: {r[3]}" for r in radky)
    jazyky = ", ".join(f"{k} = {N[k]}" for k in CILE)
    return (
        "You prepare sentence flashcards for learners of Hindi with seven different native languages "
        f"({jazyky}).\nFor each entry return:\n"
        "- hi: the sentence in natural standard Hindi (Devanagari, never romanized)\n"
        "and for every language code XX:\n"
        "- veta_XX: the same sentence in that language\n"
        "- tvar_XX: a short label, written in that language, naming the Hindi grammar point the Hindi "
        "sentence shows (e.g. ergative ने, postpositions, verb agreement, verb-final order)\n"
        "- glosa_XX: literal gloss of the HINDI sentence in that language. " + GLOSA
        + "\n\nEntries:\n" + vstup)


def prace(limit: int) -> list[tuple[str, str, list, dict]]:
    """(custom_id, druh, řádky šablony, schema) jen pro chybějící id."""
    ukoly = []
    for cil in CILE:
        hotove = {r[0] for r in nacti(SL / f"{cil}-hi.tsv")}
        chybi = [r for r in sablona(cil) if r[0] not in hotove]
        chybi = chybi[:limit] if limit else chybi
        for od in range(0, len(chybi), 10):
            ukoly.append((f"{cil}-hi-{od:04d}", cil, chybi[od:od + 10], schema(["veta", "tvar", "glosa"])))
    hotove = [{r[0] for r in nacti(SL / f"hi-{z}.tsv")} for z in CILE]
    chybi = [r for r in sablona("en") if not all(r[0] in h for h in hotove)]
    chybi = chybi[:limit] if limit else chybi
    pole = ["hi"] + [f"{p}_{z}" for z in CILE for p in ("veta", "tvar", "glosa")]
    for od in range(0, len(chybi), 5):
        ukoly.append((f"hi-{od:04d}", "hi", chybi[od:od + 5], schema(pole)))
    return ukoly


def zapis(cil: str, zdroj: str, nove: dict[str, list[str]]) -> int:
    """slovosled/<cíl>-<zdroj>.tsv: id, tvar, věta zdroj, věta cíl, doslovně."""
    cesta = SL / f"{cil}-{zdroj}.tsv"
    radky = {r[0]: r for r in nacti(cesta)}
    pridano = 0
    for id_, r in nove.items():
        if id_ not in radky and all(r):
            radky[id_] = r
            pridano += 1
    if radky:
        hlava = "\t".join(["id", "tvar", zdroj, cil, "doslovne"])
        cesta.write_text("\n".join([hlava] + ["\t".join(radky[k]) for k in sorted(radky)]) + "\n",
                         encoding="utf-8")
    return pridano


def zpracuj(cid: str, cil: str, odpovedi: list[dict]) -> int:
    c = lambda o, k: gen.cisty(o.get(k, ""))
    hindsky = lambda t: t if DEVANAGARI.search(t) else ""
    if cil != "hi":
        vzor = {r[0]: r for r in sablona(cil)}
        nove = {o["id"]: [o["id"], c(o, "tvar"), hindsky(c(o, "veta")), vzor[o["id"]][3],
                          hindsky(c(o, "glosa"))] for o in odpovedi if o.get("id") in vzor}
        return zapis(cil, "hi", nove)
    ids = {r[0] for r in sablona("en")}
    return sum(zapis("hi", z, {o["id"]: [o["id"], c(o, f"tvar_{z}"), c(o, f"veta_{z}"), hindsky(c(o, "hi")),
                                         c(o, f"glosa_{z}")] for o in odpovedi if o.get("id") in ids})
               for z in CILE)


def stahni(klient) -> None:
    stav = json.loads(STAV.read_text())
    while True:
        b = klient.messages.batches.retrieve(stav["batch_id"])
        print(f"  {time.strftime('%H:%M:%S')}  {b.processing_status}, zbývá {b.request_counts.processing}",
              flush=True)
        if b.processing_status == "ended":
            break
        time.sleep(60)
    pridano = chyby = 0
    for v in klient.messages.batches.results(stav["batch_id"]):
        try:
            if v.result.message.stop_reason != "end_turn":   # např. schema_enforcement_failed
                raise ValueError(v.result.message.stop_reason)
            text = next(x.text for x in v.result.message.content if x.type == "text")
            pridano += zpracuj(v.custom_id, stav["mapa"][v.custom_id], json.loads(text)["items"])
        except (AttributeError, StopIteration, KeyError, ValueError):
            chyby += 1
    STAV.unlink()
    print(f"✓ Přidáno {pridano} řádků, chybných dotazů {chyby}. Chybějící doplní další spuštění.")


def main() -> None:
    p = argparse.ArgumentParser(description="Hindské věty pro jaz sl z hotových vět")
    p.add_argument("--nanecisto", action="store_true")
    p.add_argument("--limit", type=int, default=0, help="max. vět na soubor (zkouška)")
    p.add_argument("--model", default="claude-sonnet-5-6", choices=list(gen.CENY_BATCH))
    p.add_argument("--effort", default="medium", choices=["low", "medium", "high"])
    args = p.parse_args()

    if STAV.exists() and not args.nanecisto:
        print("Navazuji na odeslanou dávku…")
        stahni(gen.klient())
        return
    ukoly = prace(args.limit)
    if not ukoly:
        print("✓ Nic nechybí.")
        return
    vet = sum(len(u[2]) for u in ukoly if u[1] != "hi")
    vet_hi = sum(len(u[2]) for u in ukoly if u[1] == "hi")
    vstup, vystup = gen.CENY_BATCH[args.model]
    cena = ((vet * 80 + vet_hi * 40 + len(ukoly) * 500) * vstup + (vet * 130 + vet_hi * 800) * vystup) / 1e6
    print(f"Pro hindsky mluvící: {vet} vět; učení hindštiny: {vet_hi} vět × 7 mateřštin; "
          f"{len(ukoly)} dotazů")
    print(f"Odhad ceny: ~{cena:.2f} USD (s uvažováním počítej až s dvojnásobkem)")
    if args.nanecisto:
        print("Nanečisto — nic se neodeslalo.")
        return
    if input("Odeslat? [a/N] ").strip().lower() not in ("a", "ano", "y", "yes"):
        print("Neodesláno.")
        return
    klient = gen.klient()
    davka = klient.messages.batches.create(requests=[
        gen.pozadavek(cid, zadani_hindstina(radky) if cil == "hi" else zadani_pro_hindy(cil, radky), sch, args)
        for cid, cil, radky, sch in ukoly])
    STAV.write_text(json.dumps({"batch_id": davka.id, "mapa": {u[0]: u[1] for u in ukoly}}))
    print(f"Odesláno: {davka.id}")
    stahni(klient)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nPřerušeno — odeslaná dávka běží dál, výsledky stáhne další spuštění.")
    except gen.anthropic.APIStatusError as e:
        sys.exit(f"API odmítlo požadavek: {e.message}")
