#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["anthropic"]
# ///
"""
kontrola.py — kontrola hotového obsahu modelem Claude (výchozí Opus), přes Batch API.

Data se NEMĚNÍ: nálezy se přidávají do kontrola/nalezy.tsv k ručnímu posouzení.

  nastroje/kontrola.py --nanecisto         # plán a odhad ceny (nic neodešle)
  nastroje/kontrola.py                     # slovosled, přehledy, slovník, rozhraní, 2 % vět
  nastroje/kontrola.py --vzorek 100        # totéž + všechny vzorové věty
  nastroje/kontrola.py --cast slovosled    # jen vybrané části
  nastroje/kontrola.py --limit 2           # zkouška: nejvýš 2 dotazy na část

Zkontrolované (a od té doby nezměněné) položky se podruhé neposílají, takže po vzorku stojí
plná kontrola jen zbytek. Ctrl+C dávku nezruší, další spuštění stáhne výsledky.
"""

import argparse
import hashlib
import importlib.util
import json
import re
import sys
import time
from pathlib import Path

ADRESAR = Path(__file__).resolve().parent.parent
VYSTUP = ADRESAR / "kontrola"
NALEZY = VYSTUP / "nalezy.tsv"
HOTOVO = VYSTUP / "hotovo.txt"
STAV = VYSTUP / ".davka.json"

spec = importlib.util.spec_from_file_location("gen", ADRESAR / "generuj-claude.py")
assert spec and spec.loader
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)
N = gen.NAZEV

CASTI = ["slovosled", "prehledy", "slovnik", "rozhrani", "fraze"]
ZNAKU_NA_DOTAZ = {"slovosled": 4000, "prehledy": 12000, "slovnik": 6000, "rozhrani": 8000, "fraze": 10000}
# Odhad výstupu (vč. uvažování) jako podíl vstupu; po doběhnutí skript vypíše skutečnost.
PODIL_VYSTUPU = 0.3

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["nalezy"], "properties": {
    "nalezy": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["id", "pole", "puvodne", "navrh", "duvod", "zavaznost"],
        "properties": {
            "id": {"type": "string"}, "pole": {"type": "string"}, "puvodne": {"type": "string"},
            "navrh": {"type": "string"}, "duvod": {"type": "string"},
            "zavaznost": {"type": "string", "enum": ["chyba", "drobnost"]}}}}}}

SPOLECNE = (
    "You are proofreading the content of a language-learning app. Report only real problems that "
    "would mislead a learner: wrong meaning, wrong grammar, spelling or diacritics, unnatural "
    "phrasing a native speaker would not use, a false grammar explanation, text in the wrong language. "
    "Do NOT report style preferences or equally good alternatives. If everything is correct, return an "
    "empty list. For each finding: id = the entry id, pole = the field or language code, puvodne = the "
    "exact wrong text, navrh = the corrected text, duvod = a short explanation IN CZECH, zavaznost = "
    "'chyba' (wrong) or 'drobnost' (minor).\n\n"
)


def pokyn(cast: str, soubor: Path) -> str:
    jmeno = soubor.stem
    if cast == "slovosled":
        cil, zdroj = jmeno.split("-", 1)
        return (
            f"Sentence flashcards: {N[zdroj]} speakers learning {N[cil]}. Columns: id | tvar (grammar "
            f"label, must be written in {N[zdroj]} and match the sentence; names of {N[cil]} forms may stay) | "
            f"{zdroj} (source sentence) | {cil} (target sentence) | doslovne (literal gloss in {N[zdroj]} "
            f"following the {N[cil]} word order).\n"
            "Gloss conventions that are intentional, do not report them: tags after a dot (.acc .dat .pf "
            ".m .f .pl .fut ...), words joined by '-' for one target word, brackets for words without a "
            "counterpart, Russian glosses of articles with тот/те plus a gender tag.\n")
    if cast == "prehledy":
        casti = jmeno.split("-")
        zdroj, cil = casti if len(casti) == 2 else ("cs", jmeno)
        return (f"A chapter of a {N[cil]} grammar overview written in {N[zdroj]} for {N[zdroj]} speakers. "
                "Check the rules, examples, their translations and the language of the explanation. "
                "In the field 'pole' give the line or table cell concerned.\n")
    if cast == "slovnik":
        return ("A multilingual vocabulary list; the Czech column (cs) defines the meaning. Check every "
                "other column for wrong meaning, article/gender, spelling; Hindi must be in Devanagari.\n")
    if cast == "rozhrani":
        return ("User-interface texts of the app"
                + (f" in {N[jmeno]} (key, Czech original, translation)." if jmeno in N else
                   ". The file name or the keys show the language of each text.")
                + " Keep placeholders, markup and key names unchanged.\n")
    return (
        "Example sentences for vocabulary words. Each entry has the dictionary word in every language "
        "('words') and one sentence in the same languages; the original is the English sentence (en), the "
        "others are its translations. The SAME sentence is shown to learners of every one of these "
        "languages, so for each language check that the sentence is correct, natural (not a word-for-word "
        "calque of English), matches the English one AND contains that language's dictionary word in the "
        "given sense (any inflected form, conjugation or separated verb counts, including irregular forms "
        "such as andare -> andiamo). A subject pronoun that the language naturally drops (e.g. Italian, "
        "Spanish, Czech, Russian, Hindi) is NOT a missing word when the verb form expresses it: keep the "
        "sentence and do not add the pronoun. If the word is missing or "
        "replaced by a synonym, report it (zavaznost 'chyba') and give in 'navrh' the whole corrected "
        "sentence using the word; 'pole' = language code, 'puvodne' = the whole current sentence. If the "
        "word cannot be used naturally at all, say so in 'duvod' and leave 'navrh' empty.\n")


def otisk(soubor: Path, text: str) -> str:
    return hashlib.sha1(f"{soubor.relative_to(ADRESAR)}\n{text}".encode()).hexdigest()[:16]


def ve_vzorku(soubor: Path, ident: str, procent: float) -> bool:
    """Stálý náhodný výběr: stejný řádek je ve vzorku při každém spuštění."""
    h = hashlib.sha1(f"{soubor.name}:{ident}".encode()).digest()
    return int.from_bytes(h[:4], "big") / 2**32 < procent / 100


def radky_tsv(soubor: Path) -> list[tuple[str, str]]:
    """[(id, text položky pro model)]"""
    radky = soubor.read_text(encoding="utf-8").splitlines()
    hlava = radky[0].split("\t")
    return [(r.split("\t", 1)[0],
             " | ".join(f"{h}: {v}" for h, v in zip(hlava, r.split("\t")) if v)) for r in radky[1:] if r]


def polozky(cast: str, procent: float) -> list[tuple[Path, str, str]]:
    """[(soubor, id, text)] celé části, bez ohledu na to, co už je zkontrolováno."""
    vysledek = []
    if cast == "slovosled":
        for s in sorted((ADRESAR / "slovosled").glob("*.tsv")):
            vysledek += [(s, i, t) for i, t in radky_tsv(s)]
    elif cast == "slovnik":
        for s in sorted((ADRESAR / "slovnik").glob("*.tsv")):
            vysledek += [(s, i, t) for i, t in radky_tsv(s)]
    elif cast == "fraze":
        # jen anglická sada: ostatní sady aplikace ani web nepoužívají
        for s in sorted((ADRESAR / "fraze").glob("*-en.tsv")):
            sada = s.stem.rsplit("-", 1)[0]
            slova = {z["id"]: z for z in gen.nacti(ADRESAR / "slovnik" / f"{sada}.tsv")}
            for i, t in radky_tsv(s):
                if ve_vzorku(s, i, procent):
                    w = slova.get(i, {})
                    slova_ = "; ".join(f"{j}={w[j]}" for j in gen.JAZYKY if w.get(j))
                    vysledek.append((s, i, f"words: {slova_} | {t}"))
    elif cast == "prehledy":
        for s in sorted((ADRESAR / "prehledy").glob("*.md")):
            kapitoly = re.split(r"(?m)^(?=## )", s.read_text(encoding="utf-8"))
            vysledek += [(s, f"kap{n}", k.strip()) for n, k in enumerate(kapitoly) if k.strip()]
    else:
        cs = dict(r.split("\t", 1) for r in (ADRESAR / "locale" / "cs.tsv").read_text(
            encoding="utf-8").splitlines() if "\t" in r and not r.startswith("#"))
        for s in sorted((ADRESAR / "locale").glob("*.tsv")):
            for r in s.read_text(encoding="utf-8").splitlines():
                if "\t" in r and not r.startswith("#"):
                    klic, text = r.split("\t", 1)
                    vzor = f"cs: {cs.get(klic, '')} | " if s.stem != "cs" else ""
                    vysledek.append((s, klic, f"{klic} | {vzor}{s.stem}: {text}"))
        for s in sorted(ADRESAR.glob("intro*.txt")) + [ADRESAR / "web" / "i18n.js"]:
            vysledek.append((s, s.name, s.read_text(encoding="utf-8")))
    return vysledek


def plan(args) -> list[tuple[str, str, str, list[tuple[str, str]]]]:
    """[(custom_id, soubor, zadání, [(id, otisk)])] jen pro dosud nezkontrolované."""
    hotove = set(HOTOVO.read_text().split()) if HOTOVO.exists() else set()
    ukoly = []
    for cast in args.cast:
        davky: list[tuple[Path, list]] = []
        znaku = 0
        for s, ident, text in polozky(cast, args.vzorek):
            h = otisk(s, text)
            if h in hotove:
                continue
            if not davky or davky[-1][0] != s or znaku + len(text) > ZNAKU_NA_DOTAZ[cast]:
                davky.append((s, []))
                znaku = 0
            davky[-1][1].append((ident, text, h))
            znaku += len(text)
        if args.limit:
            davky = davky[:args.limit]
        for n, (s, obsah) in enumerate(davky):
            cesta = str(s.relative_to(ADRESAR))
            vstup = "\n".join(f"[id {i}] {t}" for i, t, _ in obsah)
            zadani = f"{SPOLECNE}{pokyn(cast, s)}File: {cesta}\n\nEntries:\n{vstup}"
            ukoly.append((f"{cast}-{n:05d}", cesta, zadani, [(i, h) for i, _, h in obsah]))
    return ukoly


def odhad_tokenu(text: str) -> float:
    """Hrubý odhad z počtu znaků podle písma, s rezervou pro tokenizer Claude 4.7+."""
    ascii_ = sum(c < "\x80" for c in text)
    cyrilice = sum("Ѐ" <= c <= "ӿ" for c in text)
    devanagari = sum("ऀ" <= c <= "ॿ" for c in text)
    ostatni = len(text) - ascii_ - cyrilice - devanagari
    return 1.3 * (ascii_ / 3.5 + cyrilice / 2 + devanagari / 1.2 + ostatni / 1.5)


def vypis_plan(ukoly, args) -> None:
    vstup_cena, vystup_cena = gen.CENY_BATCH[args.model]
    celkem = 0.0
    print(f"Model {args.model}, effort {args.effort}, vzorové věty {args.vzorek:g} %")
    for cast in args.cast:
        u = [x for x in ukoly if x[0].startswith(cast + "-")]
        tok = sum(odhad_tokenu(x[2]) for x in u)
        cena = tok * (vstup_cena + PODIL_VYSTUPU * vystup_cena) / 1e6
        celkem += cena
        print(f"  {cast:<10} {sum(len(x[3]) for x in u):>6} položek  {len(u):>5} dotazů  ~{cena:.2f} USD")
    print(f"Celkem ~{celkem:.2f} USD (výstup odhadnut na {PODIL_VYSTUPU:.0%} vstupu; může být i dvakrát víc)")


def cisty(text: str) -> str:
    return " ".join(str(text).split())


def stahni(klient) -> None:
    stav = json.loads(STAV.read_text())
    while True:
        b = klient.messages.batches.retrieve(stav["batch_id"])
        print(f"  {time.strftime('%H:%M:%S')}  {b.processing_status}, zbývá {b.request_counts.processing}",
              flush=True)
        if b.processing_status == "ended":
            break
        time.sleep(60)
    radky, hotove = [], []
    tok_in = tok_out = chyby = 0
    for v in klient.messages.batches.results(stav["batch_id"]):
        if v.result.type != "succeeded":
            chyby += 1
            continue
        zprava = v.result.message
        tok_in += zprava.usage.input_tokens
        tok_out += zprava.usage.output_tokens
        try:
            if zprava.stop_reason != "end_turn":
                raise ValueError(zprava.stop_reason)
            nalezy = json.loads(next(x.text for x in zprava.content if x.type == "text"))["nalezy"]
            ukol = stav["mapa"][v.custom_id]
        except (ValueError, StopIteration, KeyError):
            chyby += 1
            continue
        hotove += [h for _, h in ukol["polozky"]]
        radky += ["\t".join(cisty(x) for x in [ukol["soubor"]] + [n[k] for k in
                  ("id", "pole", "zavaznost", "puvodne", "navrh", "duvod")]) for n in nalezy]
    if not NALEZY.exists():
        NALEZY.write_text("soubor\tid\tpole\tzavaznost\tpuvodne\tnavrh\tduvod\n", encoding="utf-8")
    with NALEZY.open("a", encoding="utf-8") as f:
        f.writelines(r + "\n" for r in radky)
    with HOTOVO.open("a") as f:
        f.writelines(h + "\n" for h in hotove)
    STAV.unlink()

    vstup_cena, vystup_cena = gen.CENY_BATCH.get(stav["model"], (0, 0))
    print(f"\n✓ Zkontrolováno {len(hotove)} položek, nálezů {len(radky)} → {NALEZY.relative_to(ADRESAR)}; "
          f"chybných dotazů {chyby} (pošle je další spuštění)")
    print(f"  Tokeny: vstup {tok_in:,}, výstup {tok_out:,} (vč. uvažování)"
          + (f", výstup/vstup {tok_out / tok_in:.0%}" if tok_in else ""))
    print(f"  Skutečná cena: {(tok_in * vstup_cena + tok_out * vystup_cena) / 1e6:.2f} USD")


def main() -> None:
    p = argparse.ArgumentParser(description="Kontrola obsahu modelem Claude (Batch API), data nemění")
    p.add_argument("--cast", nargs="+", default=CASTI, choices=CASTI)
    p.add_argument("--vzorek", type=float, default=2, help="kolik %% vzorových vět zkontrolovat (výchozí 2)")
    p.add_argument("--limit", type=int, default=0, help="max. dotazů na část (zkouška)")
    p.add_argument("--model", default="claude-opus-5-6", choices=list(gen.CENY_BATCH))
    p.add_argument("--effort", default="medium", choices=["low", "medium", "high"])
    p.add_argument("--nanecisto", action="store_true")
    args = p.parse_args()

    if STAV.exists() and not args.nanecisto:
        print("Navazuji na odeslanou dávku…")
        stahni(gen.klient())
        return
    ukoly = plan(args)
    if not ukoly:
        print("✓ Není co kontrolovat.")
        return
    vypis_plan(ukoly, args)
    if args.nanecisto:
        print("Nanečisto — nic se neodeslalo.")
        return
    if len(ukoly) > 100_000:
        sys.exit("Víc než 100 000 dotazů v jedné dávce — použij --cast / --vzorek.")
    if input("Odeslat? [a/N] ").strip().lower() not in ("a", "ano", "y", "yes"):
        print("Neodesláno.")
        return
    VYSTUP.mkdir(exist_ok=True)
    klient = gen.klient()
    davka = klient.messages.batches.create(requests=[
        gen.Request(custom_id=cid, params=gen.MessageCreateParamsNonStreaming(
            model=args.model, max_tokens=32000,
            output_config={"effort": args.effort, "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{"role": "user", "content": zadani}]))
        for cid, _, zadani, _ in ukoly])
    STAV.write_text(json.dumps({"batch_id": davka.id, "model": args.model,
                                "mapa": {cid: {"soubor": s, "polozky": pol} for cid, s, _, pol in ukoly}}))
    print(f"Odesláno: {davka.id}")
    stahni(klient)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nPřerušeno — odeslaná dávka běží dál, výsledky stáhne další spuštění.")
    except gen.anthropic.APIStatusError as e:
        sys.exit(f"API odmítlo požadavek: {e.message}")
