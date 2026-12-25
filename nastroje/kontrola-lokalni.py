#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["anthropic"]
# ///
"""Zdarma zkontroluje přes Ollamu věty, které se od kontroly Opusem změnily.

Bez voleb: fraze (pár cs–en) a slovosled.
`--jazyky de fr …`: fraze, pár cs–daný jazyk. Data NEMĚNÍ; nálezy přidává do
kontrola/nalezy-qwen.tsv. Lze přerušit a spustit znovu.
"""
import importlib.util
import argparse
import json
import time
import urllib.request
from pathlib import Path

zde = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("kontrola", zde / "kontrola.py")
k = importlib.util.module_from_spec(spec)
spec.loader.exec_module(k)

MODEL = "qwen3.5:9b"
NALEZY = k.VYSTUP / "nalezy-qwen.tsv"
HOTOVO = k.VYSTUP / "hotovo-qwen.txt"
JAZYK = {"cs": "Czech", "de": "German", "en": "English", "fr": "French",
         "it": "Italian", "es": "Spanish", "ru": "Russian", "hi": "Hindi", "ko": "Korean"}


def zeptej(a, veta_a, b, veta_b):
    zadani = (f"You check sentences for a language course. Is the {JAZYK[b]} sentence correct, "
              f"natural {JAZYK[b]} with exactly the same meaning as the {JAZYK[a]} one? "
              "Differences in style are fine. Answer with one line: either OK, or ERROR: <short reason>.\n"
              f"{JAZYK[a]}: {veta_a}\n{JAZYK[b]}: {veta_b}")
    data = {"model": MODEL, "prompt": zadani, "stream": False, "think": False,
            "options": {"temperature": 0, "seed": 1, "num_predict": 100}}
    zadost = urllib.request.Request("http://127.0.0.1:11434/api/generate",
                                    json.dumps(data).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(zadost, timeout=600) as odpoved:
        return " ".join(json.load(odpoved)["response"].split())


def ukoly(jazyky):
    """[(otisk, soubor, id, jazyk_a, věta_a, jazyk_b, věta_b)]"""
    opus = set(k.HOTOVO.read_text().split())
    hotove = set(HOTOVO.read_text().split()) if HOTOVO.exists() else set()
    for cast in ("fraze",) if jazyky else ("fraze", "slovosled"):
        tabulky = {}
        for soubor, ident, text in k.polozky(cast, 100):
            otisk = k.otisk(soubor, text)
            if otisk in opus:
                continue
            if soubor not in tabulky:
                radky = [r.split("\t") for r in soubor.read_text(encoding="utf-8").splitlines()]
                tabulky[soubor] = (radky[0], {r[0]: r for r in radky[1:]})
            hlava, radky = tabulky[soubor]
            r = radky[ident]
            if cast == "slovosled":
                pary = [(otisk, 2, 3)]
            else:
                pary = [(f"{otisk}:{j}" if jazyky else otisk, hlava.index("cs"), hlava.index(j))
                        for j in jazyky or ["en"]]
            for h, a, b in pary:
                if h not in hotove:
                    yield h, soubor, ident, hlava[a], r[a], hlava[b], r[b]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Zdarma kontrola změněných vět přes Ollamu")
    p.add_argument("--jazyky", nargs="+", choices=[j for j in JAZYK if j != "cs"])
    args = p.parse_args()
    prace = list(ukoly(args.jazyky))
    print(f"ke kontrole: {len(prace)}", flush=True)
    if not NALEZY.exists():
        NALEZY.write_text("soubor\tid\tveta1\tveta2\tnalez\tjazyk\n", encoding="utf-8")
    nalezu, start = 0, time.time()
    with NALEZY.open("a", encoding="utf-8") as nalezy, HOTOVO.open("a") as hotovo:
        for n, (h, soubor, ident, a, veta_a, b, veta_b) in enumerate(prace, 1):
            odpoved = zeptej(a, veta_a, b, veta_b)
            if not odpoved.upper().startswith("OK"):
                nalezy.write("\t".join((str(soubor.relative_to(k.ADRESAR)), ident, veta_a, veta_b,
                                        odpoved.replace("\t", " "), b)) + "\n")
                nalezy.flush()
                nalezu += 1
            hotovo.write(h + "\n")
            hotovo.flush()
            if n % 500 == 0:
                print(f"{n}/{len(prace)}, nálezů {nalezu}, {time.time() - start:.0f} s", flush=True)
    print(f"hotovo: {len(prace)} vět, nálezů {nalezu}, {time.time() - start:.0f} s")
