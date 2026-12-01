#!/usr/bin/env python3
"""
video-hi-en.py — natočí video pro YouTube: hindština ↔ angličtina ve všech variantách
procvičování (intro, interaktivní, --swap, --bez-frazi, --neznama, pasivní, gramatika `gr`,
opačný směr).

Nahrává monitor (výchozí DP-2) přes wf-recorder i se zvukem. Nad každou ukázkou svítí
titulek s příkazem. Ve spodní části monitoru se zobrazují stisky kláves (showmethekey).

Klávesy se posílají přes virtuální klávesnici /dev/uinput (ne wtype) – jen tu vidí
libinput, ze kterého čte showmethekey. Uživatel musí být ve skupině `input`.

Použití:
  nastroje/video-hi-en.py                    # všechny ukázky → ~/Videos/jazyky-hi-en-<datum>.mp4
  nastroje/video-hi-en.py --bez-nahravani    # zkouška bez záznamu
  nastroje/video-hi-en.py --scena intro,swap # jen vybrané ukázky
  nastroje/video-hi-en.py --seznam           # vypíše názvy ukázek
  nastroje/video-hi-en.py --test-klaves      # jen overlay a pár kláves (kontrola umístění)

Během nahrávání nesahej na klávesnici ani myš. Před každou klávesou se ověří fokus
správného okna (jinak se klávesa neodešle). Neznámá slovíčka, chybné fráze a nastavení
se zálohují a po skončení vrátí. Rozložení klávesnice se přepne na US a vrátí.

Vyžaduje: niri, wf-recorder, pactl, showmethekey (volitelně), python-gobject (titulky),
projekt Jazyky (slovicka.sh), internet (hindský hlas edge-tts).
"""

import argparse
import fcntl
import json
import os
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

JAZYKY_ADR = Path(__file__).resolve().parent.parent
SPOUSTEC = JAZYKY_ADR / "slovicka.sh"
NASTAVENI = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "slovicka" / "nastaveni"
CHYBNE = JAZYKY_ADR / "fraze" / "chybne.tsv"
NEZNAMA = JAZYKY_ADR / "neznama"
# Titulky oken aplikace podle jazyka rozhraní (locale/<kód>.tsv: app, app + " – " + gr.nazev)
OKNA = {"hi": ("शब्द", "शब्द – व्याकरण"), "en": ("Vocabulary", "Vocabulary – Grammar")}
OVERLAY_APPID = "one.alynx.showmethekey"

# ── Virtuální klávesnice (/dev/uinput, jen stdlib) ───────────────
EV_SYN, EV_KEY = 0, 1
KODY = {"Return": 28, "space": 57, "n": 49, "z": 44, "x": 45, "q": 16, "Down": 108, "Up": 103,
        "Escape": 1, "Right": 106, "Left": 105, "o": 24}
UI_SET_EVBIT, UI_SET_KEYBIT = 0x40045564, 0x40045565
UI_DEV_SETUP, UI_DEV_CREATE, UI_DEV_DESTROY = 0x405C5503, 0x5501, 0x5502


class Klavesnice:
    def __init__(self) -> None:
        try:
            self.fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        except OSError as e:
            sys.exit(f"/dev/uinput nejde otevřít ({e}) – uživatel musí být ve skupině input")
        fcntl.ioctl(self.fd, UI_SET_EVBIT, EV_KEY)
        for kod in KODY.values():
            fcntl.ioctl(self.fd, UI_SET_KEYBIT, kod)
        # struct uinput_setup: input_id (bustype, vendor, product, version), name[80], ff_effects_max
        nastaveni = struct.pack("<HHHH80sI", 0x03, 0x1209, 0x7777, 1, b"jazyky-video-klavesnice", 0)
        fcntl.ioctl(self.fd, UI_DEV_SETUP, nastaveni)
        fcntl.ioctl(self.fd, UI_DEV_CREATE)
        time.sleep(1.0)               # compositor a libinput si zařízení musí všimnout

    def _udalost(self, typ: int, kod: int, hodnota: int) -> None:
        # nativní velikosti (bez "<"): struct input_event má na 64bit 24 B
        os.write(self.fd, struct.pack("llHHi", 0, 0, typ, kod, hodnota))

    def stisk(self, jmeno: str, drzeni: float = 0.08) -> None:
        kod = KODY[jmeno]
        self._udalost(EV_KEY, kod, 1)
        self._udalost(EV_SYN, 0, 0)
        time.sleep(drzeni)
        self._udalost(EV_KEY, kod, 0)
        self._udalost(EV_SYN, 0, 0)

    def zavri(self) -> None:
        try:
            fcntl.ioctl(self.fd, UI_DEV_DESTROY)
        finally:
            os.close(self.fd)


# ── Okna (niri) ──────────────────────────────────────────────────
def niri_json(*arg: str):
    r = subprocess.run(["niri", "msg", "-j", *arg], capture_output=True, text=True)
    try:
        return json.loads(r.stdout or "null")
    except json.JSONDecodeError:
        return None


def niri_akce(*arg: str) -> None:
    subprocess.run(["niri", "msg", "action", *arg], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def okna() -> list[dict]:
    return niri_json("windows") or []


def fokus() -> str:
    return (niri_json("focused-window") or {}).get("title", "")


def zamer(titulek: str) -> bool:
    """Dá fokus oknu s tímto titulkem. Vrací True, když ho okno má."""
    if fokus() == titulek:
        return True
    okno = next((o for o in okna() if o.get("title") == titulek), None)
    if okno is None:
        return False
    for _ in range(3):
        niri_akce("focus-window", "--id", str(okno["id"]))
        time.sleep(0.4)
        if fokus() == titulek:
            return True
    return False


def cekej_fokus(titulek: str, limit: float = 40) -> bool:
    konec = time.time() + limit
    while time.time() < konec:
        if zamer(titulek):
            return True
        time.sleep(0.25)
    print(f"  ! okno „{titulek}“ se neobjevilo nebo nemá fokus (fokus: „{fokus()}“)", file=sys.stderr)
    return False


def cekej_zavreni(titulek: str, limit: float = 20) -> None:
    konec = time.time() + limit
    while time.time() < konec and any(o.get("title") == titulek for o in okna()):
        time.sleep(0.3)


PROCESY_CTENI = {"piper", "mpv", "edge-tts", "espeak-ng", "ffmpeg", "sleep"}
SKRIPTY_APLIKACE = (b"slovicka-interaktivni.sh", b"slovicka-pasivni.sh")


def cte_se() -> bool:
    """True, když aplikace právě čte (pod jejím skriptem běží piper/mpv/… nebo sleep pauzy).
    Smyčkové mpv (šum) a mpv s --length (hudba intra) se nepočítají."""
    rodic, cmd, jmeno = {}, {}, {}
    for d in Path("/proc").iterdir():
        if not d.name.isdigit():
            continue
        try:
            stat = (d / "stat").read_text()
            cmd[d.name] = (d / "cmdline").read_bytes()
        except OSError:
            continue
        jmeno[d.name] = stat[stat.index("(") + 1:stat.rindex(")")]
        rodic[d.name] = stat[stat.rindex(")") + 2:].split()[1]
    koreny = {p for p, c in cmd.items() if any(s in c for s in SKRIPTY_APLIKACE)}
    for p, j in jmeno.items():
        if j not in PROCESY_CTENI or (j == "mpv" and (b"--loop" in cmd[p] or b"--length" in cmd[p])):
            continue
        predek, krok = rodic.get(p), 0
        while predek and predek != "1" and krok < 30:
            if predek in koreny:
                return True
            predek, krok = rodic.get(predek), krok + 1
    return False


def cekej_doceteni(minimum: float, ticho: float = 0.6, limit: float = 40) -> None:
    """Počká aspoň `minimum` s a pak, až aplikace dočte – aby klávesa neusekla větu."""
    time.sleep(minimum)
    konec, posledni = time.time() + limit, time.time()
    while time.time() < konec:
        if cte_se():
            posledni = time.time()
        elif time.time() - posledni >= ticho:
            return
        time.sleep(0.1)
    print("  ! aplikace nedočetla v časovém limitu", file=sys.stderr)


# ── Titulek nad ukázkou (dítě: malé plovoucí okno GTK) ───────────
def okno_titulku(text: str) -> None:
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    from gi.repository import Gdk, Gio, Gtk
    app = Gtk.Application(flags=Gio.ApplicationFlags.NON_UNIQUE)

    def start(app):
        css = Gtk.CssProvider()
        css.load_from_data(
            b"window, window.background { background: transparent; }"
            b"label { background: rgba(7,30,34,0.93); color: #ffd166; padding: 14px 34px;"
            b" border-radius: 14px; font-family: monospace; font-size: 30px; font-weight: bold; }")
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        okno = Gtk.Window(application=app, decorated=False, resizable=False, title="jazyky-titulek")
        okno.set_child(Gtk.Label(label=text, justify=Gtk.Justification.CENTER))
        okno.present()

    app.connect("activate", start)
    app.run([])


# ── Režie ────────────────────────────────────────────────────────
class Rezie:
    def __init__(self, args) -> None:
        self.args = args
        self.env = dict(os.environ, SLOVICKA_ZOOM=str(args.zoom), SLOVICKA_POZADI="ne",
                        SLOVICKA_INTRO_DELKA=str(args.intro_delka), SLOVICKA_INTRO_PAUZA="2")
        self.zaloha = Path(tempfile.mkdtemp(prefix="video-hi-en-"))
        self.kl: Klavesnice | None = None
        self.overlay: subprocess.Popen | None = None
        self.nahravani: subprocess.Popen | None = None
        self.titulek: subprocess.Popen | None = None
        self.puvodni_rozlozeni: int | None = None
        self.soubor = Path()
        self.app, self.app_gr = OKNA["hi"]

    # --- klávesy ---
    def klavesa(self, *klavesy: str, pauza: float = 0.0, okno: str | None = None) -> bool:
        assert self.kl is not None
        okno = okno or self.app
        for k in klavesy:
            if not zamer(okno):              # fokus má jiné okno → neposílat
                print(f"  ! klávesa {k} neodeslána – fokus má „{fokus()}“", file=sys.stderr)
                return False
            self.kl.stisk(k)
            if pauza:
                time.sleep(pauza)
        return True

    # --- spuštění aplikace a titulek ---
    def spust(self, popis: str, *argumenty: str, bez_sumu: bool = True) -> None:
        self.zrus_titulek()
        self.titulek = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--titulek", popis],
                                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL)
        self.umisti("jazyky-titulek", nahore=True)
        subprocess.Popen([str(SPOUSTEC), *argumenty, *(["--bez-sumu"] if bez_sumu else [])], env=self.env,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)

    def zrus_titulek(self) -> None:
        if self.titulek and self.titulek.poll() is None:
            self.titulek.terminate()
            self.titulek.wait(timeout=5)
        self.titulek = None

    def umisti(self, titulek: str, nahore: bool = False, limit: float = 10) -> None:
        """Přesune malé plovoucí okno (titulek) na horní okraj monitoru, na střed."""
        konec = time.time() + limit
        while time.time() < konec:
            o = next((o for o in okna() if o.get("title") == titulek), None)
            if o:
                sirka = o["layout"]["window_size"][0]
                niri_akce("move-window-to-monitor", "--id", str(o["id"]), self.args.monitor)
                niri_akce("move-floating-window", "--id", str(o["id"]),
                          "-x", str(max((self.sirka_mon - sirka) // 2, 0)), "-y", "40" if nahore else "0")
                return
            time.sleep(0.2)

    # --- showmethekey ---
    def spust_overlay(self) -> None:
        if not self.args.klavesy and not self.args.test_klaves:
            return
        if not shutil.which("showmethekey-gtk"):
            print("! showmethekey-gtk není nainstalovaný – klávesy se nezobrazí", file=sys.stderr)
            return
        niri_akce("focus-monitor", self.args.monitor)
        self.overlay = subprocess.Popen(["showmethekey-gtk", "-A", "-C"], stdin=subprocess.DEVNULL,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        konec, okno = time.time() + 15, None
        while time.time() < konec and okno is None:
            okno = next((o for o in okna() if o.get("app_id") == OVERLAY_APPID), None)
            time.sleep(0.3)
        if okno is None:
            print("! okno showmethekey se neobjevilo", file=sys.stderr)
            return
        sirka, vyska = min(1400, self.sirka_mon - 200), 150
        i = str(okno["id"])
        niri_akce("move-window-to-monitor", "--id", i, self.args.monitor)
        niri_akce("move-window-to-floating", "--id", i)
        niri_akce("set-window-width", "--id", i, str(sirka))
        niri_akce("set-window-height", "--id", i, str(vyska))
        time.sleep(0.5)
        niri_akce("move-floating-window", "--id", i, "-x", str((self.sirka_mon - sirka) // 2),
                  "-y", str(self.vyska_mon - vyska - 30))

    def zastav_overlay(self) -> None:
        if self.overlay and self.overlay.poll() is None:
            self.overlay.terminate()
        subprocess.run(["pkill", "-f", "showmethekey-cli"], stderr=subprocess.DEVNULL)

    # --- ukázky ---
    def interaktivni(self, argumenty: list[str], popis: str, kroky: list) -> None:
        self.spust(popis, *argumenty)
        if not cekej_fokus(self.app):
            return
        for krok in kroky:
            if krok[0] == "ceka":          # ("ceka", minimum) – počkat na dočtení
                cekej_doceteni(krok[1])
            elif krok[0] == "spi":
                time.sleep(krok[1])
            else:
                self.klavesa(krok[0])
        cekej_zavreni(self.app)
        self.zrus_titulek()
        time.sleep(1.0)

    def sc_intro(self) -> None:
        d = self.args.intro_delka + 2 + 1
        self.spust("jaz en --z hi -l hi --intro   ·   intro picture + music",
                   "en", "--z", "hi", "--locale", "hi", "--orig", "--intro")
        if not cekej_fokus(self.app, limit=60):
            return
        time.sleep(d)                       # obrázek s hudbou + pauza
        cekej_doceteni(4)
        self.klavesa("Return")
        cekej_doceteni(3)
        self.klavesa("q")
        cekej_zavreni(self.app)
        self.zrus_titulek()
        time.sleep(1.0)

    def sc_interaktivni(self) -> None:
        self.interaktivni(["en", "--z", "hi", "--locale", "hi", "--orig"],
                          "jaz en --z hi -l hi --orig\nHindi speaker learns English: English first, then Hindi",
                          [("ceka", 4), ("Return",),            # znám
                           ("ceka", 3), ("n",),                  # neznám (uloží se do neznámých)
                           ("spi", 3), ("space",),               # pauza uprostřed čtení
                           ("spi", 2.5), ("space",),             # pokračovat
                           ("ceka", 1), ("n",),
                           ("ceka", 3), ("Return",),
                           ("ceka", 3), ("q",)])

    def sc_swap(self) -> None:
        self.interaktivni(["en", "--z", "hi", "--locale", "hi", "--swap"],
                          "jaz en --z hi -l hi --swap\nHindi first, recall the English",
                          [("ceka", 4), ("z",),                  # zopakovat
                           ("ceka", 4), ("x",),                  # označit chybnou frázi
                           ("ceka", 2), ("Return",),
                           ("ceka", 3), ("n",),
                           ("ceka", 3), ("q",)])

    def sc_bez_frazi(self) -> None:
        self.interaktivni(["en", "--z", "hi", "--locale", "hi", "--orig", "--bez-frazi"],
                          "jaz en --z hi -l hi --bez-frazi\nWords only, no example sentences",
                          [("ceka", 3), ("Return",), ("ceka", 2), ("Return",), ("ceka", 2), ("q",)])

    def sc_neznama(self) -> None:
        if not (NEZNAMA / "hi-en.txt").exists():
            print("! neznama/hi-en.txt chybí (po sc_interaktivni by vznikl) – ukázka přeskočena",
                  file=sys.stderr)
            return
        self.interaktivni(["en", "--z", "hi", "--locale", "hi", "--orig", "--neznama"],
                          "jaz en --z hi -l hi --neznama\nPractice only the words you marked unknown",
                          [("ceka", 4), ("Return",), ("ceka", 3), ("Return",), ("ceka", 3), ("q",)])

    def sc_pasivni(self) -> None:
        self.spust("jaz --pasivni en --z hi -l hi\nPassive listening (hands-free)",
                   "--pasivni", "en", "--z", "hi", "--locale", "hi", "--orig", "-n", "3")
        if cekej_fokus(self.app, limit=40):
            cekej_doceteni(14, ticho=2.0)        # konec až v pauze mezi slovíčky
            self.klavesa("q")
            cekej_zavreni(self.app)
        self.zrus_titulek()
        time.sleep(1.0)

    def sc_pasivni_swap(self) -> None:
        self.spust("jaz --pasivni en --z hi -l hi --swap\nPassive listening: Hindi first, then English",
                   "--pasivni", "en", "--z", "hi", "--locale", "hi", "--swap", "-n", "3")
        if cekej_fokus(self.app, limit=40):
            cekej_doceteni(14, ticho=2.0)
            self.klavesa("q")
            cekej_zavreni(self.app)
        self.zrus_titulek()
        time.sleep(1.0)

    def sc_gramatika(self) -> None:
        self.spust("jaz gr en --z hi -l hi\nGrammar overview: English for Hindi speakers",
                   "gr", "en", "--z", "hi", "--locale", "hi", bez_sumu=False)
        if not cekej_fokus(self.app_gr, limit=40):
            return
        time.sleep(4)
        for _ in range(2):                      # další kapitoly
            self.klavesa("Right", okno=self.app_gr)
            time.sleep(4)
        self.klavesa("space", okno=self.app_gr)      # další stránka kapitoly
        time.sleep(3)
        self.klavesa("o", okno=self.app_gr)          # obsah
        time.sleep(2)
        for _ in range(6):
            self.klavesa("Down", okno=self.app_gr)
            time.sleep(0.6)
        self.klavesa("Return", okno=self.app_gr)     # otevřít vybranou kapitolu
        time.sleep(5)
        self.klavesa("q", okno=self.app_gr)
        cekej_zavreni(self.app_gr)
        self.zrus_titulek()
        time.sleep(1.0)

    def sc_opacne(self) -> None:
        self.app, self.app_gr = OKNA["en"]            # rozhraní anglicky
        self.interaktivni(["hi", "--z", "en", "--locale", "en", "--orig"],
                          "jaz hi --z en\nThe other way: an English speaker learns Hindi",
                          [("ceka", 4), ("Return",), ("ceka", 3), ("n",), ("ceka", 3), ("q",)])

    SCENY = {"intro": ("sc_intro", "intro obrázek s hudbou + interaktivní ukázka"),
             "interaktivni": ("sc_interaktivni", "en s hindským rozhraním (--z hi), klávesy Enter/n/mezera"),
             "swap": ("sc_swap", "--swap: hindsky první, klávesy z (znovu) a x (chybná fráze)"),
             "bez-frazi": ("sc_bez_frazi", "jen slovíčka bez vzorových vět"),
             "neznama": ("sc_neznama", "jen neznámá slovíčka z předchozí ukázky"),
             "pasivni": ("sc_pasivni", "pasivní poslech, anglicky první"),
             "pasivni-swap": ("sc_pasivni_swap", "pasivní poslech, hindsky první"),
             "gramatika": ("sc_gramatika", "přehled gramatiky: angličtina pro hindsky mluvící (gr, hindské rozhraní)"),
             "opacne": ("sc_opacne", "opačný směr: anglicky mluvící se učí hindsky (rozhraní anglicky)")}

    # --- nahrávání, záloha, úklid ---
    def nahravej(self) -> None:
        cil = Path(self.args.vystup).expanduser()
        cil.mkdir(parents=True, exist_ok=True)
        self.soubor = cil / f"jazyky-hi-en-{datetime.now():%Y%m%d-%H%M}.mp4"
        prikaz = ["wf-recorder", "-y", "-o", self.args.monitor, "-f", str(self.soubor)]
        if not self.args.bez_zvuku:
            sink = subprocess.run(["pactl", "get-default-sink"], capture_output=True, text=True).stdout.strip()
            if sink:
                prikaz.append(f"--audio={sink}.monitor")
        self.nahravani = subprocess.Popen(prikaz, stdout=subprocess.DEVNULL,
                                          stderr=open(self.zaloha / "wf-recorder.log", "w"))
        time.sleep(2)
        if self.nahravani.poll() is not None:
            sys.exit(f"wf-recorder skončil hned – viz {self.zaloha / 'wf-recorder.log'}")
        print(f"● Nahrávám {self.args.monitor} → {self.soubor}")

    def zastav_nahravani(self) -> None:
        if self.nahravani and self.nahravani.poll() is None:
            time.sleep(1.5)
            self.nahravani.send_signal(signal.SIGINT)
            try:
                self.nahravani.wait(timeout=30)
            except subprocess.TimeoutExpired:
                self.nahravani.kill()
            print(f"■ Uloženo: {self.soubor}")

    def zalohuj(self) -> None:
        for zdroj, cil in ((NASTAVENI, "nastaveni"), (CHYBNE, "chybne.tsv")):
            if zdroj.exists():
                shutil.copy2(zdroj, self.zaloha / cil)
        if NEZNAMA.exists():
            shutil.copytree(NEZNAMA, self.zaloha / "neznama")

    def obnov(self) -> None:
        for cil, zaloha in ((NASTAVENI, "nastaveni"), (CHYBNE, "chybne.tsv")):
            if (self.zaloha / zaloha).exists():
                shutil.copy2(self.zaloha / zaloha, cil)
            elif zaloha == "chybne.tsv":
                cil.unlink(missing_ok=True)
        shutil.rmtree(NEZNAMA, ignore_errors=True)
        if (self.zaloha / "neznama").exists():
            shutil.copytree(self.zaloha / "neznama", NEZNAMA)

    def rozlozeni_us(self) -> None:
        r = niri_json("keyboard-layouts") or {}
        self.puvodni_rozlozeni = r.get("current_idx")
        names = r.get("names", [])
        us = next((i for i, n in enumerate(names) if "US" in n), 0)
        if self.puvodni_rozlozeni != us:
            niri_akce("switch-layout", str(us))

    def natoc(self, sceny: list[str]) -> None:
        o = (niri_json("outputs") or {}).get(self.args.monitor, {}).get("logical") or {}
        self.sirka_mon, self.vyska_mon = o.get("width", 1920), o.get("height", 1080)
        try:
            self.zalohuj()
            self.rozlozeni_us()
            self.kl = Klavesnice()               # před showmethekey, ať zařízení uvidí
            self.spust_overlay()
            niri_akce("focus-monitor", self.args.monitor)
            if self.args.test_klaves:
                self.test_klaves()
                return
            if not self.args.bez_nahravani:
                self.nahravej()
            for s in sceny:
                print(f"▶ {s}")
                self.app, self.app_gr = OKNA["hi"]
                getattr(self, self.SCENY[s][0])()
        finally:
            self.zrus_titulek()
            self.zastav_nahravani()
            self.zastav_overlay()
            if self.kl:
                self.kl.zavri()
            if self.puvodni_rozlozeni is not None:
                niri_akce("switch-layout", str(self.puvodni_rozlozeni))
            self.obnov()
            shutil.rmtree(self.zaloha, ignore_errors=True)

    def test_klaves(self) -> None:
        """Otevře titulkové okno a pošle pár kláves – ověření overlaye (screenshot si udělej sám)."""
        self.spust("test kláves", "en", "--z", "hi", "--locale", "hi", "--orig")
        if cekej_fokus(self.app):
            cekej_doceteni(4)
            self.klavesa("space", "space", "Return", pauza=0.8)
            time.sleep(3)
            self.klavesa("q")
        cekej_zavreni(self.app)


def kontrola(args) -> None:
    potreba = ["niri", "pactl"] + ([] if args.bez_nahravani or args.test_klaves else ["wf-recorder"])
    chybi = [p for p in potreba if not shutil.which(p)]
    if chybi:
        sys.exit(f"Chybí: {', '.join(chybi)}")
    if f"({args.monitor})" not in subprocess.run(["niri", "msg", "outputs"], capture_output=True,
                                                 text=True).stdout:
        sys.exit(f"Monitor {args.monitor} není připojený.")
    try:
        import gi  # noqa: F401
    except ImportError:
        sys.exit("Chybí python-gobject (titulky).")


def main() -> None:
    if len(sys.argv) == 3 and sys.argv[1] == "--titulek":      # dítě: titulkové okno
        okno_titulku(sys.argv[2])
        return
    p = argparse.ArgumentParser(description="Video hindština ↔ angličtina: všechny varianty procvičování")
    p.add_argument("--scena", default=",".join(Rezie.SCENY),
                   help="ukázky v pořadí, čárkou (výchozí všechny; --seznam je vypíše)")
    p.add_argument("--seznam", action="store_true", help="vypíše názvy ukázek")
    p.add_argument("--monitor", default="DP-2", help="nahrávaný výstup (výchozí DP-2)")
    p.add_argument("--vystup", default="~/Videos", help="složka pro video (výchozí ~/Videos)")
    p.add_argument("--zoom", type=float, default=1.3, help="zvětšení okna aplikace (výchozí 1.3)")
    p.add_argument("--intro-delka", type=float, default=10, help="délka intro obrázku v s (výchozí 10)")
    p.add_argument("--klavesy", action="store_true", help="zobrazovat stisky kláves dole (showmethekey)")
    p.add_argument("--bez-zvuku", action="store_true", help="nahrávat bez zvuku")
    p.add_argument("--bez-nahravani", action="store_true", help="zkouška bez záznamu")
    p.add_argument("--test-klaves", action="store_true", help="jen ověřit overlay kláves")
    args = p.parse_args()
    if args.seznam:
        for k, (_, popis) in Rezie.SCENY.items():
            print(f"{k:14} {popis}")
        return
    sceny = [s.strip() for s in args.scena.split(",") if s.strip()]
    neznama = [s for s in sceny if s not in Rezie.SCENY]
    if neznama:
        sys.exit(f"Neznámá ukázka: {', '.join(neznama)} (viz --seznam)")
    kontrola(args)
    print("Za 3 s začínám – nesahej na klávesnici ani myš (Ctrl+C = přerušit).")
    time.sleep(3)
    try:
        Rezie(args).natoc(sceny)
    except KeyboardInterrupt:
        print("\nPřerušeno.")


if __name__ == "__main__":
    main()
