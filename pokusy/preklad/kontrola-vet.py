#!/usr/bin/env python3
"""Změří, kolik schválně vložených chyb model najde v párech cs–en.

40 náhodných vět z fraze/obecne-en.tsv, do 20 vložena chyba (CHYBY).
"""
import json
import random
import sys
import time
import urllib.request
from pathlib import Path

# id → (správný úsek, chybný úsek)
CHYBY = {
    "o02673": ("needs replacing", "was replaced"),
    "o01242": ("grandmother", "mother"),
    "o00396": ("a lot of photos", "a photo"),
    "o00594": ("upstairs", "downstairs"),
    "o00773": ("she loves", "he loves"),
    "o00476": ("younger brother", "older brother"),
    "o01770": ("had to cancel", "did not have to cancel"),
    "o00705": ("fifty", "fifteen"),
    "o03585": ("the cup, and it broke", "the plate, and it broke"),
    "o00573": ("don't buy anything", "don't forget to buy something"),
    "o00744": ("is learning", "was learning"),
    "o00485": ("these two phones", "these two computers"),
    "o00507": ("his father", "his mother"),
    "o00382": ("before the flight", "after the flight"),
    "o04938": ("beating around the bush", "walking around hot porridge"),
    "o01094": ("why the problem is", "why the problems is"),
    "o03594": ("lives in the country", "live in the country"),
    "o04754": ("I only packed", "I have only pack"),
    "o00968": ("She loves", "She love"),
    "o04970": ("raining cats and dogs", "pouring like from a watering can"),
}


def vzorek():
    radky = [r.split("\t") for r in Path("fraze/obecne-en.tsv").read_text().splitlines()]
    cs, en = radky[0].index("cs"), radky[0].index("en")
    random.seed(7)
    for r in random.sample(radky[1:], 40):
        text = r[en]
        if r[0] in CHYBY:
            spravne, chybne = CHYBY[r[0]]
            assert spravne in text, r[0]
            text = text.replace(spravne, chybne)
        yield r[0], r[cs], text


def zeptej(model, cs, en):
    zadani = ("You check sentences for a language course. Is the English sentence correct, natural "
              "English with exactly the same meaning as the Czech one? Differences in style are fine. "
              "Answer with one line: either OK, or ERROR: <short reason>.\n"
              f"Czech: {cs}\nEnglish: {en}")
    data = {"model": model, "prompt": zadani, "stream": False, "think": False,
            "options": {"temperature": 0, "seed": 1, "num_predict": 80}}
    zadost = urllib.request.Request("http://127.0.0.1:11434/api/generate",
                                    json.dumps(data).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(zadost, timeout=600) as odpoved:
        return " ".join(json.load(odpoved)["response"].split())


if __name__ == "__main__":
    for model in sys.argv[1:]:
        print(f"\n===== {model}")
        nalezeno = plane = 0
        start = time.time()
        for ident, cs, en in vzorek():
            odpoved = zeptej(model, cs, en)
            hlasi = not odpoved.upper().startswith("OK")
            nalezeno += hlasi and ident in CHYBY
            plane += hlasi and ident not in CHYBY
            if hlasi or ident in CHYBY:
                print(f"{ident} {'VLOŽENÁ' if ident in CHYBY else 'bez vložené'} | {en} | {odpoved[:200]}")
        print(f"našel {nalezeno}/{len(CHYBY)}, hlášení u ostatních {plane}/{40 - len(CHYBY)}, "
              f"{time.time() - start:.0f} s")
