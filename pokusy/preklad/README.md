# Pokus: pravidlový překlad cs → en, de

Zkouška, kam dojde překlad z pravidel a slovníku: český text se rozebere na
význam (kdo, co dělá, co, s kým/čím, kdy) a z něj se vygeneruje angličtina a
němčina. Samostatný pokus, aplikace `jaz` ho nepoužívá.

## Použití

    python3 preklad.py "Učitel koupil knihu. Čte knihu s kamarádkou."
    python3 pripady.py

## Výstupy

Pro každou větu `cs`, `en`, `de` a řádky s `·`: odkud se vzal rod či číslo;
`NEJISTÉ` znamená, že šlo o odhad.

## Jak to funguje

- `slovnik.py` – 23 podstatných jmen a 12 sloves s tvary.
- `preklad.py` – rozbor podle tvarů (na slovosledu nezáleží), kontext 10
  předchozích vět, generátory `en` a `de`.
- Z kontextu: nevyjádřený podmět, jednotné/množné číslo, určitý člen (už
  zmíněná věc dostane *the*).
- `pripady.py` – ověřovací texty a správný překlad poslední věty.

## Omezení

- Jen 3. osoba, oznamovací věta bez záporu a přívlastků.
- Přítomný čas vždy jako anglický prostý (*reads*, ne *is reading*).
- Člen „podle dřívější zmínky“ je hrubé pravidlo.
- Zájmeno bez podmětu se v němčině řídí českým rodem (může být špatně).
- Případy v `pripady.py` psal autor pravidel; úspěšnost na nich neměří
  kvalitu na cizím textu.

## Závislosti

Jen Python 3.

## Řešení problémů

`neznám slovo` – doplnit do `slovnik.py`.

## Porovnání s lokálním modelem

    python3 porovnani.py translategemma:12b qwen3.5:9b

Potřebuje běžící `ollama`. Model dostane celý text naráz. Výsledek 21. 12. 2026
(hodnoceno ručně, 15 krátkých textů, poslední věta): `translategemma:12b` bez
významové chyby, `qwen3.5:9b` jedna, pravidla dvě (z toho jedna sporná).

## Kontrola vět lokálním modelem

Spouští se z kořene repa:

    python3 pokusy/preklad/kontrola-vet.py translategemma:12b qwen3.5:9b

40 vět cs–en, do 20 vložena chyba. 21. 12. 2026: `translategemma:12b` našel
15/20 (0 falešných hlášení, 31 s), `qwen3.5:9b` 19/20 (1 hlášení navíc, 18 s).
Vložené chyby jsou nápadnější než skutečné a zkoušena byla jen angličtina.
