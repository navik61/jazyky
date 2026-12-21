#!/usr/bin/env python3
"""Stejné texty jako pripady.py lokálním modelem přes Ollamu (celý text naráz)."""
import json
import sys
import time
import urllib.request

from pripady import PRIPADY
from preklad import preloz


def model(jmeno, text, jazyk, kod):
    zadani = (f"You are a professional Czech (cs) to {jazyk} ({kod}) translator. "
              f"Use the whole text as context. Produce only the {jazyk} translation, "
              f"one sentence for each Czech sentence, without explanations.\n\n\n{text}")
    data = {"model": jmeno, "prompt": zadani, "stream": False, "think": False,
            "options": {"temperature": 0, "seed": 1}}
    zadost = urllib.request.Request("http://127.0.0.1:11434/api/generate",
                                    json.dumps(data).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(zadost, timeout=600) as odpoved:
        return " ".join(json.load(odpoved)["response"].split())


if __name__ == "__main__":
    texty = [t for t, _ in PRIPADY] + ["Pes štěká na pošťáka. Ten před ním rychle utekl přes plot."]
    for jmeno in sys.argv[1:]:
        print(f"\n===== {jmeno}")
        start = time.time()
        for text in texty:
            print(f"cs  {text}")
            print(f"en  {model(jmeno, text, 'English', 'en')}")
            print(f"de  {model(jmeno, text, 'German', 'de')}")
        print(f"čas: {time.time() - start:.0f} s na {len(texty)} textů × 2 jazyky")
    print("\n===== pravidla")
    for text in texty:
        r = preloz(text)
        print(f"cs  {text}\nen  {' '.join(x[1] or '—' for x in r)}\nde  {' '.join(x[2] or '—' for x in r)}")
