#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["edge-tts", "piper-tts", "numpy"]
# ///
"""Slovíčka do mp3: cs-en.mp3 (česky → anglicky) a en-cs.mp3 (opačně).

nastroje/mp3.py [--dily] [--sady obecne golf] [--vystup ~/Music/Jazyky] [--limit N]

--dily: místo dvou dlouhých souborů tematické díly podle dily-mp3.tsv
(dily/cs-en/01-….mp3, dily/en-cs/…).

Čeština: edge-tts (internet), angličtina: Piper – stejné hlasy jako `jaz`.
Namluvené klipy zůstávají v ~/.cache/jazyky-mp3, další běh dělá jen nové.
"""

import argparse
import asyncio
import csv
import hashlib
import subprocess
import sys
from pathlib import Path

import edge_tts
import numpy as np
from piper import PiperVoice, SynthesisConfig

KOREN = Path(__file__).resolve().parent.parent
CACHE = Path.home() / ".cache/jazyky-mp3"
MODEL_EN = Path.home() / ".local/share/piper/en_US-lessac-medium.onnx"
HLAS_CS = "cs-CZ-AntoninNeural"
HZ = 24000
PAUZA_PREKLAD = 1.5  # na vybavení překladu
PAUZA_DVOJICE = 1.2
PAUZA_VARIANTY = 0.5  # mezi částmi „dům / budova“


def casti(text):
    return [c.strip() for c in text.split("/") if c.strip()]


def klip(jazyk, text):
    return CACHE / jazyk / (hashlib.sha1(text.encode()).hexdigest() + ".pcm")


def dekoduj(data, vstup=()):
    """Libovolné audio → mono s16 24 kHz."""
    return subprocess.run(
        ["ffmpeg", "-v", "error", *vstup, "-i", "pipe:0",
         "-ar", str(HZ), "-ac", "1", "-f", "s16le", "pipe:1"],
        input=data, capture_output=True, check=True).stdout


def uloz(cesta, pcm):
    """Sjednotí hlasitost obou hlasů a uloží atomicky."""
    a = np.frombuffer(pcm, np.int16).astype(np.float32)
    if not a.size or not np.abs(a).max():
        raise ValueError("prázdný zvuk")
    a *= 29000 / np.abs(a).max()
    tmp = cesta.with_suffix(".tmp")
    tmp.write_bytes(a.astype(np.int16).tobytes())
    tmp.rename(cesta)


async def namluv_cs(texty):
    semafor = asyncio.Semaphore(8)
    hotovo, chyby = 0, []

    async def jeden(text):
        nonlocal hotovo
        async with semafor:
            for pokus in range(5):
                try:
                    mp3 = bytearray()
                    async for kus in edge_tts.Communicate(text, HLAS_CS).stream():
                        if kus["type"] == "audio":
                            mp3 += kus["data"]
                    uloz(klip("cs", text), dekoduj(bytes(mp3)))
                    break
                except Exception as e:
                    if pokus == 4:
                        chyby.append(f"{text}: {e}")
                    await asyncio.sleep(2 ** pokus)
        hotovo += 1
        if hotovo % 500 == 0:
            print(f"cs {hotovo}/{len(texty)}", flush=True)

    await asyncio.gather(*map(jeden, texty))
    return chyby


def namluv_en(texty):
    if not texty:
        return
    hlas = PiperVoice.load(MODEL_EN)
    volby = SynthesisConfig(length_scale=0.85)  # TTS_SPEED ze spolecne.sh
    for i, text in enumerate(texty, 1):
        kusy = list(hlas.synthesize(text, syn_config=volby))
        hz = kusy[0].sample_rate
        surove = b"".join(k.audio_int16_bytes for k in kusy)
        uloz(klip("en", text),
             dekoduj(surove, ["-f", "s16le", "-ar", str(hz), "-ac", "1"]))
        if i % 500 == 0:
            print(f"en {i}/{len(texty)}", flush=True)


def ticho(s):
    return bytes(int(HZ * s) * 2)


def zvuk(jazyk, text):
    return ticho(PAUZA_VARIANTY).join(
        klip(jazyk, c).read_bytes() for c in casti(text))


def rozdel(dvojice):
    """[(název, dvojice)] podle dily-mp3.tsv; díl začíná u pojmu od_id."""
    with open(KOREN / "nastroje/dily-mp3.tsv", encoding="utf-8") as f:
        zacatky = {r["od_id"]: r["nazev"]
                   for r in csv.DictReader(f, delimiter="\t")}
    chybi = set(zacatky) - {d["id"] for d in dvojice}
    if chybi:
        sys.exit("dily-mp3.tsv: id není ve slovníku: " + ", ".join(sorted(chybi)))
    dily = []
    for d in dvojice:
        if d["id"] in zacatky or not dily:
            dily.append((zacatky.get(d["id"], "zacatek"), []))
        dily[-1][1].append(d)
    return dily


def sloz(dvojice, z, do, soubor):
    ff = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(HZ),
         "-ac", "1", "-i", "pipe:0", "-b:a", "48k",
         "-metadata", f"title=Slovíčka {z}-{do}", str(soubor)],
        stdin=subprocess.PIPE)
    delka = 0
    for d in dvojice:
        for kus in (zvuk(z, d[z]), ticho(PAUZA_PREKLAD),
                    zvuk(do, d[do]), ticho(PAUZA_DVOJICE)):
            ff.stdin.write(kus)
            delka += len(kus)
    ff.stdin.close()
    if ff.wait():
        sys.exit(f"ffmpeg selhal: {soubor}")
    minuty = delka // (HZ * 2 * 60)
    print(f"{soubor}  {minuty // 60} h {minuty % 60} min  "
          f"{soubor.stat().st_size / 1e6:.0f} MB")


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--sady", nargs="+", default=["obecne", "golf"],
                   choices=["obecne", "golf"])
    p.add_argument("--vystup", type=Path, default=Path.home() / "Music/Jazyky")
    p.add_argument("--dily", action="store_true",
                   help="rozdělit na tematické díly")
    p.add_argument("--limit", type=int, help="jen prvních N dvojic (zkouška)")
    a = p.parse_args()
    if a.dily and (a.limit or len(set(a.sady)) < 2):
        p.error("--dily nejde s --limit ani s jedinou sadou")

    dvojice = []
    for sada in a.sady:
        with open(KOREN / "slovnik" / f"{sada}.tsv", encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
                if casti(r["cs"] or "") and casti(r["en"] or ""):
                    dvojice.append(r)
    dvojice = dvojice[:a.limit]
    print(f"{len(dvojice)} dvojic", flush=True)

    chybi = {}
    for j in ("cs", "en"):
        (CACHE / j).mkdir(parents=True, exist_ok=True)
        chybi[j] = sorted({c for d in dvojice for c in casti(d[j])
                           if not klip(j, c).exists()})
    chyby = asyncio.run(namluv_cs(chybi["cs"]))
    if chyby:
        sys.exit("Nenamluveno (spusť znovu):\n" + "\n".join(chyby[:20])
                 + f"\ncelkem {len(chyby)}")
    namluv_en(chybi["en"])

    a.vystup.mkdir(parents=True, exist_ok=True)
    for z, do in (("cs", "en"), ("en", "cs")):
        if not a.dily:
            sloz(dvojice, z, do, a.vystup / f"{z}-{do}.mp3")
            continue
        slozka = a.vystup / "dily" / f"{z}-{do}"
        slozka.mkdir(parents=True, exist_ok=True)
        for stary in slozka.glob("[0-9][0-9]-*.mp3"):
            stary.unlink()
        for i, (nazev, dil) in enumerate(rozdel(dvojice), 1):
            sloz(dil, z, do, slozka / f"{i:02d}-{nazev}.mp3")


if __name__ == "__main__":
    main()
