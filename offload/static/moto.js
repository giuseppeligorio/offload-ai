'use strict';
/* Movimento dell'interfaccia, senza librerie.
   Ogni animazione parte da ciò che si vede in quel momento e si può interrompere: nessuna blocca i clic.
   Con «Riduci movimento» attivo nel sistema restano solo brevi dissolvenze. */
const Moto = (() => {
  const calmo = matchMedia('(prefers-reduced-motion: reduce)');
  // Molla senza rimbalzo, campionata per l'easing linear() del browser.
  const MOLLA = (() => {
    const w = 9, f = t => 1 - (1 + w * t) * Math.exp(-w * t), fine = f(1);
    const curva = 'linear(' + Array.from({ length: 25 }, (_, i) => (f(i / 24) / fine).toFixed(4)).join(',') + ')';
    return CSS.supports('transition-timing-function', curva) ? curva : 'cubic-bezier(.22,1,.36,1)';
  })();
  const pausa = ms => new Promise(r => setTimeout(r, ms));
  const vista = n => { const s = getComputedStyle(n); return { transform: s.transform, opacity: s.opacity }; };
  function anima(n, da, a, durata = 420, altro = {}) {
    if (calmo.matches) { da = { opacity: da.opacity ?? 1 }; a = { opacity: a.opacity ?? 1 }; durata = 150; }
    n.moto?.cancel();
    const x = n.animate([da, a], { duration: durata, easing: MOLLA, fill: 'backwards', ...altro });
    n.moto = x; x.finished.catch(() => {}); return x;
  }
  const FERMO = { transform: 'none', opacity: 1 };

  function mostra(n) {
    const da = n.hidden ? { transform: 'scale(.94) translateY(-4px)', opacity: 0 } : vista(n);
    n.hidden = false; anima(n, da, FERMO, 320);
  }
  function nascondi(n) {
    const x = anima(n, vista(n), { transform: 'scale(.96) translateY(-3px)', opacity: 0 }, 180, { fill: 'forwards' });
    x.finished.then(() => { n.hidden = true; x.cancel(); }, () => {});
  }
  function scorri(n, verso) { anima(n, { transform: `translateX(${verso * 28}px)`, opacity: 0 }, FERMO, 420); }

  // La finestra nasce dal pulsante che l'ha aperta.
  function apri(f, da) {
    const r = f.getBoundingClientRect();
    const dx = da ? da.x + da.width / 2 - (r.x + r.width / 2) : 0, dy = da ? da.y + da.height / 2 - (r.y + r.height / 2) : 12;
    const scala = da ? Math.max(0.12, Math.min(0.9, da.width / r.width)) : 0.96;
    anima(f, { transform: `translate(${dx}px,${dy}px) scale(${scala})`, opacity: 0 }, FERMO, 480);
  }
  // Il messaggio sale dal campo in cui è stato scritto.
  function sali(n, da) {
    const a = n.getBoundingClientRect(), b = da.getBoundingClientRect();
    anima(n, { transform: `translateY(${b.top - a.top}px) scale(.97)`, opacity: 0.2 }, FERMO, 460);
  }
  // Il testo è già controllato e completo: qui compare soltanto, in meno di un secondo.
  function scrivi(p, dopo = []) {
    const testo = p.textContent, parole = testo.split(/(?<=\s)/), passo = Math.min(38, 620 / parole.length);
    const pezzi = parole.map(w => Object.assign(document.createElement('span'), { textContent: w }));
    p.replaceChildren(...pezzi);
    const ultima = pezzi.map((s, i) => { s.className = 'parola'; return anima(s, { transform: 'translateY(6px)', opacity: 0 }, FERMO, 360, { delay: i * passo }); }).pop();
    ultima?.finished.then(() => { p.textContent = testo; }, () => {});
    dopo.forEach((n, i) => anima(n, { transform: 'translateY(8px) scale(.97)', opacity: 0 }, FERMO, 420, { delay: parole.length * passo + 80 + i * 60 }));
  }
  // Una copia della scheda resta sullo schermo mentre sotto arriva la successiva.
  function stacca(n) {
    const r = n.getBoundingClientRect(), c = n.cloneNode(true);
    c.removeAttribute('id'); c.inert = true; c.setAttribute('aria-hidden', 'true'); c.classList.add('copia');
    Object.assign(c.style, { left: r.x + 'px', top: r.y + 'px', width: r.width + 'px', height: r.height + 'px' });
    document.body.append(c); return c;
  }
  function vola(c, giorno) {
    const a = c.getBoundingClientRect(), b = giorno?.getBoundingClientRect();
    if (calmo.matches || !b || b.bottom < 0 || b.top > innerHeight) return togli(c).then(() => giorno && batti(giorno));
    const dx = b.x + b.width / 2 - (a.x + a.width / 2), dy = b.y + b.height / 2 - (a.y + a.height / 2), scala = b.width / a.width;
    // Le due direzioni hanno tempi diversi: il percorso si incurva, come un oggetto lanciato.
    const x = c.animate([
      { transform: 'none', opacity: 1, borderRadius: '18px', easing: 'cubic-bezier(.45,0,.55,1)' },
      { transform: `translate(${dx * 0.42}px,${dy * 0.2 - 26}px) scale(${scala + (1 - scala) * 0.42})`, opacity: 1, offset: 0.5, easing: 'cubic-bezier(.3,0,.2,1)' },
      { transform: `translate(${dx}px,${dy}px) scale(${scala})`, opacity: 0.25 }], { duration: 620, fill: 'forwards' });
    return x.finished.then(() => { c.remove(); batti(giorno); }, () => c.remove());
  }
  function togli(c) {
    const x = anima(c, FERMO, { transform: 'translateY(26px) scale(.96)', opacity: 0 }, 260, { fill: 'forwards' });
    return x.finished.then(() => c.remove(), () => c.remove());
  }
  // Il giorno risponde quando la scheda arriva.
  function batti(n) { if (!calmo.matches) n.animate([{ transform: 'scale(1)' }, { transform: 'scale(1.38)', offset: 0.35 }, { transform: 'scale(1)' }], { duration: 460, easing: 'ease-out' }); }
  function cambia(n, testo) { n.textContent = testo; anima(n, { transform: 'translateY(7px)', opacity: 0 }, FERMO, 300); }
  function numero(n, v) {
    const prima = Number(n.textContent); if (prima === v) return;
    n.textContent = v; anima(n, { transform: `translateY(${v > prima ? 9 : -9}px)`, opacity: 0 }, FERMO, 360);
  }

  // Elenco con chiave: chi resta scivola al suo posto, chi arriva entra, chi va via svanisce.
  function elenco(ul, voci, chiave, crea, vuoto) {
    const prima = new Map([...ul.children].filter(n => n.dataset.k).map(n => [n.dataset.k, { n, y: n.getBoundingClientRect().top }]));
    const primaVolta = !ul.dataset.pronto; ul.dataset.pronto = '1';
    const nodi = voci.map(v => {
      const k = chiave(v), firma = new Date().toDateString() + JSON.stringify(v), vecchio = prima.get(k);
      if (vecchio?.n.firma === firma) return vecchio.n;
      const n = crea(v); n.dataset.k = k; n.firma = firma; return n;
    });
    if (!nodi.length && vuoto) nodi.push(Object.assign(document.createElement('li'), { className: 'vuota', textContent: vuoto }));
    ul.replaceChildren(...nodi);
    nodi.forEach((n, i) => {
      const v = prima.get(n.dataset.k);
      if (!v) anima(n, { transform: 'translateY(-10px) scale(.97)', opacity: 0 }, FERMO, 420, { delay: primaVolta ? Math.min(i, 8) * 35 : 0 });
      else { const d = v.y - n.getBoundingClientRect().top; if (Math.abs(d) > 1) anima(n, { transform: `translateY(${d}px)` }, { transform: 'none' }, 420); }
    });
  }
  return { mostra, nascondi, scorri, apri, sali, scrivi, cambia, numero, elenco, pausa, stacca, vola, togli };
})();
