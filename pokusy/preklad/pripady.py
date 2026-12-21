#!/usr/bin/env python3
"""Ověření: text → správný anglický překlad POSLEDNÍ věty (určil člověk)."""
from preklad import preloz

PRIPADY = [
    ("Učitelka čte knihu.", "A teacher reads a book."),
    ("Knihu čte učitelka.", "A teacher reads a book."),
    ("Muži koupili auta.", "Men bought cars."),
    ("Žena koupila auto. Prodá auto.", "She will sell the car."),
    ("Kamarádka píše dopis. Bude číst knihu.", "She will read a book."),
    ("Studenti mají psa. Vidí kočku.", "They see a cat."),
    ("Muž vidí učitele.", "A man sees a teacher."),
    ("Učitelé píšou dopisy. Studenti vidí učitele.", "Students see the teachers."),
    ("Dítě jí vejce s kamarádem.", "A child eats an egg with a friend."),
    ("Muž kreslil perem dům.", "A man drew a house with a pen."),
    # těžké: rozhodne jen význam
    ("Muž má psa. Nesl tašku.", "He carried a bag."),
    ("Žena vidí dítě. Auto veze.", None),
    ("Kočka vidí psa. Žena koupila auto. Jí jablko.", "She eats an apple."),
    ("Dítě vidí auto. Auto vidí dítě.", "The car sees the child."),
    ("Žena koupila vejce.", "A woman bought eggs."),
    ("Učitel koupil chléb. Má psa. Pes jí chléb.", "The dog eats the bread."),
]

if __name__ == "__main__":
    spravne = celkem = 0
    for text, cekam in PRIPADY:
        if cekam is None:
            continue
        _, a, _, pozn = preloz(text)[-1]
        celkem += 1
        spravne += a == cekam
        znacka = "OK " if a == cekam else "!! "
        nejiste = " [hlásí nejistotu]" if any("NEJIST" in p for p in pozn) else ""
        print(f"{znacka}{text}\n    → {a}{nejiste}" + ("" if a == cekam else f"\n    má být: {cekam}"))
    print(f"\n{spravne}/{celkem}")
