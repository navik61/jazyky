#!/usr/bin/env python3
"""
prepis.py — přepis hangulu do latinky (revidovaná romanizace) i s hláskovými změnami.

Změny uvnitř slova: vázání, nazalizace, ㄹㄹ, přídech s ㅎ, palatalizace.
Napětí (tensification) se podle pravidel romanizace nezapisuje. Výjimky slovníkového
typu (vkládané ㄴ apod.) se neřeší — přepis je u nich jen přibližný.

  prepis.py "한국어"        → hangugeo
Stejný algoritmus je ve web/app.js (funkce prepis) — upravovat obojí.
"""
import re
import sys

POCATKY = ["g", "kk", "n", "d", "tt", "r", "m", "b", "pp", "s", "ss", "", "j", "jj", "ch", "k", "t", "p", "h"]
SAMOHLASKY = ["a", "ae", "ya", "yae", "eo", "e", "yeo", "ye", "o", "wa", "wae", "oe", "yo", "u", "wo", "we", "wi",
              "yu", "eu", "ui", "i"]
KONCE = ["", "g", "kk", "gs", "n", "nj", "nh", "d", "l", "lg", "lm", "lb", "ls", "lt", "lp", "lh", "m", "b", "bs",
         "s", "ss", "ng", "j", "ch", "k", "t", "p", "h"]
# neutralizovaná podoba koncovky (před souhláskou a na konci slova)
ZNI = {"": "", "g": "k", "kk": "k", "gs": "k", "n": "n", "nj": "n", "nh": "n", "d": "t", "l": "l", "lg": "k",
       "lm": "m", "lb": "l", "ls": "l", "lt": "l", "lp": "p", "lh": "l", "m": "m", "b": "p", "bs": "p", "s": "t",
       "ss": "t", "ng": "ng", "j": "t", "ch": "t", "k": "k", "t": "t", "p": "p", "h": "t"}
# vázání před samohláskou: koncovka → (co zůstane, co přejde do další slabiky)
VAZANI = {"g": ("", "g"), "kk": ("", "kk"), "gs": ("k", "s"), "n": ("", "n"), "nj": ("n", "j"), "nh": ("", "n"),
          "d": ("", "d"), "l": ("", "r"), "lg": ("l", "g"), "lm": ("l", "m"), "lb": ("l", "b"), "ls": ("l", "s"),
          "lt": ("l", "t"), "lp": ("l", "p"), "lh": ("", "r"), "m": ("", "m"), "b": ("", "b"), "bs": ("p", "s"),
          "s": ("", "s"), "ss": ("", "ss"), "ng": ("ng", ""), "j": ("", "j"), "ch": ("", "ch"), "k": ("", "k"),
          "t": ("", "t"), "p": ("", "p"), "h": ("", "")}
PRIDECH = {"g": "k", "d": "t", "b": "p", "j": "ch"}
HANGUL = re.compile("[가-힣]+")


def _spoj(konec: str, pocatek: str, samohlaska: str) -> tuple[str, str]:
    """(koncovka předchozí slabiky, počátek další) → jak znějí vedle sebe."""
    if not konec:
        return "", pocatek
    if pocatek == "":
        zustane, prejde = VAZANI[konec]
        if samohlaska == "i" and prejde in ("d", "t"):
            prejde = "j" if prejde == "d" else "ch"
        return zustane, prejde
    if konec in ("h", "nh", "lh") and pocatek in PRIDECH:
        return {"h": "", "nh": "n", "lh": "l"}[konec], PRIDECH[pocatek]
    zni = ZNI[konec]
    if pocatek == "h" and zni in ("k", "t", "p"):
        return "", zni
    if pocatek in ("n", "m"):
        if zni == "l" and pocatek == "n":
            return "l", "l"
        return {"k": "ng", "t": "n", "p": "m"}.get(zni, zni), pocatek
    if pocatek == "r":
        if zni in ("l", "n"):
            return "l", "l"
        return {"k": "ng", "p": "m", "t": "n"}.get(zni, zni), "n"
    return zni, pocatek


def _slovo(m: re.Match) -> str:
    vysledek, konec = [], ""
    for znak in m.group():
        kod = ord(znak) - 0xAC00
        pocatek, samohlaska = POCATKY[kod // 588], SAMOHLASKY[kod % 588 // 28]
        if vysledek:
            konec, pocatek = _spoj(konec, pocatek, samohlaska)
        vysledek += [konec, pocatek, samohlaska]
        konec = KONCE[kod % 28]
    return "".join(vysledek) + ZNI[konec]


def prepis(text: str) -> str:
    """Hangul v textu nahradí latinkou, ostatní nechá."""
    return HANGUL.sub(_slovo, text)


if __name__ == "__main__":
    for radek in sys.argv[1:] or sys.stdin.read().splitlines():
        print(prepis(radek))
