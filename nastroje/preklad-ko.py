#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["anthropic"]
# ///
"""
preklad-ko.py — korejština z hotových dat, přes Claude Batch API.

Věty se nevymýšlejí, jen se překládají z češtiny. Nové je jen to, co ještě v žádném
jazyce není: český přehled korejské gramatiky (prehledy/ko.md).

  nastroje/preklad-ko.py --nanecisto   # plán a odhad ceny
  nastroje/preklad-ko.py --vzorek      # po jednom dotazu od každého druhu (kontrola kvality)
  nastroje/preklad-ko.py               # vše, co chybí (dvě dávky: gramatika podle ko.md až druhá)

Každá odpověď se uloží do nastroje/.preklad-ko/<id>.json a výstupy se z nich skládají,
takže opakované spuštění doplní jen chybějící. Ctrl+C dávku nezruší.
"""

import argparse
import importlib.util
import json
import re
import sys
import time
import webbrowser
from pathlib import Path

ADRESAR = Path(__file__).resolve().parent.parent
SL = ADRESAR / "slovosled"
PREHLEDY = ADRESAR / "prehledy"
CACHE = ADRESAR / "nastroje" / ".preklad-ko"
STAV = CACHE / "davka.json"

spec = importlib.util.spec_from_file_location("gen", ADRESAR / "generuj-claude.py")
assert spec and spec.loader
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)

ZDROJE = ["cs", "de", "en", "es", "fr", "it", "ru"]     # jazyky se slovosledem
N = dict(gen.NAZEV, ko="Korean")
HANGUL = re.compile("[가-힣]")

STYL_KO = ("Korean must be written in Hangul only (no Hanja, no romanization), standard Seoul usage, "
           "polite informal style (해요체) unless the Czech clearly calls for another register.")
GLOSA = ("A literal gloss is a word-by-word rendering of the TARGET sentence, keeping the TARGET word order, "
         "written in the learner's language. Grammar tags are attached with a dot (.acc .dat .gen .loc .top "
         ".subj .past .fut .m .f .n .pl .sg); several words standing for one target word are joined with '-' "
         "(never with a dot); words in the gloss that have no counterpart go in brackets.")


def tsv(cesta: Path) -> list[list[str]]:
    return [r.split("\t") for r in cesta.read_text(encoding="utf-8").split("\n")[1:] if r]


def schema(pole: list[str]) -> dict:
    return gen_schema({"items": {"type": "array", "items": gen_schema({p: {"type": "string"} for p in pole})}})


def gen_schema(vlastnosti: dict) -> dict:
    return {"type": "object", "additionalProperties": False, "required": list(vlastnosti),
            "properties": vlastnosti}


def po(seznam: list, n: int):
    for od in range(0, len(seznam), n):
        yield od // n, seznam[od:od + n]


def ukol(cid, text, sch=None, vystup=0, effort="low"):
    """vystup = odhad výstupních tokenů (jen pro cenu)."""
    return {"cid": cid, "text": text, "schema": sch, "vystup": vystup, "effort": effort}


# ── Slova a věty ─────────────────────────────────────────────────
def ukoly_slova():
    for sada in gen.SADY:
        radky = gen.nacti(gen.SLOVNIK / f"{sada}.tsv")
        for i, davka in po(radky, 100):
            vstup = "\n".join(f"{p['id']} | cs: {p['cs']} | en: {p['en']} | de: {p['de']}" for p in davka)
            yield ukol(f"slova-{sada}-{i:03d}",
                       "You are a lexicographer adding Korean to a vocabulary list for Czech learners."
                       + (gen.GOLF if sada == "golf" else "") +
                       "\nFor each entry give the Korean dictionary form (field ko) with exactly the meaning of the "
                       "Czech (English and German only disambiguate). Verbs and adjectives end in -다, nouns without "
                       "particles, at most 6 words, no explanations. Two senses separated by '/' in Czech may give "
                       "two words separated by ' / '. " + STYL_KO + "\n\nEntries:\n" + vstup,
                       schema(["id", "ko"]), len(davka) * 25)


def ukoly_vety():
    for sada in gen.SADY:
        radky = [r for r in gen.nacti(gen.FRAZE / f"{sada}-en.tsv") if r.get("cs")]
        hesla = {p["id"]: p["cs"] for p in gen.nacti(gen.SLOVNIK / f"{sada}.tsv")}
        for i, davka in po(radky, 40):
            vstup = "\n".join(f"{r['id']} | word: {hesla.get(r['id'], '')} | sentence: {r['cs']}" for r in davka)
            yield ukol(f"vety-{sada}-{i:03d}",
                       "Translate Czech flashcard sentences into Korean (field ko)."
                       + (gen.GOLF_VETY if sada == "golf" else "") +
                       " Translate each sentence faithfully and naturally; keep the meaning of the flashcard word. "
                       + STYL_KO + "\n\nEntries:\n" + vstup,
                       schema(["id", "ko"]), len(davka) * 55)


# ── Slovosled ────────────────────────────────────────────────────
def sablona_pro_korejce(cil: str) -> list[tuple[str, str, str, str]]:
    """(id, štítek, česká věta, cílová věta) bez párových p*."""
    if cil == "cs":
        return [(r[0], r[1], r[3], r[3]) for r in tsv(SL / "cs-en.tsv") if not r[0].startswith("p")]
    return [(r[0], r[1], r[2], r[3]) for r in tsv(SL / f"{cil}-cs.tsv") if not r[0].startswith("p")]


def sablona_korejstiny() -> list[tuple[str, str, dict]]:
    """(id, štítek en-cs, {mateřština: věta}) — věty už hotové v souborech en-<z>.tsv."""
    vety = {z: {r[0]: r[2] for r in tsv(SL / f"en-{z}.tsv")} for z in ZDROJE if z != "en"}
    vysledek = []
    for r in tsv(SL / "en-cs.tsv"):
        if r[0].startswith("p"):
            continue
        v = {"en": r[3], **{z: vety[z][r[0]] for z in vety if r[0] in vety[z]}}
        vysledek.append((r[0], r[1], v))
    return vysledek


def ukoly_slovosled():
    for cil in ZDROJE:                                   # <cíl>-ko: Korejci se učí cíl
        for i, davka in po(sablona_pro_korejce(cil), 10):
            vstup = "\n".join(f"{id_} | LABEL: {tvar} | Czech: {cs} | TARGET ({N[cil]}): {veta}"
                              for id_, tvar, cs, veta in davka)
            yield ukol(f"slk-{cil}-{i:03d}",
                       f"You prepare sentence flashcards for Korean speakers learning {N[cil]}.\nFor each entry return:\n"
                       "- veta: a Korean translation of the Czech sentence. " + STYL_KO + "\n"
                       "- tvar: the grammar label rewritten in Korean for a Korean speaker (the original label is "
                       f"written for another learner: keep the names of {N[cil]} forms and {N[cil]} example words, "
                       "replace comparisons with other languages by what matters to a Korean)\n"
                       "- glosa: literal gloss in Korean. " + GLOSA + " Korean verbs do not show person: when the TARGET "
                       "verb has no explicit subject word, put the person its form expresses as a Korean pronoun in "
                       "brackets directly before the verb, e.g. [나] 살다, [너] 살다, [그] 살다, [우리] 살다, [그들] 살다 "
                       "(choose 그 or 그녀 by the Czech sentence)." + "\n\nEntries:\n" + vstup,
                       schema(["id", "veta", "tvar", "glosa"]), len(davka) * 120)
    jazyky = ", ".join(f"{z} = {N[z]}" for z in ZDROJE)
    pole = ["id", "ko"] + [f"{p}_{z}" for z in ZDROJE for p in ("tvar", "glosa")]
    for i, davka in po(sablona_korejstiny(), 5):          # ko-<z>: učení korejštiny
        vstup = "\n".join(f"{id_} | " + " | ".join(f"{z}: {v[z]}" for z in ZDROJE if z in v)
                          for id_, _tvar, v in davka)
        yield ukol(f"slko-{i:03d}",
                   f"You prepare sentence flashcards for learners of Korean with seven native languages ({jazyky}).\n"
                   "For each entry return:\n- ko: translation of the Czech (cs) sentence. " + STYL_KO + "\n"
                   "and for every language code XX:\n"
                   "- tvar_XX: a short label in that language naming the Korean grammar point the Korean sentence "
                   "shows (particles 은/는, 이/가, 을/를, verb-final order, endings, honorifics …)\n"
                   "- glosa_XX: literal gloss of the KOREAN sentence in that language. " + GLOSA
                   + "\n\nEntries:\n" + vstup, schema(pole), len(davka) * 800)


# ── Gramatika ────────────────────────────────────────────────────
def kapitoly(soubor: Path) -> list[str]:
    """Úvod před prvním '## ' a jednotlivé kapitoly."""
    casti = re.split(r"(?m)^(?=## )", soubor.read_text(encoding="utf-8"))
    return [c for c in casti if c.strip() and not re.match(r"## (Obsah|Contents)", c)]


MD_PRAVIDLA = ("Keep the Markdown structure exactly (headings, tables with the same number of columns, lists, "
               "bold, code spans, --- separators). Lines of prose at most 80 characters. Output only the Markdown, "
               "no preface and no code fence around it.")

PREKLAD_PRO_KOREJCE = {"cs": "en-cs", "de": "de", "en": "en", "es": "es", "fr": "fr", "it": "it",
                       "ru": "ru", "hi": "hi"}


def ukoly_gramatika():
    for cil, zdroj_souboru in PREKLAD_PRO_KOREJCE.items():          # ko-<cíl>.md
        for i, kap in enumerate(kapitoly(PREHLEDY / f"{zdroj_souboru}.md")):
            yield ukol(f"grk-{cil}-{i:03d}",
                       f"This is a chapter of a {N[cil]} grammar overview written for speakers of another language. "
                       f"Translate it into Korean for Korean speakers learning {N[cil]}. Keep all {N[cil]} examples; "
                       "translate their translations into Korean. Replace pronunciation hints and comparisons that "
                       "rely on the original reader's native language with ones useful to a Korean. "
                       + MD_PRAVIDLA + "\n\n" + kap, vystup=int(len(kap) * 0.8))
    if (PREHLEDY / "ko.md").exists():                    # hotový český základ se negeneruje znovu
        return
    vzor = "\n".join(l for l in (PREHLEDY / "hi.md").read_text(encoding="utf-8").split("\n")
                     if l.startswith("#"))
    yield ukol("gr-ko-zaklad",
               "Napiš česky přehled korejské gramatiky pro Čechy, úrovně A1–B1, ve formátu Markdown. "
               "Titulek '# Korejská gramatika — přehled', pak '## Obsah' a 16 až 18 kapitol '## 1. …'. "
               "Pokryj: hangul a výslovnost (hláskové změny), revidovanou romanizaci, slovosled, částice, "
               "zdvořilostní úrovně, časy, zápor, spojovací koncovky, číslovky a počítadla, honorifika, "
               "nepravidelná slovesa, typické chyby Čechů. U každého korejského příkladu uveď hangul, "
               "romanizaci a český překlad. Tabulky tam, kde pomohou. Řádky prózy do 80 znaků. Piš jen to, "
               "čím si jsi jistý. Vypiš pouze Markdown.\n\nPro představu o struktuře nadpisy přehledu "
               "jiného jazyka:\n" + vzor, vystup=16000, effort="medium")


def ukoly_gramatika_ze_zakladu():
    """<z>-ko.md: překlad hotového českého ko.md (druhá dávka)."""
    zaklad = CACHE / "gr-ko-zaklad.json"
    if not (PREHLEDY / "ko.md").exists():
        if not zaklad.exists():
            return
        (PREHLEDY / "ko.md").write_text(json.loads(zaklad.read_text())["text"].strip() + "\n", encoding="utf-8")
    for z in ["de", "en", "es", "fr", "it", "ru", "hi"]:
        for i, kap in enumerate(kapitoly(PREHLEDY / "ko.md")):
            yield ukol(f"gr-{z}-{i:03d}",
                       f"This is a chapter of a Korean grammar overview written in Czech. Translate it into {N[z]} "
                       f"for {N[z]} speakers learning Korean. Keep all Korean examples in Hangul with their "
                       "romanization; translate the Czech explanations and translations. Replace comparisons with "
                       f"Czech by ones useful to a speaker of {N[z]}. " + MD_PRAVIDLA + "\n\n" + kap,
                       vystup=int(len(kap) * 0.6))


# ── Rozhraní, web, intro ─────────────────────────────────────────
def ukoly_texty():
    texty = [l.split("\t", 1) for l in (ADRESAR / "locale" / "cs.tsv").read_text(encoding="utf-8").split("\n")
             if "\t" in l and not l.startswith("#")]
    web = (ADRESAR / "web" / "i18n.js").read_text(encoding="utf-8")
    web = web[web.index("\n  cs: {"):]
    web = web[:web.index("\n  },") + 5]
    intro = (ADRESAR / "intro.txt").read_text(encoding="utf-8")
    pravidla = ("Translate the user interface texts of a Czech vocabulary trainer into natural Korean "
                "(app texts, polite style). Keep every %s, \\n, *, [key] marker and emoji exactly; key names "
                "such as Enter or q stay as they are. ")
    yield ukol("ui-locale", pravidla + "Return each key with its Korean text (field ko).\n\n"
               + "\n".join(f"{k} | {v}" for k, v in texty), schema(["id", "ko"]), 4000, "medium")
    yield ukol("ui-web", pravidla + "Here is the Czech block of a JavaScript dictionary. Output the same block for "
               "Korean, starting with '  ko: {' and ending with '  },', same keys, only the code.\n" + web,
               vystup=3000, effort="medium")
    yield ukol("ui-intro", "Translate this intro text of a vocabulary app into Korean, same number of lines. "
               "Output only the translation.\n\n" + intro, vystup=500, effort="medium")


# ── Skládání výstupů z cache ─────────────────────────────────────
def odpovedi(vzor: str):
    for f in sorted(CACHE.glob(vzor)):
        yield json.loads(f.read_text(encoding="utf-8"))["text"]


def polozky(vzor: str) -> dict[str, dict]:
    return {p["id"]: p for text in odpovedi(vzor) for p in json.loads(text)["items"]}


def doplnit_sloupec(cesta: Path, preklady: dict[str, str]) -> int:
    radky = cesta.read_text(encoding="utf-8").split("\n")
    sloupec = radky[0].split("\t").index("ko")
    n = 0
    for i, r in enumerate(radky[1:], 1):
        pole = r.split("\t")
        ko = preklady.get(pole[0], "")
        if r and not pole[sloupec] and HANGUL.search(ko):
            pole[sloupec] = ko
            radky[i] = "\t".join(pole)
            n += 1
    cesta.write_text("\n".join(radky), encoding="utf-8")
    return n


def zapis_slovosled(cil, zdroj, radky):
    hlava = "\t".join(["id", "tvar", zdroj, cil, "doslovne"])
    if radky:
        (SL / f"{cil}-{zdroj}.tsv").write_text("\n".join([hlava] + ["\t".join(r) for r in radky]) + "\n",
                                               encoding="utf-8")


def cista_md(text: str) -> str:
    return re.sub(r"\A```\w*\n|\n```\Z", "", text.strip()).strip() + "\n"


def sestav() -> None:
    c = gen.cisty
    for sada in gen.SADY:
        for druh, cesta in (("slova", gen.SLOVNIK / f"{sada}.tsv"), ("vety", gen.FRAZE / f"{sada}-en.tsv")):
            ko = {k: c(v["ko"]) for k, v in polozky(f"{druh}-{sada}-*.json").items()}
            print(f"  {cesta.relative_to(ADRESAR)}: doplněno {doplnit_sloupec(cesta, ko)}")
    for cil in ZDROJE:
        o = polozky(f"slk-{cil}-*.json")
        zapis_slovosled(cil, "ko", [[i, c(o[i]["tvar"]), c(o[i]["veta"]), veta, c(o[i]["glosa"])]
                                    for i, _t, _cs, veta in sablona_pro_korejce(cil)
                                    if i in o and HANGUL.search(o[i]["veta"])])
    o = polozky("slko-*.json")
    for z in ZDROJE:
        zapis_slovosled("ko", z, [[i, c(o[i][f"tvar_{z}"]), v[z], c(o[i]["ko"]), c(o[i][f"glosa_{z}"])]
                                  for i, _t, v in sablona_korejstiny()
                                  if i in o and z in v and HANGUL.search(o[i]["ko"])])
    for cil, zdroj_souboru in PREKLAD_PRO_KOREJCE.items():
        casti = list(odpovedi(f"grk-{cil}-*.json"))
        if len(casti) == len(kapitoly(PREHLEDY / f"{zdroj_souboru}.md")):
            (PREHLEDY / f"ko-{cil}.md").write_text("\n".join(map(cista_md, casti)), encoding="utf-8")
    if (PREHLEDY / "ko.md").exists():
        for z in ["de", "en", "es", "fr", "it", "ru", "hi"]:
            casti = list(odpovedi(f"gr-{z}-[0-9]*.json"))
            if len(casti) == len(kapitoly(PREHLEDY / "ko.md")):
                (PREHLEDY / f"{z}-ko.md").write_text("\n".join(map(cista_md, casti)), encoding="utf-8")
    for text in odpovedi("ui-intro.json"):
        (ADRESAR / "intro.ko.txt").write_text(cista_md(text), encoding="utf-8")
    ui = polozky("ui-locale.json")
    if ui:
        (ADRESAR / "nastroje" / "rozhrani-ko.json").write_text(
            json.dumps({k: v["ko"].replace("\n", "\\n") for k, v in ui.items()}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# ── Placení ──────────────────────────────────────────────────────
KONZOLE = "https://platform.claude.com/"


def stranka_k_limitu(kod: int | None, zprava: str) -> tuple[str, str] | None:
    """(důvod, stránka), pokud chyba znamená došlý kredit nebo vyčerpaný limit."""
    z = zprava.lower()
    if kod == 402 or "credit balance" in z or "billing_error" in z:
        return "Došel kredit na účtu API: dobij ho.", KONZOLE + "settings/billing"
    if "specified api usage limits" in z or "specified workspace api usage limits" in z:
        return ("Vyčerpaný tebou nastavený limit útraty: zvyš ho (dobití kreditu nepomůže).",
                KONZOLE + "spending/spend-limits")
    if "enforced_spend_limit_reached" in z or "you have reached your api usage limits" in z:
        return ("Vyčerpaný měsíční strop tarifu: požádej o vyšší tarif (Request tier increase).",
                KONZOLE + "spending/rate-limits")
    return None


def otevri_platbu(kod: int | None, zprava: str) -> bool:
    nalez = stranka_k_limitu(kod, zprava)
    if nalez:
        print(f"{nalez[0]}\nOtevírám {nalez[1]}\nPotom spusť skript znovu, doplní jen chybějící.")
        webbrowser.open(nalez[1])
    return nalez is not None


# ── Dávka ────────────────────────────────────────────────────────
def cena(ukoly, model) -> float:
    vstup, vystup = gen.CENY_BATCH[model]
    return (sum(len(u["text"]) / 3 for u in ukoly) * vstup + sum(u["vystup"] for u in ukoly) * vystup) / 1e6


def pozadavek(u, model):
    konfig = {"effort": u["effort"]}
    if u["schema"]:
        konfig["format"] = {"type": "json_schema", "schema": u["schema"]}
    return gen.Request(custom_id=u["cid"], params=gen.MessageCreateParamsNonStreaming(
        model=model, max_tokens=32000, output_config=konfig,
        messages=[{"role": "user", "content": u["text"]}]))


def stahni(klient) -> None:
    stav = json.loads(STAV.read_text())
    while True:
        b = klient.messages.batches.retrieve(stav["batch_id"])
        print(f"  {time.strftime('%H:%M:%S')}  {b.processing_status}, zbývá {b.request_counts.processing}",
              flush=True)
        if b.processing_status == "ended":
            break
        time.sleep(60)
    vstup = vystup = chyby = 0
    limit = ""
    for v in klient.messages.batches.results(stav["batch_id"]):
        if v.result.type != "succeeded":
            chyby += 1
            print(f"  ✗ {v.custom_id}: {v.result}"[:300])
            if stranka_k_limitu(None, str(v.result)):
                limit = str(v.result)
            continue
        z = v.result.message
        vstup += z.usage.input_tokens
        vystup += z.usage.output_tokens
        text = "".join(x.text for x in z.content if x.type == "text")
        try:
            if z.stop_reason != "end_turn" or not text.strip():
                raise ValueError(z.stop_reason)
            if text.lstrip().startswith("{"):
                json.loads(text)
        except ValueError as e:
            chyby += 1
            print(f"  ✗ {v.custom_id}: {e}"[:300])
            continue
        (CACHE / f"{v.custom_id}.json").write_text(json.dumps({"text": text}, ensure_ascii=False), encoding="utf-8")
    ci, co = gen.CENY_BATCH[stav["model"]]
    print(f"Tokeny {vstup:,}/{vystup:,}, cena {(vstup * ci + vystup * co) / 1e6:.2f} USD, chyb {chyby}")
    STAV.unlink()
    if limit and otevri_platbu(None, limit):
        sys.exit(1)


def chybejici(vzorek: bool) -> list[dict]:
    vse = [*ukoly_slova(), *ukoly_vety(), *ukoly_slovosled(), *ukoly_gramatika(),
           *ukoly_gramatika_ze_zakladu(), *ukoly_texty()]
    if vzorek:
        prvni = {}
        for u in vse:
            prvni.setdefault(u["cid"].split("-")[0], u)
        vse = list(prvni.values())
    return [u for u in vse if not (CACHE / f"{u['cid']}.json").exists()]


def main() -> None:
    p = argparse.ArgumentParser(description="Korejština z hotových dat (Batch API)")
    p.add_argument("--nanecisto", action="store_true")
    p.add_argument("--vzorek", action="store_true")
    p.add_argument("--sestav", action="store_true", help="jen složit výstupy z cache")
    p.add_argument("--model", default="claude-sonnet-5-6", choices=list(gen.CENY_BATCH))
    args = p.parse_args()
    CACHE.mkdir(exist_ok=True)

    if args.sestav:
        sestav()
        return
    if args.nanecisto:
        ukoly = chybejici(args.vzorek)
        for druh in sorted({u["cid"].split("-")[0] for u in ukoly}):
            cast = [u for u in ukoly if u["cid"].split("-")[0] == druh]
            print(f"  {druh}: {len(cast)} dotazů, ~{cena(cast, args.model):.2f} USD")
        print(f"Celkem {len(ukoly)} dotazů, odhad ~{cena(ukoly, args.model):.2f} USD "
              "(bez uvažování modelu; překlady ko.md přibudou až po první dávce, ~0,5 USD)")
        return
    klient = gen.klient()
    if STAV.exists():
        stahni(klient)
    for _kolo in (1, 2):
        ukoly = chybejici(args.vzorek)
        if not ukoly:
            break
        print(f"K odeslání {len(ukoly)} dotazů ({args.model}), odhad ~{cena(ukoly, args.model):.2f} USD.")
        if input("Odeslat? [a/N] ").strip().lower() not in ("a", "ano", "y", "yes"):
            print("Neodesláno.")
            return
        davka = klient.messages.batches.create(requests=[pozadavek(u, args.model) for u in ukoly])
        STAV.write_text(json.dumps({"batch_id": davka.id, "model": args.model}))
        print(f"Odesláno {len(ukoly)} dotazů: {davka.id}")
        stahni(klient)
        list(ukoly_gramatika_ze_zakladu())               # zapíše ko.md pro druhé kolo
        if args.vzorek:
            break
    if not args.vzorek:
        sestav()
    print(f"Chybí {len(chybejici(args.vzorek))} dotazů.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nPřerušeno — dávka běží dál, výsledky stáhne další spuštění.")
    except gen.anthropic.APIStatusError as e:
        if otevri_platbu(e.status_code, f"{e.message} {e.body}"):
            sys.exit(1)
        if e.status_code == 401:
            sys.exit("Přihlášení neplatí nebo vypršelo: spusť `ant auth login`.")
        sys.exit(f"API odmítlo požadavek: {e.message}")
