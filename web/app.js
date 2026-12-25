"use strict";
// Webová verze Slovíček (libovolný pár z 8 jazyků). Bez knihoven, funguje offline (sw.js).
// Data generuje nastroje/web-data.py, texty rozhraní jsou v i18n.js.

const JAZYKY = ["cs", "de", "en", "it", "fr", "es", "ru", "hi", "ko"];
const HLAS = { cs: "cs-CZ", de: "de-DE", en: "en-GB", it: "it-IT", fr: "fr-FR", es: "es-ES", ru: "ru-RU", hi: "hi-IN", ko: "ko-KR" };

// ── přepis hangulu (revidovaná romanizace) — stejný algoritmus jako prepis.py ──
const POCATKY = "g,kk,n,d,tt,r,m,b,pp,s,ss,,j,jj,ch,k,t,p,h".split(",");
const SAMOHL = "a,ae,ya,yae,eo,e,yeo,ye,o,wa,wae,oe,yo,u,wo,we,wi,yu,eu,ui,i".split(",");
const KONCE = ",g,kk,gs,n,nj,nh,d,l,lg,lm,lb,ls,lt,lp,lh,m,b,bs,s,ss,ng,j,ch,k,t,p,h".split(",");
const ZNI = { "": "", g: "k", kk: "k", gs: "k", n: "n", nj: "n", nh: "n", d: "t", l: "l", lg: "k", lm: "m", lb: "l", ls: "l",
  lt: "l", lp: "p", lh: "l", m: "m", b: "p", bs: "p", s: "t", ss: "t", ng: "ng", j: "t", ch: "t", k: "k", t: "t", p: "p", h: "t" };
const VAZANI = { g: ["", "g"], kk: ["", "kk"], gs: ["k", "s"], n: ["", "n"], nj: ["n", "j"], nh: ["", "n"], d: ["", "d"],
  l: ["", "r"], lg: ["l", "g"], lm: ["l", "m"], lb: ["l", "b"], ls: ["l", "s"], lt: ["l", "t"], lp: ["l", "p"], lh: ["", "r"],
  m: ["", "m"], b: ["", "b"], bs: ["p", "s"], s: ["", "s"], ss: ["", "ss"], ng: ["ng", ""], j: ["", "j"], ch: ["", "ch"],
  k: ["", "k"], t: ["", "t"], p: ["", "p"], h: ["", ""] };
const PRIDECH = { g: "k", d: "t", b: "p", j: "ch" };
function spojSlabiky(konec, pocatek, samohlaska) {
  if (!konec) return ["", pocatek];
  if (pocatek === "") {
    let [zustane, prejde] = VAZANI[konec];
    if (samohlaska === "i" && (prejde === "d" || prejde === "t")) prejde = prejde === "d" ? "j" : "ch";
    return [zustane, prejde];
  }
  if (["h", "nh", "lh"].includes(konec) && pocatek in PRIDECH) return [{ h: "", nh: "n", lh: "l" }[konec], PRIDECH[pocatek]];
  const zni = ZNI[konec];
  if (pocatek === "h" && ["k", "t", "p"].includes(zni)) return ["", zni];
  if (pocatek === "n" || pocatek === "m") {
    if (zni === "l" && pocatek === "n") return ["l", "l"];
    return [{ k: "ng", t: "n", p: "m" }[zni] || zni, pocatek];
  }
  if (pocatek === "r") {
    if (zni === "l" || zni === "n") return ["l", "l"];
    return [{ k: "ng", p: "m", t: "n" }[zni] || zni, "n"];
  }
  return [zni, pocatek];
}
const prepis = text => text.replace(/[가-힣]+/g, slovo => {
  let vysledek = "", konec = "";
  [...slovo].forEach((znak, i) => {
    const kod = znak.charCodeAt(0) - 0xAC00;
    let pocatek = POCATKY[Math.floor(kod / 588)];
    const samohlaska = SAMOHL[Math.floor(kod % 588 / 28)];
    if (i) [konec, pocatek] = spojSlabiky(konec, pocatek, samohlaska);
    vysledek += konec + pocatek + samohlaska;
    konec = KONCE[kod % 28];
  });
  return vysledek + ZNI[konec];
});

const $ = s => document.querySelector(s);
const obsah = $("#obsah"), napoveda = $("#napoveda"), titulek = $("#titulek"), pocitadlo = $("#pocitadlo");

// ── nastavení a úložiště ─────────────────────────────────────────
const ulozeno = JSON.parse(localStorage.getItem("slovicka") || "{}");
const mojeRec = navigator.language.slice(0, 2);
const nast = Object.assign({ zdroj: JAZYKY.includes(mojeRec) ? mojeRec : "en",
                             sada: "obecne", poradi: "cil", pocet: 30, pauza: 3, zvuk: true }, ulozeno);
if (!JAZYKY.includes(nast.cil) || nast.cil === nast.zdroj) nast.cil = nast.zdroj === "en" ? "cs" : "en";
const uloz = () => localStorage.setItem("slovicka", JSON.stringify(nast));
const t = k => T[nast.zdroj][k] || k;
const cil = () => nast.cil;
const nazev = (j, v = nast.zdroj) => {
  const n = new Intl.DisplayNames([v], { type: "language" }).of(j);
  return n.charAt(0).toLocaleUpperCase(v) + n.slice(1);
};
// text do karty; u korejštiny s přepisem pod hangulem
const sPrepisem = s => esc(s) + (cil() === "ko" && prepis(s) !== s ? `<span class="prepis">[${esc(prepis(s))}]</span>` : "");
const par = () => `${cil()}-${nast.zdroj}`;
const seznamId = klic => new Set(JSON.parse(localStorage.getItem(klic) || "[]"));
const ulozSeznam = (klic, mnozina) => localStorage.setItem(klic, JSON.stringify([...mnozina]));
const neznama = () => seznamId(`neznama:${par()}`);

const cache = {};
function nacti(cesta) {
  if (!cache[cesta]) {
    cache[cesta] = fetch(`data/${cesta}.json`, { cache: "no-cache" }).then(r => {
      if (!r.ok) throw new Error(r.status);
      return r.json();
    });
    cache[cesta].catch(() => delete cache[cesta]);
  }
  return cache[cesta];
}
// [[id, cíl, mateřština, věta cíle, překlad věty, sada], …]; jen pojmy se slovem v obou jazycích
async function nactiSlova() {
  const [c, z] = [cil(), nast.zdroj];
  const [sc, sz, vc, vz] = await Promise.all(
    [`slova/${c}`, `slova/${z}`, `vety/${c}`, `vety/${z}`].map(nacti));
  return Object.keys(sc).flatMap(sada => Object.entries(sc[sada]).filter(([id]) => sz[sada][id])
    .map(([id, slovo]) => [id, slovo, sz[sada][id], vc[id] || "", vz[id] || "", sada]));
}

const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const michej = a => { for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; };

// ── zvuk (Web Speech) ────────────────────────────────────────────
let hlasy = [];
const nactiHlasy = () => {
  const pred = hlasy.length;
  hlasy = speechSynthesis.getVoices();
  if (hlasy.length !== pred && document.querySelector("#start")) menu();   // hlasy se načtou až po startu
};
if ("speechSynthesis" in window) { nactiHlasy(); speechSynthesis.onvoiceschanged = nactiHlasy; }
const maHlas = j => hlasy.some(h => h.lang.toLowerCase().startsWith(j));
function mluv(text, jazyk) {
  return new Promise(hotovo => {
    if (!nast.zvuk || !("speechSynthesis" in window) || !text || !maHlas(jazyk)) return hotovo();
    // „/“ (málo/trochu) by hlas přečetl jako „lomeno“ → čárka = krátká pauza
    const u = new SpeechSynthesisUtterance(text.replace(/\s*\/\s*/g, ", "));
    u.lang = HLAS[jazyk];
    const h = hlasy.find(x => x.lang.replace("_", "-").toLowerCase() === HLAS[jazyk].toLowerCase())
           || hlasy.find(x => x.lang.toLowerCase().startsWith(jazyk));
    if (h) u.voice = h;
    u.onend = u.onerror = () => hotovo();
    speechSynthesis.speak(u);
  });
}
const ticho = () => "speechSynthesis" in window && speechSynthesis.cancel();
const upozorneniHlas = () => {
  if (!nast.zvuk) return "";
  const chybi = [cil(), nast.zdroj].filter(j => !maHlas(j));
  return chybi.length ? `<div class="upozorneni">${esc(t("bez_hlasu").replace("%s", chybi.map(j => nazev(j)).join(", ")))}</div>` : "";
};

// ── obecná obrazovka ─────────────────────────────────────────────
let uklid = () => {};
let klavesy = () => {};
function obrazovka(nadpis, html, napovedaText = "", zpet = true) {
  uklid(); uklid = () => {}; klavesy = () => {}; ticho();
  titulek.textContent = nadpis;
  obsah.innerHTML = html;
  napoveda.textContent = napovedaText;
  $("#domu").hidden = !zpet;
  pocitadlo.textContent = "";
  window.scrollTo(0, 0);
}
$("#domu").onclick = () => menu();
document.addEventListener("keydown", e => {
  if (e.ctrlKey || e.metaKey || e.altKey || /INPUT|TEXTAREA/.test(e.target.tagName)) return;
  klavesy(e);
});

// ── menu ─────────────────────────────────────────────────────────
function volba(nazev, hodnoty, aktualni, popisky, pri) {
  const el = document.createElement("div");
  el.className = "volba";
  hodnoty.forEach(h => {
    const b = document.createElement("button");
    b.textContent = popisky[h];
    b.setAttribute("aria-pressed", h === aktualni);
    b.onclick = () => pri(h);
    el.appendChild(b);
  });
  return el;
}

let index = null;                       // které páry mají slovosled a gramatiku
function menu() {
  if (!index) nacti("index").then(i => { index = i; if (document.querySelector("#start")) menu(); });
  document.documentElement.lang = nast.zdroj;
  document.title = t("app");
  obrazovka(t("app"), `
    ${upozorneniHlas()}
    <label class="pole">${esc(t("jaz_ja"))}</label><div id="v-zdroj"></div>
    <label class="pole">${esc(t("uci"))}</label><div id="v-cil"></div>
    <label class="pole">${esc(t("sada"))}</label><div id="v-sada"></div>
    <label class="pole">${esc(t("poradi"))}</label><div id="v-poradi"></div>
    <label class="pole">${esc(t("zvuk"))}</label><div id="v-zvuk"></div>
    <label class="pole">${esc(t("pocet"))} <input id="pocet" type="number" min="1" max="500" value="${nast.pocet}">
      &nbsp; ${esc(t("pauza"))} <input id="pauza" type="number" min="0" max="30" step="0.5" value="${nast.pauza}"></label>
    <div class="mrizka" id="start"></div>`, "", false);
  const dosad = (id, el) => $(id).replaceWith(el);
  // mateřština se nabízí ve své vlastní řeči, aby ji našel i ten, kdo aktuálnímu rozhraní nerozumí
  dosad("#v-zdroj", volba("zdroj", JAZYKY, nast.zdroj, Object.fromEntries(JAZYKY.map(j => [j, nazev(j, j)])),
    j => { if (j === nast.cil) nast.cil = nast.zdroj; nast.zdroj = j; uloz(); menu(); }));
  dosad("#v-cil", volba("cil", JAZYKY.filter(j => j !== nast.zdroj), nast.cil,
    Object.fromEntries(JAZYKY.map(j => [j, nazev(j)])), j => { nast.cil = j; uloz(); menu(); }));
  dosad("#v-sada", volba("sada", ["obecne", "golf", "vse"], nast.sada,
    { obecne: t("s_obecne"), golf: t("s_golf"), vse: t("s_vse") }, s => { nast.sada = s; uloz(); menu(); }));
  dosad("#v-poradi", volba("poradi", ["cil", "zdroj"], nast.poradi,
    { cil: t("p_cil"), zdroj: t("p_zdroj") }, p => { nast.poradi = p; uloz(); menu(); }));
  dosad("#v-zvuk", volba("zvuk", ["1", "0"], nast.zvuk ? "1" : "0",
    { 1: t("zap"), 0: t("vyp") }, z => { nast.zvuk = z === "1"; uloz(); menu(); }));
  $("#pocet").onchange = e => { nast.pocet = Math.max(1, +e.target.value || 30); uloz(); };
  $("#pauza").onchange = e => { nast.pauza = Math.max(0, +e.target.value || 0); uloz(); };
  const n = neznama().size;
  const polozky = [
    ["start_i", "hlavni", () => spust(false)], ["start_p", "", () => pasivni()],
    ["start_n", "", () => spust(true)],
  ];
  if (index?.sl.includes(par())) polozky.push(["start_s", "", () => slovosled()]);
  if (index?.gr.includes(par())) polozky.push(["start_g", "", () => gramatika()]);
  polozky.forEach(([k, trida, fn]) => {
    const b = document.createElement("button");
    b.className = trida;
    b.textContent = t(k) + (k === "start_n" ? ` (${n})` : "");
    b.onclick = fn;
    $("#start").appendChild(b);
  });
  if (localStorage.getItem("chybne")) {
    const b = document.createElement("button");
    b.textContent = t("exp");
    b.onclick = exportChybnych;
    $("#start").appendChild(b);
  }
}

function exportChybnych() {
  const radky = JSON.parse(localStorage.getItem("chybne") || "[]").map(r => r.join("\t")).join("\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([radky + "\n"], { type: "text/tab-separated-values" }));
  a.download = "chybne.tsv";
  a.click();
}

// ── výběr slov ───────────────────────────────────────────────────
async function vyberSlova(jenNeznama) {
  const vsechna = await nactiSlova();
  const sady = nast.sada === "vse" ? ["obecne", "golf"] : [nast.sada];
  let slova = vsechna.filter(s => sady.includes(s[5]));
  if (jenNeznama) {
    const n = neznama();
    slova = vsechna.filter(s => n.has(s[0]));
    return michej(slova);
  }
  return michej(slova).slice(0, nast.pocet);
}

// ── interaktivní režim ───────────────────────────────────────────
async function spust(jenNeznama) {
  obrazovka(t("app"), `<p>${esc(t("nacitam"))}</p>`);
  let slova;
  try { slova = await vyberSlova(jenNeznama); } catch { return obrazovka(t("app"), `<p>${esc(t("chyba"))}</p>`); }
  if (!slova.length) return obrazovka(t("app"), `<p>${esc(t("nic_neznama"))}</p>`);
  kolo(slova, 1);
}

function kolo(slova, cisloKola) {
  const pozn = neznama();
  let i = 0, odhaleno = false, ukazano = null, davka = 0;
  const spatne = [];
  const prehraj = async casti => {
    const d = davka;                       // jiná karta nebo Znovu → zbytek se nečte
    for (const [text, jazyk] of casti) if (d === davka) await mluv(text, jazyk);
  };
  const jednoKolo = () => {
    const [id, slCil, slZdroj, vCil, vZdroj] = slova[i];
    const prvniCil = nast.poradi === "cil";
    const prvni = prvniCil ? [slCil, cil()] : [slZdroj, nast.zdroj];
    const druhy = prvniCil ? [slZdroj, nast.zdroj] : [slCil, cil()];
    davka++; uklid(); ticho();
    titulek.textContent = `${t("kolo")} ${cisloKola}`;
    pocitadlo.textContent = `${i + 1}/${slova.length}`;
    obsah.innerHTML = `
      <div class="karta">
        <div class="stitek">${esc(nazev(prvni[1]))}${odhaleno ? " → " + esc(nazev(druhy[1])) : ""}</div>
        <div class="slovo">${sPrepisem(prvni[0])}</div>
        <div class="preklad ${odhaleno ? "" : "skryto"}">${odhaleno ? sPrepisem(druhy[0]) : "…"}</div>
        ${odhaleno && vCil ? `<div class="veta">${sPrepisem(vCil)}</div><div class="veta-pr">${esc(vZdroj)}</div>` : ""}
      </div>
      <div class="akce">
        ${odhaleno ? `<button class="znam" data-a="znam">${esc(t("znam"))}</button>
                      <button class="neznam" data-a="neznam">${esc(t("neznam"))}</button>
                      <button data-a="znovu">${esc(t("znovu"))}</button>
                      <button data-a="chybna">${esc(t("chybna"))}</button>`
                   : `<button class="hlavni" data-a="ukaz">${esc(t("ukaz"))}</button>
                      <button data-a="znovu">${esc(t("znovu"))}</button>`}
        <button data-a="konec">${esc(t("konec"))}</button>
      </div>`;
    napoveda.textContent = t("nap_karta");
    obsah.querySelectorAll("button").forEach(b => b.onclick = () => akce(b.dataset.a));
    if (!odhaleno) mluv(prvni[0], prvni[1]);
    ukazano = { prvni, druhy, vCil };
  };
  const odhal = () => {
    odhaleno = true; jednoKolo();
    return prehraj([ukazano.druhy, [ukazano.vCil, cil()]]);
  };
  const dalsi = () => { i++; odhaleno = false; i < slova.length ? jednoKolo() : konecKola(); };
  const akce = a => {
    const [id] = slova[i];
    if (a === "ukaz") return odhal();
    if (a === "konec") return menu();
    if (a === "znovu") {
      jednoKolo();                         // před odhalením tím přečte zadání
      return odhaleno ? prehraj([ukazano.prvni, ukazano.druhy, [ukazano.vCil, cil()]]) : null;
    }
    if (!odhaleno) return odhal();
    if (a === "chybna") return oznacChybnou(slova[i]);
    if (a === "znam") { pozn.delete(id); ulozSeznam(`neznama:${par()}`, pozn); }
    if (a === "neznam") { pozn.add(id); ulozSeznam(`neznama:${par()}`, pozn); spatne.push(slova[i]); }
    dalsi();
  };
  const konecKola = () => {
    uklid(); ticho();
    if (!spatne.length) {
      obrazovka(t("app"), `<div class="karta"><p>${esc(t("vyborne"))}</p></div>
        <button class="hlavni" id="ok">${esc(t("menu"))}</button>`);
      $("#ok").onclick = menu;
      return;
    }
    obrazovka(t("app"), `<div class="karta"><p>${esc(t("opakovat").replace("%s", spatne.length))}</p>
      <div class="akce"><button class="hlavni" id="ano">${esc(t("ano"))}</button><button id="ne">${esc(t("ne"))}</button></div></div>`);
    $("#ano").onclick = () => kolo(michej(spatne.slice()), cisloKola + 1);
    $("#ne").onclick = menu;
    klavesy = e => { if (e.key === "Enter") $("#ano").click(); else if (e.key === "n" || e.key === "q") menu(); };
  };
  jednoKolo();
  klavesy = e => {
    if (e.key === "Enter") return akce(odhaleno ? "znam" : "ukaz");
    if (e.key === " ") { e.preventDefault(); return akce(odhaleno ? "znovu" : "ukaz"); }
    if (e.key === "n") return akce("neznam");
    if (e.key === "z") return akce("znovu");
    if (e.key === "x") return akce("chybna");
    if (e.key === "q" || e.key === "Escape") return menu();
  };
}

function oznacChybnou(s) {
  if (!s[3]) { alert(t("bez_vety")); return; }
  const seznam = JSON.parse(localStorage.getItem("chybne") || "[]");
  if (!seznam.some(r => r[1] === s[0] && r[0] === par())) seznam.push([par(), s[0], nast.zdroj, s[3], s[4]]);
  localStorage.setItem("chybne", JSON.stringify(seznam));
  napoveda.textContent = t("oznaceno");
}

// ── pasivní poslech ──────────────────────────────────────────────
async function pasivni() {
  obrazovka(t("app"), `<p>${esc(t("nacitam"))}</p>`);
  let slova;
  try { slova = await vyberSlova(false); } catch { return obrazovka(t("app"), `<p>${esc(t("chyba"))}</p>`); }
  let i = 0, bezi = true, zrusit = false, znovu = false, preruseni = 0, probudit = () => {};
  const ceka = ms => new Promise(r => { const x = setTimeout(r, ms); probudit = () => { clearTimeout(x); r(); }; });
  const jdi = async () => {
    for (; i < slova.length && !zrusit; i++) {
      const [, slCil, slZdroj, vCil, vZdroj] = slova[i];
      const prvniCil = nast.poradi === "cil";
      const [a, ja, b, jb] = prvniCil ? [slCil, cil(), slZdroj, nast.zdroj] : [slZdroj, nast.zdroj, slCil, cil()];
      pocitadlo.textContent = `${i + 1}/${slova.length}`;
      obsah.innerHTML = `<div class="karta"><div class="stitek">${esc(nazev(ja))} → ${esc(nazev(jb))}</div>
        <div class="slovo">${sPrepisem(a)}</div><div class="preklad">${sPrepisem(b)}</div>
        ${vCil ? `<div class="veta">${sPrepisem(vCil)}</div><div class="veta-pr">${esc(vZdroj)}</div>` : ""}</div>
        <div class="akce"><button id="p-pauza">${esc(t("pauza_b"))}</button>
        <button id="p-znovu">${esc(t("znovu"))}</button><button id="p-konec">${esc(t("konec"))}</button></div>`;
      $("#p-pauza").onclick = prepniPauzu; $("#p-znovu").onclick = zopakuj; $("#p-konec").onclick = menu;
      const kroky = [() => mluv(a, ja), () => ceka(nast.pauza * 500),
                     () => mluv(b, jb), () => ceka(nast.pauza * 500)];
      if (vCil) kroky.push(() => mluv(vCil, cil()), () => ceka(nast.pauza * 1000));
      for (let k = 0; k < kroky.length && !zrusit && !znovu;) {
        if (!bezi) { await new Promise(r => { probudit = r; }); continue; }
        const pred = preruseni;
        await kroky[k]();
        if (pred === preruseni) k++;       // přerušený krok se zopakuje
      }
      if (znovu) { znovu = false; i--; }   // i++ cyklu vrátí totéž slovíčko
    }
    if (!zrusit) obrazovka(t("app"), `<div class="karta"><p>${esc(t("hotovo"))}</p></div><button class="hlavni" id="ok">${esc(t("menu"))}</button>`),
      $("#ok").onclick = menu;
  };
  const prepniPauzu = () => {
    bezi = !bezi;
    $("#p-pauza").textContent = bezi ? t("pauza_b") : t("dal_b");
    if (!bezi) { preruseni++; ticho(); }
    probudit();
  };
  const zopakuj = () => { znovu = true; bezi = true; preruseni++; ticho(); probudit(); };
  uklid = () => { zrusit = true; bezi = true; preruseni++; probudit(); };
  klavesy = e => {
    if (e.key === " ") { e.preventDefault(); prepniPauzu(); }
    else if (e.key === "q" || e.key === "Escape") menu();
    else if (e.key === "z") zopakuj();
  };
  napoveda.textContent = t("nap_pas");
  jdi();
}

// ── slovosled ────────────────────────────────────────────────────
async function slovosled() {
  obrazovka(t("sl_nadpis"), `<p>${esc(t("nacitam"))}</p>`);
  let sl;
  try { sl = await nacti(`sl/${par()}`); } catch { return obrazovka(t("sl_nadpis"), `<p>${esc(t("chyba"))}</p>`); }
  const vety = michej(sl.slice());
  let i = 0, odhaleno = false;
  const ukaz = () => {
    const [id, tvar, zdroj, veta, dosl] = vety[i];
    pocitadlo.textContent = `${i + 1}/${vety.length}`;
    obsah.innerHTML = `<div class="karta"><div class="stitek">${esc(t("sl_tvar"))}: ${esc(tvar)}</div>
      <div class="slovo">${esc(zdroj)}</div>
      ${odhaleno ? `<div class="preklad">${sPrepisem(veta)}</div><div class="veta-pr">${esc(t("sl_dosl"))}: ${esc(dosl)}</div>`
                 : `<div class="preklad skryto">…</div>`}</div>
      <div class="akce">${odhaleno ? `<button class="znam" data-a="d">${esc(t("dalsi"))}</button>
        <button data-a="z">${esc(t("znovu"))}</button>` : `<button class="hlavni" data-a="u">${esc(t("ukaz"))}</button>`}
        <button data-a="q">${esc(t("konec"))}</button></div>`;
    obsah.querySelectorAll("button").forEach(b => b.onclick = () => akce(b.dataset.a));
    if (odhaleno) mluv(veta, cil());
  };
  const akce = a => {
    if (a === "q") return menu();
    if (a === "u") { odhaleno = true; return ukaz(); }
    if (a === "z") { ticho(); return ukaz(); }
    i++; odhaleno = false;
    i < vety.length ? ukaz() : (obrazovka(t("sl_nadpis"), `<div class="karta"><p>${esc(t("hotovo"))}</p></div><button class="hlavni" id="ok">${esc(t("menu"))}</button>`),
      $("#ok").onclick = menu);
  };
  titulek.textContent = t("sl_nadpis");
  klavesy = e => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); akce(odhaleno ? "d" : "u"); }
    else if (e.key === "z") akce("z");
    else if (e.key === "q" || e.key === "Escape") menu();
  };
  napoveda.textContent = t("nap_karta");
  ukaz();
}

// ── gramatika ────────────────────────────────────────────────────
async function gramatika(k = null) {
  obrazovka(t("gr_nadpis"), `<p>${esc(t("nacitam"))}</p>`);
  let gr;
  try { gr = await nacti(`gr/${par()}`); } catch { return obrazovka(t("gr_nadpis"), `<p>${esc(t("chyba"))}</p>`); }
  if (k === null) {
    obrazovka(`${t("gr_nadpis")} – ${t("obsah")}`, `<div class="kapitoly">${gr.map((c, j) =>
      `<button data-k="${j}">${esc(c[0])}</button>`).join("")}</div>`);
    obsah.querySelectorAll("button").forEach(b => b.onclick = () => gramatika(+b.dataset.k));
    return;
  }
  obrazovka(gr[k][0], `<div class="text"><h2>${esc(gr[k][0])}</h2>${gr[k][1]}</div>
    <div class="nav"><button id="g-pred" ${k ? "" : "disabled"}>${esc(t("pred"))}</button>
      <button id="g-obs">${esc(t("obsah"))}</button>
      <button id="g-po" ${k < gr.length - 1 ? "" : "disabled"}>${esc(t("po"))}</button></div>`);
  $("#g-pred").onclick = () => gramatika(k - 1);
  $("#g-po").onclick = () => gramatika(k + 1);
  $("#g-obs").onclick = () => gramatika();
  klavesy = e => {
    if (e.key === "ArrowLeft" && k) gramatika(k - 1);
    else if (e.key === "ArrowRight" && k < gr.length - 1) gramatika(k + 1);
    else if (e.key === "o") gramatika();
    else if (e.key === "q" || e.key === "Escape") menu();
  };
}

if ("serviceWorker" in navigator && location.protocol.startsWith("http")) navigator.serviceWorker.register("sw.js");
menu();
