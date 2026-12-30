'use strict';
// Il testo dei documenti entra nella pagina solo come testo, mai come HTML: un PDF ostile non può eseguire nulla.
const $ = s => document.querySelector(s);
function el(tag, attributi = {}, ...figli) {
  const nodo = document.createElement(tag);
  for (const [k, v] of Object.entries(attributi)) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) nodo.addEventListener(k.slice(2), v);
    else if (k === 'class') nodo.className = v;
    else if (k in nodo && k !== 'list') nodo[k] = v;
    else nodo.setAttribute(k, v);
  }
  nodo.append(...figli.flat().filter(f => f != null && f !== false));
  return nodo;
}
const FIGURE = {
  foglio: 'M7 3.5h7l4 4V19a1.5 1.5 0 0 1-1.5 1.5h-9.500A1.500 1.500 0 0 1 5.500 19V5A1.500 1.500 0 0 1 7 3.500ZM13.500 3.500V8H18',
  calendario: 'M6 5.500h12A1.500 1.500 0 0 1 19.500 7v11.500A1.500 1.500 0 0 1 18 20H6a1.500 1.500 0 0 1-1.500-1.500V7A1.500 1.500 0 0 1 6 5.500ZM4.500 10h15M8.500 3.500v3.500M15.500 3.500v3.500',
  spunta: 'm7 12.500 3.500 3.500L17 9' };
function icona(nome) {
  const NS = 'http://www.w3.org/2000/svg', s = document.createElementNS(NS, 'svg'), p = document.createElementNS(NS, 'path');
  s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('class', 'ico'); s.setAttribute('aria-hidden', 'true'); p.setAttribute('d', FIGURE[nome]); s.append(p); return s;
}
const giorno = iso => new Date(iso.slice(0, 10) + 'T00:00');
const it = iso => giorno(iso).toLocaleDateString('it-IT', { day: 'numeric', month: 'long', year: 'numeric' });
const breve = iso => giorno(iso).toLocaleDateString('it-IT');
const isoLocale = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const oggi = () => giorno(isoLocale(new Date()));
const TIPI = { ASSOLUTA: 'Data fissa', RELATIVA: 'Termine da un evento', CONDIZIONATA: 'Solo se accade qualcosa', RICORRENTE: 'Si ripete', RINNOVO_TACITO: 'Rinnovo automatico' };
const CATEGORIE = { disdetta: 'Disdetta o recesso', pagamento: 'Pagamento', adempimento: 'Adempimento', altro: 'Altro' };
const DOCUMENTI = { contratto: 'Contratto', bolletta: 'Bolletta', polizza: 'Polizza', lettera: 'Lettera', altro: 'Altro' };
const stato = { documenti: [], scadenze: [], info: null, mese: null, attivi: '' };

async function api(percorso, { metodo = 'GET', dati, sfondo, file } = {}) {
  const opzioni = { method: metodo, headers: sfondo ? { 'X-Sfondo': '1' } : {} };
  if (file) opzioni.body = file;
  else if (dati !== undefined) { opzioni.body = JSON.stringify(dati); opzioni.headers['Content-Type'] = 'application/json'; }
  let r;
  try { r = await fetch('/api/' + percorso, opzioni); }
  catch { throw new Error('Offload non risponde. Riavvia il programma e ricarica la pagina.'); }
  if (r.ok) return r.headers.get('content-type')?.includes('json') ? r.json() : r.blob();
  const corpo = await r.json().catch(() => ({}));
  if (r.status === 423 && percorso !== 'stato') { mostraAccesso(); }
  throw new Error(typeof corpo.detail === 'string' ? corpo.detail : 'Qualcosa non va nei dati inseriti. Controllali e riprova.');
}
function avvisa(testo, azione, durata = 3000) {
  const nodo = el('div', { class: 'avviso' }, el('span', {}, testo));
  if (azione) nodo.append(el('button', { onclick: () => { nodo.remove(); azione.fai(); } }, azione.nome));
  const lista = $('#avvisi');
  while (lista.children.length >= 3) lista.firstElementChild.remove();  // al massimo tre insieme: esce il più vecchio
  lista.append(nodo); Moto.mostra(nodo);
  setTimeout(() => { if (nodo.isConnected) { Moto.nascondi(nodo); setTimeout(() => nodo.remove(), 250); } }, durata);
}
const prova = f => async (...a) => { try { return await f(...a); } catch (e) { avvisa(e.message); } };
function scarica(blob, nome) {
  const a = el('a', { href: URL.createObjectURL(blob), download: nome });
  a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
function apriFinestra(contenuto, larga) {
  const f = $('#finestra'); f.className = larga ? 'larga' : ''; f.replaceChildren(contenuto);
  if (!f.open) { f.tabIndex = -1; f.showModal(); Moto.apri(f, origine); }
  if (document.activeElement?.matches('button,[type=checkbox]')) f.focus();  // niente contorno sul primo pulsante o sulla prima casella; con Tab ci si arriva comunque
}
let origine = null;  // il punto toccato per ultimo: le finestre nascono da lì e ci tornano
addEventListener('click', e => { origine = e.target.closest('button')?.getBoundingClientRect() ?? null; }, true);
const chiudi = () => { const f = $('#finestra'); if (f.open) f.close(); };
$('#finestra').addEventListener('click', e => { if (e.target === $('#finestra')) chiudi(); });

// --- accesso ---
async function mostraAccesso() {
  chiudi(); chiudiMenu(); $('#app').hidden = true; $('#accesso').hidden = false;
  for (const id of ['#messaggi', '#documenti', '#proposte', '#prossime', '#calendario', '#risultati']) $(id).replaceChildren();
  scelti.clear(); segnaScelti(); $('#risultati').hidden = true; Object.assign(stato, { documenti: [], scadenze: [], firma: '' });
  const s = stato.info = await api('stato'); const nuovo = !s.esiste;
  $('#testo-accesso').textContent = nuovo ? `Scegli una password di almeno ${s.minimo_passphrase} caratteri. Protegge i tuoi documenti, che restano solo su questo computer.` : 'I tuoi documenti sono bloccati. Inserisci la password.';
  $('#solo-creazione').hidden = !nuovo; $('#entra').textContent = nuovo ? 'Crea l\'archivio' : 'Sblocca';
  $('#usa-portachiavi').hidden = !s.portachiavi;
  $('#consigli').replaceChildren(
    ...(s.disco_cifrato === false ? [el('p', {}, 'La cifratura del disco è spenta. Ti consigliamo di attivarla: su Mac si chiama FileVault, in Impostazioni di Sistema > Privacy e sicurezza.')] : []),
    ...(s.cartella_sincronizzata ? [el('p', {}, `La cartella dei dati è sincronizzata con ${s.cartella_sincronizzata}: una copia cifrata finirà online.`)] : []));
  mostraPassword(false); $('#passphrase').focus();
}
function mostraPassword(si) {
  for (const id of ['#passphrase', '#ripeti']) $(id).type = si ? 'text' : 'password';
  const b = $('#mostra'), nome = si ? 'Nascondi la password' : 'Mostra la password';
  b.setAttribute('aria-pressed', si); b.setAttribute('aria-label', nome); b.title = nome;
}
$('#mostra').onclick = () => { mostraPassword($('#passphrase').type === 'password'); $('#passphrase').focus(); };
$('#modulo-accesso').addEventListener('submit', async e => {
  e.preventDefault(); const nuovo = !stato.info.esiste, passphrase = $('#passphrase').value;
  const errore = $('#errore-accesso'); errore.textContent = '';
  if (nuovo && passphrase.length < stato.info.minimo_passphrase) return errore.textContent = `Usa almeno ${stato.info.minimo_passphrase} caratteri.`;
  if (nuovo && passphrase !== $('#ripeti').value) return errore.textContent = 'Le due password non coincidono.';
  $('#entra').disabled = true; mostraPassword(false);
  try {
    await api(nuovo ? 'crea' : 'sblocca', { metodo: 'POST', dati: { passphrase, ricorda: $('#ricorda').checked } });
    await entra();
  } catch (err) { errore.textContent = err.message; }
  finally { $('#entra').disabled = false; $('#passphrase').value = $('#ripeti').value = ''; }
});
$('#usa-portachiavi').onclick = prova(async () => { await api('sblocca-portachiavi', { metodo: 'POST' }); await entra(); });
$('#blocca').onclick = prova(async () => { $('#blocca').classList.add('chiuso'); try { await Promise.all([api('blocca', { metodo: 'POST' }), Moto.pausa(260)]); await mostraAccesso(); } finally { $('#blocca').classList.remove('chiuso'); } });
function chiudiMenu() { if ($('#menu').hidden) return; $('#apri-menu').setAttribute('aria-expanded', 'false'); Moto.nascondi($('#menu')); }
$('#apri-menu').onclick = () => {
  if ($('#apri-menu').getAttribute('aria-expanded') === 'true') return chiudiMenu();
  $('#apri-menu').setAttribute('aria-expanded', 'true'); Moto.mostra($('#menu'));
};
async function entra() {
  $('#accesso').hidden = true; $('#app').hidden = false; vai('chat');
  await Promise.all([aggiorna(), caricaChat()]); vaiAlCollegamento();
}

// --- aggiornamento ---
async function aggiorna(sfondo) {
  const [info, documenti, scadenze] = await Promise.all([api('stato', { sfondo }), api('documenti', { sfondo }), api('scadenze', { sfondo })]);
  Object.assign(stato, { info, documenti, scadenze });
  Moto.numero($('#conteggio'), info.da_rivedere); $('#apri-inbox').classList.toggle('pieno', info.da_rivedere > 0);
  $('#locale').textContent = info.tutto_in_locale ? 'Tutto in locale' : 'Connessione esterna rilevata';
  $('#locale').classList.toggle('no', !info.tutto_in_locale); $('#allarme').hidden = info.tutto_in_locale;
  $('#locale').title = info.tutto_in_locale ? 'Offload è in ascolto solo su questo computer e non ha connessioni esterne' : info.connessioni_esterne.join(', ');
  const m = info.modello; $('#avviso-modello').hidden = m.attivo && !m.mancanti.length;
  $('#avviso-modello').textContent = !m.attivo ? 'Il modello locale non è in esecuzione: apri Ollama per usare la chat e caricare documenti. Scadenze e calendario funzionano comunque.' : m.mancanti.length ? `Manca un modello (${m.mancanti.join(', ')}). Ripeti l'installazione.` : '';
  $('#legale').textContent = info.avviso_legale;
  const firma = JSON.stringify([isoLocale(new Date()), documenti, scadenze]);
  if (firma !== stato.firma) { stato.firma = firma; disegnaDocumenti(); if (!modificaAperta()) disegnaProposte(); disegnaProssime(); disegnaCalendario(); }
}
const modificaAperta = () => !!$('#proposte form[data-aperto], #proposte input:focus');
setInterval(async () => {
  if ($('#app').hidden) return;
  try { await aggiorna(true); } catch (e) { if (!$('#app').hidden) { $('#avviso-modello').hidden = false; $('#avviso-modello').textContent = e.message; } }
}, 2500);

// --- documenti ---
function opzioni(select, valori, nomi) {
  const scelto = select.value, prima = select.options[0];
  select.replaceChildren(prima, ...valori.map(v => el('option', { value: v }, nomi?.[v] ?? String(v)))); select.value = valori.map(String).includes(scelto) ? scelto : '';
}
// L'ordine scelto resta su questo browser: è solo una preferenza, non dice nulla dei documenti.
const perNome = (a, b) => a.nome.localeCompare(b.nome, 'it', { numeric: true, sensitivity: 'base' });
// Ogni ordine: verso iniziale (1 crescente, -1 decrescente), come si chiamano i due versi, confronto.
// «Altro» e i documenti senza anno restano in fondo in entrambi i versi; a parità conta il nome, dalla A alla Z.
const ORDINI = {
  recenti: { inizio: -1, su: 'dal primo caricato', giu: "dall'ultimo caricato", confronta: (a, b, v) => v * a.caricato_il.localeCompare(b.caricato_il) },
  nome: { inizio: 1, su: 'dalla A alla Z', giu: 'dalla Z alla A', confronta: (a, b, v) => v * perNome(a, b) },
  tipo: { inizio: 1, su: 'dalla A alla Z', giu: 'dalla Z alla A', confronta: (a, b, v) => (a.tipo === 'altro') - (b.tipo === 'altro') || v * (DOCUMENTI[a.tipo] ?? '').localeCompare(DOCUMENTI[b.tipo] ?? '', 'it') || perNome(a, b) },
  anno: { inizio: -1, su: 'dal più vecchio', giu: 'dal più recente', confronta: (a, b, v) => !a.anno - !b.anno || v * ((a.anno ?? 0) - (b.anno ?? 0)) || perNome(a, b) },
};
function ordina(quale, verso = ORDINI[quale].inizio) {
  const o = ORDINI[quale], b = $('#verso');
  $('#ordine').value = quale; b.dataset.verso = verso;
  b.title = `Ordine ${verso > 0 ? 'crescente' : 'decrescente'}, ${verso > 0 ? o.su : o.giu}. Premi per invertirlo.`; b.setAttribute('aria-label', b.title);
}
function cambiaOrdine(quale, verso) {
  ordina(quale, verso);
  try { localStorage.setItem('ordine', `${quale} ${$('#verso').dataset.verso}`); } catch { /* vale solo per ora */ }
  disegnaDocumenti(); $('#colonna-documenti .scorre').scrollTop = 0;
}
ordina('recenti');
try { const [quale, verso] = (localStorage.getItem('ordine') ?? '').split(' '); if (Object.hasOwn(ORDINI, quale)) ordina(quale, Number(verso) || undefined); } catch { /* memoria del browser disattivata */ }
$('#ordine').onchange = e => cambiaOrdine(e.target.value);
$('#verso').onclick = () => cambiaOrdine($('#ordine').value, -$('#verso').dataset.verso);
// Selezione per eliminare più documenti insieme. Vale solo per quelli che si vedono: ciò che un filtro nasconde non resta selezionato.
const scelti = new Set();
let sceglibili = [];
function scegli(id) { if (!scelti.delete(id) && sceglibili.includes(id)) scelti.add(id); segnaScelti(); }
function segnaScelti() {
  for (const id of scelti) if (!sceglibili.includes(id)) scelti.delete(id);
  const n = scelti.size;
  $('#documenti').classList.toggle('sceglie', n > 0); $('#selezione').hidden = !n;
  for (const li of $('#documenti').children) {
    const si = scelti.has(li.dataset.k); li.classList.toggle('selezionato', si); li.querySelector('.cerchio')?.setAttribute('aria-checked', si);
  }
  if (n) $('#quanti').textContent = n === 1 ? '1 selezionato' : `${n} selezionati`;
  $('#scegli-tutti').disabled = n === sceglibili.length;
}
$('#scegli-tutti').onclick = () => { sceglibili.forEach(id => scelti.add(id)); segnaScelti(); };
$('#scegli-nessuno').onclick = () => { scelti.clear(); segnaScelti(); };
$('#elimina-scelti').onclick = () => eliminaScelti();
addEventListener('keydown', e => { if (e.key === 'Escape' && scelti.size && !$('#finestra').open && !e.target.matches('input,select,textarea')) { scelti.clear(); segnaScelti(); } });
function disegnaDocumenti() {
  const d = stato.documenti;
  opzioni($('#filtro-tipo'), [...new Set(d.map(x => x.tipo))].sort(), DOCUMENTI);
  opzioni($('#filtro-anno'), [...new Set(d.map(x => x.anno).filter(Boolean))].sort((a, b) => b - a));
  const tipo = $('#filtro-tipo').value, anno = $('#filtro-anno').value;
  const visti = d.filter(x => (!tipo || x.tipo === tipo) && (!anno || String(x.anno) === anno))
    .sort((a, b) => !!b.avanzamento - !!a.avanzamento || ORDINI[$('#ordine').value].confronta(a, b, Number($('#verso').dataset.verso)));  // quelli in lettura restano in cima
  Moto.elenco($('#documenti'), visti, x => x.id, x => {
    const a = x.avanzamento, nome = x.nome.replace(/\.pdf$/i, '');
    return el('li', { class: a ? 'lavora' : x.stato, onclick: e => { if (scelti.size && !e.target.closest('button')) scegli(x.id); } }, el('span', { class: 'pallino', 'aria-hidden': 'true' }),
      !a && el('button', { class: 'cerchio', role: 'checkbox', 'aria-checked': 'false', 'aria-label': `Seleziona ${nome}`, title: 'Seleziona', onclick: () => scegli(x.id) }), el('div', {},
      el('button', { class: 'nome', disabled: x.stato !== 'pronto', onclick: () => scelti.size ? scegli(x.id) : apriDocumento(x.id) }, nome),
      a ? [el('p', { class: 'tenue' }, `${a.fase[0].toUpperCase()}${a.fase.slice(1)}`), el('div', { class: 'fasi', role: 'img', 'aria-label': `Passo ${a.numero} di ${a.totale}` }, Array.from({ length: a.totale }, (_, i) => el('i', { class: i + 1 < a.numero ? 'fatta' : i + 1 === a.numero ? 'corre' : '' })))]
        : x.stato === 'errore' ? [el('p', { class: 'errore tenue' }, x.errore), el('button', { onclick: prova(async () => { await api(`documenti/${x.id}/riprova`, { metodo: 'POST' }); await aggiorna(); }) }, 'Riprova')]
        : el('p', { class: 'tenue' }, [DOCUMENTI[x.tipo], x.anno].filter(Boolean).join(', ')),
      x.avvisi.map(t => el('p', { class: 'media tenue' }, ' ' + t))),
      el('button', { class: 'menu', title: 'Altre azioni', 'aria-label': `Azioni per ${nome}`, onclick: () => menuDocumento(x) }, '⋯'));
  }, d.length ? 'Nessun documento con questi filtri.' : 'I tuoi PDF compaiono qui.');
  sceglibili = visti.filter(x => !x.avanzamento).map(x => x.id); segnaScelti();
  $('.filtri').hidden = $('#ordine').hidden = $('#verso').hidden = d.length < 2;
}
$('#filtro-tipo').onchange = $('#filtro-anno').onchange = disegnaDocumenti;
const carica = prova(async file => {
  if (!file.length) return;
  const f = new FormData(); for (const x of file) f.append('files', x);
  const esiti = await api('documenti', { metodo: 'POST', file: f });
  await aggiorna();
  const doppi = esiti.filter(e => e.doppione);
  for (const e of esiti.filter(e => !e.accettato && (!e.doppione || doppi.length < 3))) {
    const pronto = e.doppione && stato.documenti.find(d => d.id === e.doppione)?.stato === 'pronto';
    avvisa(`${e.nome}: ${e.motivo}`, pronto ? { nome: 'Apri', fai: () => apriDocumento(e.doppione) } : null);
  }
  if (doppi.length > 2) avvisa(`${doppi.length} documenti c'erano già, non li ho aggiunti di nuovo.`);
});
$('#aggiungi').onclick = () => $('#file').click();
$('#file').onchange = e => { carica([...e.target.files]); e.target.value = ''; };
addEventListener('dragover', e => { e.preventDefault(); document.body.classList.add('trascina'); });
addEventListener('dragleave', e => { if (!e.relatedTarget) document.body.classList.remove('trascina'); });
addEventListener('drop', e => { e.preventDefault(); document.body.classList.remove('trascina'); if (!$('#app').hidden) carica([...e.dataTransfer.files]); });
function menuDocumento(x) {
  apriFinestra(el('div', { class: 'dentro' }, el('h3', {}, x.nome),
    x.stato === 'pronto' && el('div', { class: 'campo' }, el('button', { onclick: prova(async () => { await api(`documenti/${x.id}/scansione-completa`, { metodo: 'POST' }); chiudi(); avvisa('Rileggo tutto il documento: può servire qualche minuto.'); await aggiorna(); }) }, 'Cerca altre scadenze'), el('span', { class: 'tenue' }, 'Analizza ogni paragrafo, anche quelli senza parole tipiche. È più lento.')),
    !x.avanzamento && !scelti.has(x.id) && el('button', { onclick: () => { chiudi(); scegli(x.id); } }, 'Seleziona'),
    el('button', { class: 'pericolo', disabled: !!x.avanzamento, onclick: () => eliminaDocumento(x) }, 'Elimina documento'),
    el('div', { class: 'azioni' }, el('button', { onclick: chiudi }, 'Chiudi'))));
}
const eliminaDocumento = prova(async x => {
  const r = await api(`documenti/${x.id}/riepilogo-eliminazione`);
  apriFinestra(el('div', { class: 'dentro' }, el('h3', {}, `Eliminare ${r.nome}?`),
    el('p', {}, `Verranno cancellati: il file originale, ${r.paragrafi} paragrafi, ${r.vettori} vettori di ricerca e ${r.scadenze} scadenze con i loro promemoria.`),
    el('p', {}, 'Non si può annullare.'),
    el('div', { class: 'azioni' }, el('button', { onclick: chiudi }, 'Tieni il documento'), el('button', { class: 'pericolo', onclick: prova(async () => { await api(`documenti/${x.id}`, { metodo: 'DELETE' }); chiudi(); avvisa('Documento eliminato.'); await aggiorna(); }) }, 'Elimina'))));
});

function eliminaScelti() {
  const docs = stato.documenti.filter(x => scelti.has(x.id)); if (!docs.length) return;
  if (docs.length === 1) return eliminaDocumento(docs[0]);
  const scadenze = stato.scadenze.filter(s => scelti.has(s.documento_id)).length;
  const si = el('button', { class: 'pericolo', onclick: prova(async () => {
    si.disabled = no.disabled = true; let fatti = 0; const rimasti = [];
    for (const x of docs) {
      si.textContent = `Elimino ${fatti + rimasti.length + 1} di ${docs.length}`;
      try { await api(`documenti/${x.id}`, { metodo: 'DELETE' }); fatti++; scelti.delete(x.id); } catch (e) { rimasti.push(`${x.nome}: ${e.message}`); }
    }
    chiudi(); await aggiorna();
    if (fatti) avvisa(fatti === 1 ? 'Documento eliminato.' : `${fatti} documenti eliminati.`);
    if (rimasti.length) avvisa(rimasti.length === 1 ? rimasti[0] : `${rimasti.length} documenti non sono stati eliminati. ${rimasti[0]}`);
  }) }, `Elimina ${docs.length} documenti`), no = el('button', { onclick: chiudi }, 'Tieni i documenti');
  apriFinestra(el('div', { class: 'dentro' }, el('h3', {}, `Eliminare ${docs.length} documenti?`),
    el('ul', { class: 'da-eliminare' }, docs.map(x => el('li', {}, x.nome))),
    el('p', {}, `Verranno cancellati i file originali${scadenze ? ` e ${scadenze === 1 ? 'una scadenza con i suoi promemoria' : `${scadenze} scadenze con i loro promemoria`}` : ''}. Non si può annullare.`),
    el('div', { class: 'azioni' }, no, si)));
}

// --- lettore con fonte evidenziata ---
const apriDocumento = prova(async (id, pagina = 1, paragrafo = null) => {
  const c = await api(`documenti/${id}/contenuto`);
  const disegna = (n, scelto) => {
    const scelti = [scelto].flat();  // una risposta può venire da più punti della stessa pagina
        const info = c.pagine[n - 1], foglio = el('div', { class: 'foglio' }, el('img', { src: `/api/documenti/${id}/pagine/${n}.png`, alt: `Pagina ${n}` }));
    const posiziona = (nodo, r) => { nodo.style.left = r[0] * 100 + '%'; nodo.style.top = r[1] * 100 + '%'; nodo.style.width = (r[2] - r[0]) * 100 + '%'; nodo.style.height = (r[3] - r[1]) * 100 + '%'; return nodo; };
    for (const p of c.paragrafi) if (scelti.includes(p.id) && p.numero_pagina === n && p.riquadro) foglio.append(posiziona(el('div', { class: 'segno' }), p.riquadro));
    for (const w of info.incerte) foglio.append(posiziona(el('div', { class: 'incerta', title: `Lettura incerta: ${w.testo}` }), w.riquadro));
    const testi = el('div', {}, info.scansione && el('p', { class: 'tenue' }, 'Testo riconosciuto dalla scansione. Confrontalo con l\'immagine: le parole incerte sono tratteggiate.'),
      c.paragrafi.filter(x => x.numero_pagina === n).map(x => blocco(x, scelti.includes(x.id), n)));
    apriFinestra(el('div', { class: 'lettore' }, el('div', { class: 'riga' }, el('h3', {}, c.documento.nome),
      el('button', { disabled: n === 1, onclick: () => disegna(n - 1), 'aria-label': 'Pagina precedente' }, '‹'), el('span', {}, `Pagina ${n} di ${c.pagine.length}`),
      el('button', { disabled: n === c.pagine.length, onclick: () => disegna(n + 1), 'aria-label': 'Pagina successiva' }, '›'), el('button', { onclick: chiudi }, 'Chiudi')),
      el('div', { class: 'affiancati' }, el('div', {}, foglio), testi)), true);
    foglio.querySelector('img').onload = () => foglio.querySelector('.segno')?.scrollIntoView({ block: 'center' });
    testi.querySelector('.scelto')?.scrollIntoView({ block: 'center' });
  };
  const blocco = (x, scelto, n) => {
    const nodo = el('div', { class: 'blocco' + (scelto ? ' scelto' : '') }, x.testo);
    if (x.ocr_confidenza != null) nodo.append(el('div', {}, el('button', { class: 'link', onclick: () => {
      const area = el('textarea', { value: x.testo, 'aria-label': 'Testo corretto' });
      nodo.replaceChildren(area, el('p', { class: 'tenue' }, 'Salvando, Offload aggiorna la ricerca e ricalcola le scadenze da rivedere nate da questo testo.'),
        el('button', { class: 'primario', onclick: prova(async e => { e.target.disabled = true; try { Object.assign(x, await api(`paragrafi/${x.id}`, { metodo: 'PATCH', dati: { testo: area.value } })); avvisa('Testo corretto.'); disegna(n, x.id); await aggiorna(); } finally { e.target.disabled = false; } }) }, 'Salva correzione'), ' ',
        el('button', { onclick: () => disegna(n, x.id) }, 'Annulla')); area.focus();
    } }, 'Correggi testo')));
    return nodo;
  };
  disegna(pagina, paragrafo);
});

// --- Inbox di revisione ---
function linea(s) {
  if (!s.data_calcolata) return null;
  const punti = [[isoLocale(oggi()), 'Oggi']];
  if (s.promemoria.length) punti.push([s.promemoria[0].slice(0, 10), 'Primo promemoria']);
  punti.push([s.data_calcolata, s.tipo === 'RINNOVO_TACITO' ? 'Ultimo giorno per disdire' : 'Scadenza', true]);
  if (s.data_contratto) punti.push([s.data_contratto, 'Fine contratto']);
  punti.sort((a, b) => a[0].localeCompare(b[0]));
  return el('ul', { class: 'linea', 'aria-label': 'Linea del tempo' }, punti.map(([d, t, k]) => el('li', { class: k ? 'chiave' : '' }, t, el('br'), breve(d))));
}
function quandoAvvisa(s) {
  if (!s.promemoria.length) return 'nessun promemoria, perché la data è già passata';
  const g = s.promemoria.map(p => Math.round((giorno(s.data_calcolata) - giorno(p)) / 864e5));
  return 'promemoria ' + g.map(n => n === 0 ? 'il giorno stesso' : n === 1 ? '1 giorno prima' : `${n} giorni prima`).join(', ');
}
const agisci = (s, azione) => prova(async () => { const r = await api(`scadenze/${s.id}/${azione}`, { metodo: 'POST' }); await aggiorna(); return r; });
function annullabile(s, testo) { avvisa(testo, { nome: 'Annulla', fai: () => { revisione.corrente = s.id; return agisci(s, 'annulla')(); } }); }
// Conferma e scarto valgono solo per la scheda che si vede: un doppio clic non tocca quella che arriva dopo.
const revisione = { corrente: null, posto: 0, nata: 0, occupata: false };
const decidi = (s, azione, dopo) => prova(async () => {
  if (revisione.occupata || performance.now() - revisione.nata < 450) return;
  revisione.occupata = true;
  const scheda = document.getElementById('s-' + s.id), copia = scheda && Moto.stacca(scheda), tastiera = scheda?.contains(document.activeElement);
  try {
    const r = await api(`scadenze/${s.id}/${azione}`, { metodo: 'POST' });
    if (azione === 'conferma') stato.mese = new Date(giorno(r.data_calcolata).getFullYear(), giorno(r.data_calcolata).getMonth(), 1);
    if (azione === 'conferma' && colore.scelto && urgenza(r) !== colore.scelto) colore.scelto = '';  // quella appena confermata si deve vedere
    await aggiorna(); if (copia) dopo(copia, r);
    if (tastiera) ($('#proposte .proposta') ?? $('#torna-chat')).focus({ preventScroll: true });
    return r;
  } catch (e) { copia?.remove(); throw e; }
  finally { revisione.occupata = false; }
});
const giornoNelMese = iso => $(`#calendario [data-g="${iso}"]`);
const conferma = s => prova(async () => { const r = await decidi(s, 'conferma', (copia, r) => Moto.vola(copia, giornoNelMese(r.data_calcolata)))(); if (r) annullabile(s, `Nel calendario: ${r.descrizione}, ${it(r.data_calcolata)}. Avvisi: ${quandoAvvisa(r)}.`); });
const appenaFatte = new Set();
const fatta = prova(async s => {
  if (appenaFatte.has(s.id)) return;  // un doppio clic non deve saltare la rata dopo
  appenaFatte.add(s.id); setTimeout(() => appenaFatte.delete(s.id), 1500);
  const r = await agisci(s, 'completa')(); if (!r) return;
  const testo = r.stato === 'completata' ? 'Segnata come fatta.' : `Fatta quella del ${it(s.data_calcolata)}. La prossima è il ${it(r.data_calcolata)}.`;
  avvisa(testo, { nome: 'Annulla', fai: prova(async () => { await api(`scadenze/${s.id}/annulla-fatto`, { metodo: 'POST', dati: { data: s.data_calcolata } }); await aggiorna(); }) });
});
const scarta = s => prova(async () => { if (await decidi(s, 'scarta', copia => Moto.togli(copia))()) annullabile(s, 'Proposta scartata.'); });
function modulo(s, fine) {
  const relativa = !!s.offset, f = el('form', { 'data-aperto': '1', class: 'campo' });
  const campo = (nome, tipo, valore, altro) => el('label', {}, nome, el('input', { type: tipo, value: valore ?? '', ...altro }));
  const data = campo('Data della scadenza', 'date', s.data_calcolata), descr = campo('Descrizione', 'text', s.descrizione, { maxLength: 120, required: true });
  const titolo = campo('Titolo nelle notifiche', 'text', s.titolo_breve ?? s.descrizione, { maxLength: 80 });
  const cat = el('label', {}, 'Categoria', el('select', {}, Object.entries(CATEGORIE).map(([v, t]) => el('option', { value: v, selected: v === s.categoria }, t))));
  const ancora = relativa && campo(`Data di ${s.ancora.nome}`, 'date', s.ancora.data), valore = relativa && campo('Quantità', 'number', s.offset.valore, { min: 0, max: 3650 });
  const unita = relativa && el('label', {}, 'Unità', el('select', {}, ['giorni', 'mesi', 'anni'].map(u => el('option', { value: u, selected: u === s.offset.unita }, u))));
  for (const n of [descr, titolo, ancora]) if (n) n.className = 'intera';
  const v = n => n.querySelector('input,select').value;
  f.append(el('div', { class: 'campi' }, descr, titolo, data, cat, ancora, valore, unita), el('div', { class: 'coppia' }, el('button', { class: 'primario' }, 'Salva'), el('button', { type: 'button', onclick: fine }, 'Annulla')));
  f.addEventListener('submit', prova(async e => {
    e.preventDefault(); const dati = { descrizione: v(descr), categoria: v(cat), titolo_breve: v(titolo) || null };
    if (v(data) && v(data) !== s.data_calcolata) dati.data = v(data);
    else if (relativa) { dati.offset = { ...s.offset, valore: Number(v(valore)), unita: v(unita) }; dati.ancora = { ...s.ancora, data: v(ancora) || null }; }
    await api(`scadenze/${s.id}`, { metodo: 'PATCH', dati }); fine(); stato.firma = ''; await aggiorna();
  }));
  return f;
}
function proposta(s) {
  const nodo = el('article', { class: 'proposta', id: 's-' + s.id, tabIndex: -1, 'aria-label': s.descrizione });
  const disegna = () => nodo.replaceChildren(...[
    el('div', { class: 'riga' }, el('h3', {}, s.descrizione), el('span', { class: 'livello ' + s.confidenza }, `Confidenza ${s.confidenza}`)),
    el('p', { class: 'tenue' }, `${TIPI[s.tipo]}, ${CATEGORIE[s.categoria].toLowerCase()}. ${s.documento}`),
    s.data_calcolata && el('p', { class: 'data' }, it(s.data_calcolata)), s.conseguenza && el('p', {}, el('strong', {}, s.conseguenza)),
    s.domanda && el('div', { class: 'domanda' }, el('strong', {}, s.domanda), el('form', { onsubmit: prova(async e => { e.preventDefault(); const d = e.target.querySelector('input').value; await api(`scadenze/${s.id}/ancora`, { metodo: 'POST', dati: { data: d } }); document.activeElement.blur(); stato.firma = ''; await aggiorna(); }) }, el('input', { type: 'date', required: true, 'aria-label': s.domanda }), el('button', { class: 'primario' }, 'Calcola la data'))),
    linea(s), s.avvisi.map(a => el('p', { class: 'bassa' }, ' ' + a.replace('Coerenza: ', '').replace(/^./, c => c.toUpperCase()))), s.nota_weekend && el('p', { class: 'tenue' }, s.nota_weekend),
    s.anteprima.length > 1 && el('p', { class: 'tenue' }, `Prossimi 12 mesi, fino al ${breve(s.anteprima.at(-1))}`),
    el('details', { open: s.confidenza !== 'alta' }, el('summary', {}, 'Da dove viene questa data'), el('p', {}, s.calcolo), s.note_calcolo.map(n => el('p', { class: 'tenue' }, n)), el('blockquote', {}, s.evidenza.testo_blocco),
      s.documento_id && el('button', { class: 'link', onclick: () => apriDocumento(s.documento_id, s.evidenza.pagina, s.evidenza.paragrafo_id) }, s.evidenza.ocr_confidenza != null ? `Confronta con l'immagine, pagina ${s.evidenza.pagina}` : `Apri a pagina ${s.evidenza.pagina}`)),
    s.data_calcolata && el('p', { class: 'tenue' }, `Se confermi: entra nel calendario, con ${quandoAvvisa(s)}.`),
    el('div', { class: 'riga scelte' }, el('button', { class: 'primario', disabled: !s.data_calcolata, onclick: conferma(s) }, 'Conferma'), el('button', { onclick: () => { nodo.replaceChildren(el('h3', {}, 'Modifica'), modulo(s, disegna)); $('#proposte').scrollTop = 0; nodo.querySelector('input').focus(); } }, 'Modifica'), el('button', { onclick: scarta(s) }, 'Scarta'))
  ].flat().filter(Boolean));
  disegna(); return nodo;
}
const daRivedere = () => stato.scadenze.filter(s => ['proposta', 'in_attesa_ancora'].includes(s.stato));
function disegnaProposte(verso = 1) {
  const da = daRivedere();
  // Una scheda alla volta. Se quella che si vedeva è stata decisa, al suo posto arriva la successiva.
  let i = da.findIndex(s => s.id === revisione.corrente);
  if (i < 0) i = Math.max(0, Math.min(revisione.posto, da.length - 1));
  const s = da[i], prima = $('#proposte').firstElementChild, firma = JSON.stringify([isoLocale(new Date()), s ?? null]);
  $('#sfoglia').hidden = da.length < 2; $('#posizione').textContent = `${i + 1} di ${da.length}`;
  $('#scheda-prima').disabled = i <= 0; $('#scheda-dopo').disabled = i >= da.length - 1;
  Object.assign(revisione, { posto: i, corrente: s?.id ?? null });
  if (prima?.firma === firma) return;  // niente di nuovo: non si richiude ciò che l'utente ha aperto
  const cambiata = prima?.id !== (s ? 's-' + s.id : '');
  $('#proposte').replaceChildren(...(s ? [proposta(s)] : [el('div', { class: 'vuoto' }, el('h3', {}, 'Niente da rivedere'), el('p', { class: 'tenue' }, 'Quando aggiungi un documento, le scadenze trovate arrivano qui e aspettano la tua conferma.'))]));
  $('#proposte').firstElementChild.firma = firma;
  if (!cambiata) return;
  revisione.nata = performance.now(); $('#proposte').scrollTop = 0;
  if (prima && !$('#inbox').hidden) Moto.scorri($('#proposte').firstElementChild, verso);
}
function sfoglia(n) {
  const da = daRivedere(), i = da.findIndex(s => s.id === revisione.corrente) + n;
  if (!da[i] || revisione.occupata) return;
  revisione.corrente = da[i].id; disegnaProposte(n);
}
$('#scheda-prima').onclick = () => sfoglia(-1); $('#scheda-dopo').onclick = () => sfoglia(1);
addEventListener('keydown', e => {
  if ($('#inbox').hidden || $('#finestra').open || e.target.closest?.('input, select, textarea, summary') || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === 'ArrowLeft') sfoglia(-1); else if (e.key === 'ArrowRight') sfoglia(1);
});

// --- scadenze confermate e calendario ---
const attive = () => stato.scadenze.filter(s => s.stato === 'confermata');
// I colori dell'elenco: rosso se è scaduta o manca al più una settimana, giallo entro 60 giorni, grigio più avanti.
const URGENZE = { vicina: 'Scadute o entro 7 giorni', prossima: 'Tra 8 e 60 giorni', lontana: 'Oltre 60 giorni' };
const urgenza = s => { const n = Math.round((giorno(s.data_calcolata) - oggi()) / 864e5); return n <= 7 ? 'vicina' : n <= 60 ? 'prossima' : 'lontana'; };
const sfuma = () => { const p = $('#prossime'); p.classList.toggle('sopra', p.scrollTop > 2); p.classList.toggle('sotto', p.scrollHeight - p.clientHeight - p.scrollTop > 2); };
$('#prossime').addEventListener('scroll', sfuma, { passive: true }); new ResizeObserver(sfuma).observe($('#prossime'));
const colore = { scelto: '' };  // non resta salvato: riaprendo l'app si vede sempre tutto
$('#colori').append(...Object.entries(URGENZE).map(([u, t]) => el('button', { class: u, title: t, 'aria-label': 'Mostra solo: ' + t.toLowerCase(), onclick: () => { colore.scelto = colore.scelto === u ? '' : u; disegnaProssime(); $('#prossime').scrollTop = 0; } })));
function tra(iso) {
  const n = Math.round((giorno(iso) - oggi()) / 864e5);
  return n < 0 ? `Scaduta il ${breve(iso)}` : n === 0 ? 'Oggi' : n === 1 ? 'Domani' : n < 60 ? `Tra ${n} giorni` : `Tra ${Math.round(n / 30.4)} mesi`;
}
function disegnaProssime() {
  const tutte = attive().sort((a, b) => a.data_calcolata.localeCompare(b.data_calcolata)), presenti = new Set(tutte.map(urgenza));
  if (!presenti.has(colore.scelto)) colore.scelto = '';
  $('#colori').hidden = presenti.size < 2;
  for (const b of $('#colori').children) { b.disabled = !presenti.has(b.className); b.setAttribute('aria-pressed', b.className === colore.scelto); }
  $('#colori').classList.toggle('attivo', !!colore.scelto);
  const l = tutte.filter(s => !colore.scelto || urgenza(s) === colore.scelto);
  Moto.elenco($('#prossime'), l, s => s.id, s => el('li', { class: urgenza(s) },
    el('button', { class: 'spunta-fatto', title: 'Segna come fatta', 'aria-label': `Segna come fatta: ${s.descrizione}`, onclick: () => fatta(s) }, icona('spunta')),
    el('button', { class: 'voce', onclick: () => apriScheda(s.id) }, el('strong', {}, tra(s.data_calcolata)), el('span', {}, s.descrizione), el('small', {}, it(s.data_calcolata)))), 'Le scadenze che confermi compaiono qui.');
  sfuma();
}
function eventi() {
  const m = new Map(), metti = (d, s, t) => m.set(d, [...(m.get(d) ?? []), { s, t }]);
  for (const s of attive()) { for (const d of s.anteprima.length ? s.anteprima : [s.data_calcolata]) metti(d, s, s.descrizione); if (s.data_contratto) metti(s.data_contratto, s, 'Fine contratto: ' + s.descrizione); }
  return m;
}
function disegnaCalendario() {
  stato.mese ??= new Date(oggi().getFullYear(), oggi().getMonth(), 1);
  const m = stato.mese, e = eventi(), vuoti = (m.getDay() + 6) % 7, quanti = new Date(m.getFullYear(), m.getMonth() + 1, 0).getDate(), ora = isoLocale(oggi());
  const sposta = n => () => { stato.mese = new Date(m.getFullYear(), m.getMonth() + n, 1); disegnaCalendario(); Moto.scorri($('.giorni'), n); };
  $('#calendario').replaceChildren(el('div', { class: 'mese' }, el('button', { onclick: sposta(-1), 'aria-label': 'Mese precedente' }, '‹'), el('strong', {}, m.toLocaleDateString('it-IT', { month: 'long', year: 'numeric' })), el('button', { onclick: sposta(1), 'aria-label': 'Mese successivo' }, '›')),
    el('div', { class: 'giorni' }, ['lu', 'ma', 'me', 'gi', 've', 'sa', 'do'].map(g => el('span', { class: 'tenue' }, g)), Array.from({ length: vuoti }, () => el('span')),
      Array.from({ length: quanti }, (_, i) => { const d = isoLocale(new Date(m.getFullYear(), m.getMonth(), i + 1)), l = e.get(d), c = d === ora ? ' oggi' : '';
        return l ? el('button', { 'data-g': d, class: (d < ora ? 'passato' : 'evento') + c, title: l.map(x => x.t).join('\n'), 'aria-label': `${i + 1}: ${l.map(x => x.t).join(', ')}`, onclick: () => l.length === 1 ? apriScheda(l[0].s.id) : apriGiorno(d) }, String(i + 1), el('span', { class: 'punti' }, l.slice(0, 3).map(() => el('i')))) : el('span', { class: c }, String(i + 1)); })));
}
// Le scadenze di uno stesso giorno: da ognuna si torna qui.
function apriGiorno(d) {
  const l = eventi().get(d); if (!l) return chiudi();
  apriFinestra(el('div', { class: 'dentro' }, el('h3', {}, it(d)), el('div', { class: 'vecchie' }, l.map(x => el('button', { onclick: () => apriScheda(x.s.id, d) }, x.t))), el('div', { class: 'azioni' }, el('button', { class: 'primario', onclick: chiudi }, 'Chiudi'))));
}
const apriScheda = prova(async (id, dalGiorno) => {
  const s = await api('scadenze/' + id);
  if (['proposta', 'in_attesa_ancora'].includes(s.stato)) { chiudi(); revisione.corrente = id; await aggiorna(); disegnaProposte(); return vai('inbox'); }
  const corpo = el('div', { class: 'dentro' }), stati = { confermata: 'Confermata', scartata: 'Scartata', completata: 'Completata' };
  const disegna = () => corpo.replaceChildren(...[dalGiorno && el('button', { class: 'link', onclick: () => apriGiorno(dalGiorno) }, `‹ Tutte quelle del ${it(dalGiorno)}`), el('h3', {}, s.descrizione), el('p', { class: 'data' }, it(s.data_calcolata)), el('p', { class: 'tenue' }, `${stati[s.stato]}. ${s.documento}`), s.conseguenza && el('p', {}, s.conseguenza), linea(s), el('p', {}, s.calcolo), s.avvisi.map(a => el('p', { class: 'bassa' }, ' ' + a)), el('blockquote', {}, s.evidenza.testo_blocco),
    s.documento_id && el('button', { class: 'link', onclick: () => apriDocumento(s.documento_id, s.evidenza.pagina, s.evidenza.paragrafo_id) }, `Apri a pagina ${s.evidenza.pagina}`),
    el('div', { class: 'azioni' }, s.stato === 'confermata' ? [el('button', { onclick: () => corpo.replaceChildren(el('h3', {}, 'Modifica'), modulo(s, chiudi)) }, 'Modifica'), el('button', { onclick: prova(async () => { await agisci(s, 'annulla')(); chiudi(); avvisa('Tolta dal calendario: è di nuovo tra quelle da rivedere.'); }) }, 'Togli dal calendario')] : el('button', { onclick: prova(async () => { await agisci(s, 'annulla')(); chiudi(); vai('inbox'); }) }, 'Riporta tra quelle da rivedere'), el('button', { class: 'primario', onclick: chiudi }, 'Chiudi'))].flat().filter(Boolean));
  disegna(); apriFinestra(corpo);
});
$('#esporta-ics').onclick = () => {
  if (!attive().length) return avvisa('Conferma almeno una scadenza prima di esportare.');
  const generici = el('input', { type: 'checkbox', checked: true });
  apriFinestra(el('div', { class: 'dentro' }, el('h3', {}, 'Esporta nel calendario del telefono'), el('p', {}, 'Ottieni un file .ics da importare a mano. Se il computer non viene mai acceso, Offload non può avvisarti: il telefono sì.'),
    el('p', { class: 'attenzione' }, 'Il servizio di calendario in cui importi il file potrà leggere i titoli delle scadenze.'), el('label', { class: 'spunta' }, generici, el('span', {}, 'Usa titoli generici, per esempio «Scadenza #1» (consigliato)')),
    el('div', { class: 'azioni' }, el('button', { onclick: chiudi }, 'Annulla'), el('button', { class: 'primario', onclick: prova(async () => { scarica(await api('esporta/ics', { metodo: 'POST', dati: { titoli_generici: generici.checked } }), 'offload-scadenze.ics'); chiudi(); }) }, 'Esporta'))));
};

// --- chat ---
function vai(nome) {
  const entra = $('#' + nome), esce = $(nome === 'chat' ? '#inbox' : '#chat'); if (!entra.hidden && esce.hidden) return;
  esce.hidden = true; entra.hidden = false; Moto.scorri(entra, nome === 'chat' ? -1 : 1);
  $('#apri-inbox').setAttribute('aria-pressed', nome === 'inbox');
}
$('#torna-chat').onclick = () => vai('chat'); $('#apri-inbox').onclick = () => vai($('#inbox').hidden ? 'inbox' : 'chat');
function pagineCitate(citazioni = []) {
  const pagine = new Map();
  for (const c of citazioni) { const k = `${c.documento_id} ${c.evidenza.pagina}`; pagine.has(k) ? pagine.get(k).punti.push(c.evidenza.paragrafo_id) : pagine.set(k, { ...c, punti: [c.evidenza.paragrafo_id] }); }
  return [...pagine.values()];
}
// Una domanda o una risposta con le sue fonti: serve alla chat e alla cronologia.
function bolla(ruolo, testo, r) {
  const corpo = el('p', { class: 'testo' }, testo);
  const nodo = el('div', { class: 'msg ' + ruolo }, r?.interpretazione && r.intento === 'scadenza' && el('p', { class: 'tenue' }, r.interpretazione), corpo,
    pagineCitate(r?.citazioni).map(c => el('button', { class: 'fonte', 'aria-label': `Apri la fonte: ${c.documento}, pagina ${c.evidenza.pagina}`, onclick: () => apriDocumento(c.documento_id, c.evidenza.pagina, c.punti) }, icona('foglio'), `${c.documento.replace(/\.pdf$/i, '')}, pagina ${c.evidenza.pagina}`)),
    r?.scadenze?.map(s => el('button', { class: 'fonte', onclick: () => apriScheda(s.id) }, icona('calendario'), `${s.descrizione}${s.data_calcolata ? ', ' + breve(s.data_calcolata) : ''}`)),
    r?.spese?.length ? el('div', { class: 'spese' }, r.spese.map(v => el('button', { onclick: () => apriScheda(v.scadenza_id) }, el('span', {}, v.descrizione, el('small', {}, [it(v.data), v.nota].filter(Boolean).join(', '))), el('strong', {}, v.importo ? `${v.importo} €` : 'importo non letto')))) : null,
    r?.alternative?.length ? el('div', { class: 'riga' }, el('button', { onclick: () => $('#ricerca').focus() }, r.alternative[0]), el('button', { onclick: () => $('#file').click() }, r.alternative[1])) : null);
  return { nodo, corpo };
}
function messaggio(ruolo, testo, r, nuovo) {
  const { nodo, corpo } = bolla(ruolo, testo, r);
  $('#messaggi').querySelector('.vuoto')?.remove(); $('#messaggi').append(nodo);
  $('#messaggi').scrollTop = $('#messaggi').scrollHeight;
  if (nuovo) ruolo === 'utente' ? Moto.sali(nodo, $('#modulo-chat')) : Moto.scrivi(corpo, [...nodo.children].slice([...nodo.children].indexOf(corpo) + 1));
  return nodo;
}
async function caricaChat() {
  const m = await api('chat'); $('#messaggi').replaceChildren();
  if (!m.length) $('#messaggi').append(el('div', { class: 'vuoto' }, el('h3', {}, 'Chiedi qualcosa ai tuoi documenti'), el('p', { class: 'tenue' }, 'Le risposte arrivano solo dai PDF che hai aggiunto, con il documento e la pagina da cui provengono.')));
  for (const x of m) messaggio(x.ruolo, x.testo, x.dati);
  $('#suggerite').replaceChildren(...[['Scadenze del mese', 'Quali scadenze ho questo mese?'], ['Spese del mese', 'Quali spese ho questo mese?']].map(([nome, t]) => el('button', { title: t, onclick: () => invia(t) }, nome)));
}
// Le chat degli avvii precedenti, in sola lettura.
const quandoChat = iso => { const d = new Date(iso), n = Math.round((oggi() - giorno(isoLocale(d))) / 864e5); return `${n === 0 ? 'Oggi' : n === 1 ? 'Ieri' : it(isoLocale(d))}, ${d.toLocaleTimeString('it-IT', { hour: '2-digit', minute: '2-digit' })}`; };
const apriCronologia = prova(async () => {
  const l = await api('chat/cronologia');
  apriFinestra(el('div', { class: 'dentro' }, el('h3', {}, 'Cronologia chat'),
    l.length ? el('div', { class: 'vecchie' }, l.map(c => el('button', { onclick: () => apriVecchia(c.id) }, el('span', {}, c.prima), el('small', {}, `${quandoChat(c.inizio)}, ${c.domande === 1 ? '1 domanda' : c.domande + ' domande'}`))))
      : el('p', { class: 'tenue' }, 'Qui trovi le chat precedenti. Quella di adesso ci arriva al prossimo avvio di Offload.'),
    el('div', { class: 'azioni' }, l.length > 0 && el('button', { onclick: cancellaChat }, 'Cancella tutte'), el('button', { class: 'primario', onclick: chiudi }, 'Chiudi'))));
  $('#finestra').scrollTop = 0;
});
const apriVecchia = prova(async (id, punto) => {
  const m = await api('chat/cronologia/' + id), nodi = m.map(x => bolla(x.ruolo, x.testo, x.dati && { ...x.dati, alternative: [] }).nodo);
  apriFinestra(el('div', { class: 'dentro' }, el('h3', {}, quandoChat(m[0].istante)), el('div', { class: 'vecchia' }, nodi),
    el('div', { class: 'azioni' }, el('button', { onclick: apriCronologia }, 'Tutte le chat'), el('button', { class: 'primario', onclick: chiudi }, 'Chiudi'))));
  const n = nodi[m.findIndex(x => x.id === punto)]; if (n) n.scrollIntoView({ block: 'center' }); else $('#finestra').scrollTop = 0;
});
function cancellaChat() {
  apriFinestra(el('div', { class: 'dentro' }, el('h3', {}, 'Cancellare tutte le chat?'), el('p', {}, 'Spariscono la chat di adesso e tutta la cronologia. Documenti e scadenze restano. Non si può annullare.'),
    el('div', { class: 'azioni' }, el('button', { onclick: chiudi }, 'Tieni le chat'), el('button', { class: 'pericolo', onclick: prova(async () => { await api('chat', { metodo: 'DELETE' }); chiudi(); await caricaChat(); avvisa('Chat cancellate.'); }) }, 'Cancella tutte'))));
}
$('#apri-cronologia').onclick = () => { chiudiMenu(); apriCronologia(); };
function attesa() {
  // Le fasi arrivano dal server: dicono che cosa sta succedendo davvero.
  const testo = el('span', {}, 'Cerco nei documenti'), nodo = el('div', { class: 'msg offload attesa', role: 'status' }, el('i'), testo);
  $('#messaggi').append(nodo); $('#messaggi').scrollTop = $('#messaggi').scrollHeight; Moto.mostra(nodo);
  const timer = setInterval(async () => { try { const { fase } = await api('chat/fase'); if (fase && fase !== testo.textContent && nodo.isConnected) Moto.cambia(testo, fase); } catch { /* arriva l'errore della risposta */ } }, 180);
  return () => { clearInterval(timer); nodo.remove(); };
}
const invia = prova(async testo => {
  if (!testo || stato.inAttesa) return;
  stato.inAttesa = true; messaggio('utente', testo, null, true); $('#suggerite').classList.add('via'); const fine = attesa();
  try { const r = await api('chat', { metodo: 'POST', dati: { testo } }); fine(); messaggio('offload', r.testo, r, true); await aggiorna(); }
  catch (e) { fine(); messaggio('offload', e.message, null, true); }
  finally { stato.inAttesa = false; $('#suggerite').classList.remove('via'); $('#messaggio').focus(); pronto(); }
});
const pronto = () => { $('#invia').disabled = stato.inAttesa || !$('#messaggio').value.trim(); };
$('#messaggio').addEventListener('input', pronto);
$('#modulo-chat').addEventListener('submit', e => { e.preventDefault(); const t = $('#messaggio').value.trim(); if (!t || stato.inAttesa) return; $('#messaggio').value = ''; pronto(); invia(t); });

// --- ricerca globale ---
let attesaRicerca;
$('#modulo-ricerca').addEventListener('submit', e => e.preventDefault());
$('#ricerca').addEventListener('input', () => { clearTimeout(attesaRicerca); attesaRicerca = setTimeout(prova(async () => {
  const q = $('#ricerca').value.trim(), box = $('#risultati'); if (q.length < 2) return box.hidden = true;
  const r = await api('ricerca', { metodo: 'POST', dati: { testo: q } }), chiudiBox = f => () => { box.hidden = true; f(); };
  const gruppo = (t, l) => l.length ? [el('p', { class: 'tenue' }, t), ...l] : [];
  const nodi = [...gruppo('Documenti', r.documenti.map(d => el('button', { onclick: chiudiBox(() => apriDocumento(d.id)) }, d.nome))), ...gruppo('Scadenze', r.scadenze.map(s => el('button', { onclick: chiudiBox(() => apriScheda(s.id)) }, s.descrizione + (s.data ? `, ${breve(s.data)}` : '')))),
    ...gruppo('Nel testo', r.paragrafi.map(p => el('button', { onclick: chiudiBox(() => apriDocumento(p.documento_id, p.pagina, p.id)) }, `${p.documento}, pagina ${p.pagina}: ${p.estratto}`))), ...gruppo('Chat', r.chat.map(m => el('button', { onclick: chiudiBox(() => m.conversazione ? apriVecchia(m.conversazione, m.id) : vai('chat')) }, m.estratto)))];
  box.replaceChildren(...(nodi.length ? nodi : [el('p', {}, 'Nessun risultato.')])); box.hidden = false;
}), 200); });
addEventListener('click', e => { if (!e.target.closest('#modulo-ricerca')) $('#risultati').hidden = true; if (!e.target.closest('.menu-app') || e.target.closest('#apri-impostazioni')) chiudiMenu(); });
addEventListener('keydown', e => { if (e.key === 'Escape') { $('#risultati').hidden = true; chiudiMenu(); } });

// --- impostazioni ---
$('#apri-impostazioni').onclick = prova(async () => {
  const i = await api('impostazioni');
  const spunta = (t, v) => { const n = el('input', { type: 'checkbox', checked: v }); return [n, el('label', { class: 'spunta' }, n, el('span', {}, t))]; };
  const campo = (t, a) => { const n = el('input', a); return [n, el('label', { class: 'campo' }, t, n)]; };
  const [avvio, lAvvio] = spunta('Avvisami anche quando Offload è chiuso. Un piccolo servizio parte al login e mostra le notifiche.', i.avvio_automatico);
  const [riservata, lRiservata] = spunta('Modalità riservata: nelle notifiche compare «Scadenza #12» invece del titolo.', i.modalita_riservata), [mattino, lMattino] = spunta('Riepilogo del mattino con le scadenze dei prossimi 7 giorni.', i.riepilogo_mattutino);
  const [silenzio, lSilenzio] = spunta('Ore di silenzio', i.silenzio_attivo), [da, lDa] = campo('Dalle', { type: 'time', value: i.silenzio_inizio }), [a, lA] = campo('Alle', { type: 'time', value: i.silenzio_fine });
  const [blocco, lBlocco] = campo('Blocca dopo minuti di inattività', { type: 'number', required: true, min: 1, max: 240, value: i.minuti_blocco }), [ora, lOra] = campo('Ora dei promemoria', { type: 'number', required: true, min: 0, max: 23, value: i.ora_promemoria });
  const giorni = Object.entries(CATEGORIE).map(([k, t]) => [k, ...campo(t, { value: i.promemoria[k].join(', '), pattern: '[0-9, ]*' })]);
  const f = el('form', { class: 'dentro' }, el('h3', {}, 'Impostazioni'), lAvvio, i.avvio_automatico && i.notifiche_negate && el('p', { class: 'attenzione' }, 'Il sistema non permette le notifiche con i pulsanti. Su Mac attivale in Impostazioni di Sistema > Notifiche > Python. Intanto ricevi avvisi semplici.'), lRiservata, lMattino, lSilenzio, el('div', { class: 'campi' }, lDa, lA, lOra, lBlocco), el('p', {}, 'Quanti giorni prima vuoi essere avvisato (separa con una virgola; 0 è il giorno stesso)'), el('div', { class: 'campi' }, giorni.map(g => g[2])),
    el('div', { class: 'azioni' }, el('button', { type: 'button', onclick: chiudi }, 'Annulla'), el('button', { class: 'primario' }, 'Salva')), el('h3', {}, 'I tuoi dati'), el('p', { class: 'tenue' }, `Modello: ${i.modello}. Cartella: ${i.cartella_dati}`),
    el('div', { class: 'riga' }, el('button', { type: 'button', onclick: esportaTutto }, 'Esporta tutto'), el('button', { type: 'button', onclick: cancellaChat }, 'Cancella le chat'), i.portachiavi && el('button', { type: 'button', onclick: prova(async () => { await api('portachiavi', { metodo: 'DELETE' }); chiudi(); avvisa('Chiave tolta dal portachiavi.'); }) }, 'Togli la chiave dal portachiavi'), el('button', { type: 'button', class: 'pericolo', onclick: cancellaTutto }, 'Cancella tutti i dati')));
  f.addEventListener('submit', prova(async e => {
    e.preventDefault(); const lista = t => [...new Set(t.split(',').map(x => x.trim()).filter(Boolean).map(Number))].filter(n => n <= 365).sort((x, y) => y - x);
    await api('impostazioni', { metodo: 'PUT', dati: { modalita_riservata: riservata.checked, riepilogo_mattutino: mattino.checked, silenzio_attivo: silenzio.checked, silenzio_inizio: da.value, silenzio_fine: a.value, ora_promemoria: Number(ora.value), minuti_blocco: Number(blocco.value), promemoria: Object.fromEntries(giorni.map(([k, n]) => [k, lista(n.value)])) } });
    if (avvio.checked !== i.avvio_automatico) await api('avvio-automatico', { metodo: avvio.checked ? 'POST' : 'DELETE' });
    chiudi(); avvisa('Impostazioni salvate.'); stato.firma = ''; await aggiorna();
  })); apriFinestra(f);
});
function esportaTutto() {
  const p = el('input', { type: 'password', minLength: 10, required: true, autocomplete: 'off' });
  apriFinestra(el('form', { class: 'dentro', onsubmit: prova(async e => { e.preventDefault(); scarica(await api('esporta/tutto', { metodo: 'POST', dati: { passphrase: p.value } }), 'offload-archivio.offload'); chiudi(); }) }, el('h3', {}, 'Esporta tutto'), el('p', {}, 'Crea un file cifrato con documenti, scadenze e chat. Per aprirlo servirà questa password.'), el('label', { class: 'campo' }, 'Password del file (almeno 10 caratteri)', p), el('div', { class: 'azioni' }, el('button', { type: 'button', onclick: chiudi }, 'Annulla'), el('button', { class: 'primario' }, 'Esporta'))));
}
function cancellaTutto() {
  const c = el('input', { autocomplete: 'off', required: true });
  apriFinestra(el('form', { class: 'dentro', onsubmit: prova(async e => { e.preventDefault(); await api('cancella-tutto', { metodo: 'POST', dati: { conferma: c.value } }); await mostraAccesso(); }) }, el('h3', {}, 'Cancellare tutti i dati?'), el('p', {}, `Verranno eliminati ${stato.documenti.length} documenti, ${stato.scadenze.length} scadenze, le chat e le impostazioni. Non si può annullare.`), el('label', { class: 'campo' }, 'Scrivi CANCELLA per confermare', c), el('div', { class: 'azioni' }, el('button', { type: 'button', onclick: chiudi }, 'Tieni i dati'), el('button', { class: 'pericolo' }, 'Cancella tutto'))));
}

// --- collegamenti dalle notifiche ---
function vaiAlCollegamento() { const m = location.hash.match(/^#scadenza=([0-9a-f]{32})$/); if (m) { history.replaceState(null, '', '/'); apriScheda(m[1]); } }
addEventListener('hashchange', () => { if (!$('#app').hidden) vaiAlCollegamento(); });
(async () => { try { stato.info = await api('stato'); if (stato.info.sbloccato) { try { return await entra(); } catch { /* sessione di un altro browser */ } } await mostraAccesso(); } catch (e) { avvisa(e.message, null, 60000); } })();
