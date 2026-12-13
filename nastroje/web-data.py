#!/usr/bin/env python3
"""
web-data.py — data pro webovou verzi (web/) ze zdrojových tsv/md v repu.

Data jsou rozdělená po jazycích (ne po párech), aby se u 8 jazyků neopakovala:
  data/slova/<jazyk>.json       {sada: {id: slovo}}
  data/vety/<cíl>/<jazyk>.json  {id: věta}  (věty sady <cíl> v daném jazyce)
  data/sl/<cíl>-<mateřština>.json  [[id, tvar, věta zdroje, věta cíle, doslovně], …]
  data/gr/<cíl>-<mateřština>.json  [[nadpis kapitoly, html], …]
  data/index.json               {"sl": [páry], "gr": [páry]}
Aplikace si pár <cíl>-<mateřština> poskládá sama. Výstup se vždy vytvoří znovu.

Spuštění:  ./nastroje/web-data.py          (z kořene repa)
"""
import html
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "web" / "data"
SADY = ["obecne", "golf"]
JAZYKY = ["cs", "de", "en", "it", "fr", "es", "ru", "hi"]


def tsv(path: Path):
    """Řádky tsv jako slovníky podle hlavičky; chybějící soubor = prázdný seznam."""
    if not path.exists():
        return []
    radky = path.read_text(encoding="utf-8").split("\n")
    hlavicka = radky[0].split("\t")
    return [dict(zip(hlavicka, r.split("\t"))) for r in radky[1:] if r.strip()]


def slova(jazyk):
    return {sada: {r["id"]: r[jazyk] for r in tsv(ROOT / "slovnik" / f"{sada}.tsv") if r.get(jazyk)}
            for sada in SADY}


def vety(cil):
    """{jazyk: {id: věta}} ze souborů fraze/<sada>-<cíl>.tsv."""
    vysledek = {j: {} for j in JAZYKY}
    for sada in SADY:
        for r in tsv(ROOT / "fraze" / f"{sada}-{cil}.tsv"):
            for j in JAZYKY:
                if r.get(j):
                    vysledek[j][r["id"]] = r[j]
    return vysledek


def prehled(cil, zdroj):
    """Stejné pravidlo jako slovicka-gramatika.sh."""
    return ROOT / "prehledy" / (f"{cil}.md" if zdroj == "cs" else f"{zdroj}-{cil}.md")


def slovosled(cil, zdroj):
    soubor = ROOT / "slovosled" / f"{cil}-{zdroj}.tsv"
    return [[r["id"], r["tvar"], r[zdroj], r[cil], r["doslovne"]] for r in tsv(soubor)]


# ── Markdown → HTML (jen to, co přehledy používají) ────────────────

def inline(t):
    t = html.escape(t, quote=False)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<![\w*])\*([^*\s][^*]*?)\*(?![\w*])", r"<i>\1</i>", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)          # odkazy bez cíle (obsah řeší aplikace)
    return t


def bunky(radek):
    return [b.strip() for b in radek.strip().strip("|").split("|")]


def md_html(radky):
    out, i = [], 0
    while i < len(radky):
        r = radky[i]
        if not r.strip() or r.strip() == "---":
            i += 1
        elif r.startswith("#"):
            uroven = len(r) - len(r.lstrip("#"))
            out.append(f"<h{uroven + 1}>{inline(r.lstrip('#').strip())}</h{uroven + 1}>")
            i += 1
        elif r.lstrip().startswith("|"):
            blok = []
            while i < len(radky) and radky[i].lstrip().startswith("|"):
                blok.append(radky[i])
                i += 1
            if len(blok) > 1 and re.fullmatch(r"[\s|:\-]+", blok[1]):
                hlav, telo = bunky(blok[0]), [bunky(b) for b in blok[2:]]
                t = "<table><thead><tr>" + "".join(f"<th>{inline(h)}</th>" for h in hlav) + "</tr></thead><tbody>"
                t += "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in b) + "</tr>" for b in telo)
                out.append(t + "</tbody></table>")
            else:
                out.append("<p>" + "<br>".join(inline(b) for b in blok) + "</p>")
        elif r.startswith(">"):
            blok = []
            while i < len(radky) and radky[i].startswith(">"):
                blok.append(radky[i].lstrip("> ").rstrip())
                i += 1
            out.append("<blockquote>" + md_html(blok) + "</blockquote>")
        elif re.match(r"\s*([-*]|\d+\.)\s", r):
            vyst, i = seznam(radky, i)
            out.append(vyst)
        else:
            blok = []
            while i < len(radky) and radky[i].strip() and not re.match(r"\s*([-*]|\d+\.)\s|#|\||>|---$", radky[i]):
                blok.append(radky[i].strip())
                i += 1
            out.append("<p>" + inline(" ".join(blok)) + "</p>")
    return "\n".join(out)


def seznam(radky, i):
    """Seznam (i vnořený podle odsazení) od řádku i → (html, index řádku za seznamem)."""
    def odsazeni(r):
        return len(r) - len(r.lstrip())

    def nacti(i, uroven):
        tag = "ol" if re.match(r"\s*\d+\.", radky[i]) else "ul"
        out = [f"<{tag}>"]
        while i < len(radky) and radky[i].strip():
            r = radky[i]
            if odsazeni(r) < uroven:
                break
            m = re.match(r"\s*(\d+\.|[-*])\s+(.*)", r)
            if m and odsazeni(r) == uroven:
                text, i = m.group(2), i + 1
                vnor = ""
                while i < len(radky) and radky[i].strip() and odsazeni(radky[i]) > uroven:
                    if re.match(r"\s*(\d+\.|[-*])\s", radky[i]):
                        vnor, i = nacti(i, odsazeni(radky[i]))
                        continue
                    text += " " + radky[i].strip()       # pokračování položky
                    i += 1
                out.append(f"<li>{inline(text)}{vnor}</li>")
            else:
                break
        out.append(f"</{tag}>")
        return "".join(out), i

    return nacti(i, odsazeni(radky[i]))


def kapitoly(soubor):
    """[[nadpis, html], …]; kapitola = '## ', 'Obsah' se vynechává (obsah dělá aplikace)."""
    vysledek, nadpis, telo = [], None, []
    for r in soubor.read_text(encoding="utf-8").split("\n") + ["## "]:
        if r.startswith("## "):
            if nadpis and not re.match(r"Obsah|Contents|Table of contents", nadpis, re.I):
                vysledek.append([nadpis, md_html(telo)])
            nadpis, telo = r[3:].strip(), []
        elif nadpis is not None:
            telo.append(r)
    return vysledek


def zapis(cesta, data):
    cesta.parent.mkdir(parents=True, exist_ok=True)
    cesta.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    index = {"sl": [], "gr": []}
    for j in JAZYKY:
        zapis(OUT / "slova" / f"{j}.json", slova(j))
        for zdroj, data in vety(j).items():
            zapis(OUT / "vety" / j / f"{zdroj}.json", data)
    for cil in JAZYKY:
        for zdroj in JAZYKY:
            if cil == zdroj:
                continue
            par = f"{cil}-{zdroj}"
            if data := slovosled(cil, zdroj):
                zapis(OUT / "sl" / f"{par}.json", data)
                index["sl"].append(par)
            if prehled(cil, zdroj).exists():
                zapis(OUT / "gr" / f"{par}.json", kapitoly(prehled(cil, zdroj)))
                index["gr"].append(par)
    zapis(OUT / "index.json", index)
    soubory = [f for f in OUT.rglob("*.json")]
    print(f"{OUT.relative_to(ROOT)}: {len(soubory)} souborů, {sum(f.stat().st_size for f in soubory) // 1024 // 1024} MB, "
          f"slovosled {len(index['sl'])} párů, gramatika {len(index['gr'])} párů")


if __name__ == "__main__":
    main()
