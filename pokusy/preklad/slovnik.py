"""Slovník pokusu. Jména: cs tvary (1.p, 4.p, 7.p) × číslo, en, de."""

# rod: ma = mužský životný, mi = neživotný, f, n
# cs: (1sg, 4sg, 7sg, 1pl, 4pl, 7pl)
# de: (člen, sg, sg v 4. a 3. pádě, pl, pl ve 3. pádě)
PODSTATNA = [
    ("ma", "muž muže mužem muži muže muži", "man men", "der Mann Mann Männer Männern"),
    ("ma", "učitel učitele učitelem učitelé učitele učiteli", "teacher teachers", "der Lehrer Lehrer Lehrer Lehrern"),
    ("ma", "kamarád kamaráda kamarádem kamarádi kamarády kamarády", "friend friends", "der Freund Freund Freunde Freunden"),
    ("ma", "student studenta studentem studenti studenty studenty", "student students", "der Student Studenten Studenten Studenten"),
    ("ma", "pes psa psem psi psy psy", "dog dogs", "der Hund Hund Hunde Hunden"),
    ("f", "žena ženu ženou ženy ženy ženami", "woman women", "die Frau Frau Frauen Frauen"),
    ("f", "učitelka učitelku učitelkou učitelky učitelky učitelkami", "teacher teachers", "die Lehrerin Lehrerin Lehrerinnen Lehrerinnen"),
    ("f", "kamarádka kamarádku kamarádkou kamarádky kamarádky kamarádkami", "friend friends", "die Freundin Freundin Freundinnen Freundinnen"),
    ("f", "kočka kočku kočkou kočky kočky kočkami", "cat cats", "die Katze Katze Katzen Katzen"),
    ("f", "kniha knihu knihou knihy knihy knihami", "book books", "das Buch Buch Bücher Büchern"),
    ("f", "růže růži růží růže růže růžemi", "rose roses", "die Rose Rose Rosen Rosen"),
    ("f", "tužka tužku tužkou tužky tužky tužkami", "pencil pencils", "der Bleistift Bleistift Bleistifte Bleistiften"),
    ("f", "taška tašku taškou tašky tašky taškami", "bag bags", "die Tasche Tasche Taschen Taschen"),
    ("mi", "dopis dopis dopisem dopisy dopisy dopisy", "letter letters", "der Brief Brief Briefe Briefen"),
    ("mi", "dům dům domem domy domy domy", "house houses", "das Haus Haus Häuser Häusern"),
    ("mi", "chléb chléb chlebem chleby chleby chleby", "loaf loaves", "das Brot Brot Brote Broten"),
    ("mi", "stůl stůl stolem stoly stoly stoly", "table tables", "der Tisch Tisch Tische Tischen"),
    ("n", "auto auto autem auta auta auty", "car cars", "das Auto Auto Autos Autos"),
    ("n", "vejce vejce vejcem vejce vejce vejci", "egg eggs", "das Ei Ei Eier Eiern"),
    ("n", "jablko jablko jablkem jablka jablka jablky", "apple apples", "der Apfel Apfel Äpfel Äpfeln"),
    ("n", "víno víno vínem vína vína víny", "wine wines", "der Wein Wein Weine Weinen"),
    ("n", "pero pero perem pera pera pery", "pen pens", "der Stift Stift Stifte Stiften"),
    ("n", "dítě dítě dítětem děti děti dětmi", "child children", "das Kind Kind Kinder Kindern"),
]

# cs: 3sg 3pl příčestí-kmen(bez -l) infinitiv ; dokonavé: přítomný tvar = budoucnost
# en: inf 3sg minulý ; de: 3sg 3pl příčestí infinitiv
SLOVESA = [
    (False, "čte čtou čet číst", "read reads read", "liest lesen gelesen lesen"),
    (False, "píše píšou psa psát", "write writes wrote", "schreibt schreiben geschrieben schreiben"),
    (False, "vidí vidí vidě vidět", "see sees saw", "sieht sehen gesehen sehen"),
    (False, "nese nesou nes nést", "carry carries carried", "trägt tragen getragen tragen"),
    (False, "má mají mě mít", "have has had", "hat haben gehabt haben"),
    (False, "hledá hledají hleda hledat", "seek seeks sought", "sucht suchen gesucht suchen"),
    (False, "jí jedí jed jíst", "eat eats ate", "isst essen gegessen essen"),
    (False, "pije pijí pi pít", "drink drinks drank", "trinkt trinken getrunken trinken"),
    (False, "kreslí kreslí kresli kreslit", "draw draws drew", "zeichnet zeichnen gezeichnet zeichnen"),
    (True, "koupí koupí koupi koupit", "buy buys bought", "kauft kaufen gekauft kaufen"),
    (True, "prodá prodají proda prodat", "sell sells sold", "verkauft verkaufen verkauft verkaufen"),
    (True, "přečte přečtou přečet přečíst", "read reads read", "liest lesen gelesen lesen"),
]
