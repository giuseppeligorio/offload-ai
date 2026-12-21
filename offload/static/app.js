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
function avvisa(testo, azione, durata = 9000) {
  const nodo = el('div', { class: 'avviso' }, el('span', {}, testo));
  if (azione) nodo.append(el('button', { onclick: () => { nodo.remove(); azione.fai(); } }, azione.nome));
  $('#avvisi').append(nodo);
  setTimeout(() => nodo.remove(), durata);
}
const prova = f => async (...a) => { try { return await f(...a); } catch (e) { avvisa(e.message); } };
function scarica(blob, nome) {
  const a = el('a', { href: URL.createObjectURL(blob), download: nome });
  a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
function apriFinestra(contenuto, larga) {
  const f = $('#finestra'); f.className = larga ? 'larga' : ''; f.replaceChildren(contenuto);
  if (!f.open) f.showModal();
}
const chiudi = () => $('#finestra').close();

// --- accesso ---
async function mostraAccesso() {
  chiudi(); $('#app').hidden = true; $('#accesso').hidden = false;
  for (const id of ['#messaggi', '#documenti', '#proposte', '#prossime', '#calendario', '#risultati']) $(id).replaceChildren();
  $('#risultati').hidden = true; stato.documenti = []; stato.scadenze = [];
  const s = stato.info = await api('stato'); const nuovo = !s.esiste;
  $('#testo-accesso').textContent = nuovo ? `Scegli una passphrase di almeno ${s.minimo_passphrase} caratteri. Protegge i tuoi documenti, che restano solo su questo computer.` : 'I tuoi documenti sono bloccati. Inserisci la passphrase.';
  $('#solo-creazione').hidden = !nuovo; $('#entra').textContent = nuovo ? 'Crea l\'archivio' : 'Sblocca';
  $('#usa-portachiavi').hidden = !s.portachiavi;
  $('#consigli').replaceChildren(
    ...(s.disco_cifrato === false ? [el('p', {}, 'La cifratura del disco è spenta. Ti consigliamo di attivarla: su Mac si chiama FileVault, in Impostazioni di Sistema > Privacy e sicurezza.')] : []),
    ...(s.cartella_sincronizzata ? [el('p', {}, `La cartella dei dati è sincronizzata con ${s.cartella_sincronizzata}: una copia cifrata finirà online.`)] : []));
  $('#passphrase').focus();
}
$('#modulo-accesso').addEventListener('submit', async e => {
  e.preventDefault(); const nuovo = !stato.info.esiste, passphrase = $('#passphrase').value;
  const errore = $('#errore-accesso'); errore.textContent = '';
  if (nuovo && passphrase.length < stato.info.minimo_passphrase) return errore.textContent = `Usa almeno ${stato.info.minimo_passphrase} caratteri.`;
  if (nuovo && passphrase !== $('#ripeti').value) return errore.textContent = 'Le due passphrase non coincidono.';
  $('#entra').disabled = true;
  try {
    await api(nuovo ? 'crea' : 'sblocca', { metodo: 'POST', dati: { passphrase, ricorda: $('#ricorda').checked } });
    await entra();
  } catch (err) { errore.textContent = err.message; }
  finally { $('#entra').disabled = false; $('#passphrase').value = $('#ripeti').value = ''; }
});
$('#usa-portachiavi').onclick = prova(async () => { await api('sblocca-portachiavi', { metodo: 'POST' }); await entra(); });
$('#blocca').onclick = prova(async () => { await api('blocca', { metodo: 'POST' }); await mostraAccesso(); });
async function entra() {
  $('#accesso').hidden = true; $('#app').hidden = false;
  await Promise.all([aggiorna(), caricaChat()]); vaiAlCollegamento();
}

// --- aggiornamento ---
async function aggiorna(sfondo) {
  const [info, documenti, scadenze] = await Promise.all([api('stato', { sfondo }), api('documenti', { sfondo }), api('scadenze', { sfondo })]);
  Object.assign(stato, { info, documenti, scadenze });
  $('#conteggio').textContent = info.da_rivedere; $('#conteggio').classList.toggle('pieno', info.da_rivedere > 0);
  $('#locale').textContent = info.tutto_in_locale ? 'Tutto in locale' : 'Connessione esterna rilevata';
  $('#locale').classList.toggle('no', !info.tutto_in_locale);
  $('#locale').title = info.tutto_in_locale ? 'Offload è in ascolto solo su questo computer e non ha connessioni esterne' : info.connessioni_esterne.join(', ');
  const m = info.modello; $('#avviso-modello').hidden = m.attivo && !m.mancanti.length;
  $('#avviso-modello').textContent = !m.attivo ? 'Il modello locale non è in esecuzione: apri Ollama per usare la chat e caricare documenti. Scadenze e calendario funzionano comunque.' : m.mancanti.length ? `Manca un modello (${m.mancanti.join(', ')}). Ripeti l'installazione.` : '';
  $('#legale').textContent = info.avviso_legale;
  const firma = JSON.stringify([documenti, scadenze]);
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
function disegnaDocumenti() {
  const d = stato.documenti;
  opzioni($('#filtro-tipo'), [...new Set(d.map(x => x.tipo))].sort(), DOCUMENTI);
  opzioni($('#filtro-anno'), [...new Set(d.map(x => x.anno).filter(Boolean))].sort((a, b) => b - a));
  const tipo = $('#filtro-tipo').value, anno = $('#filtro-anno').value;
  const visti = d.filter(x => (!tipo || x.tipo === tipo) && (!anno || String(x.anno) === anno));
  $('#documenti').replaceChildren(...visti.map(x => {
    const a = x.avanzamento, nome = x.nome.replace(/\.pdf$/i, '');
    return el('li', {}, el('div', {},
      el('button', { class: 'nome', disabled: x.stato !== 'pronto', onclick: () => apriDocumento(x.id) }, nome),
      a ? [el('p', { class: 'tenue' }, `${a.fase[0].toUpperCase()}${a.fase.slice(1)} (${a.numero} di ${a.totale})`), el('progress', { max: a.totale, value: a.numero - 0.5, 'aria-label': 'Avanzamento' })]
        : x.stato === 'errore' ? [el('p', { class: 'errore tenue' }, x.errore), el('button', { onclick: prova(async () => { await api(`documenti/${x.id}/riprova`, { metodo: 'POST' }); await aggiorna(); }) }, 'Riprova')]
        : el('p', { class: 'tenue' }, [DOCUMENTI[x.tipo], x.anno].filter(Boolean).join(', ')),
      x.avvisi.map(t => el('p', { class: 'media tenue' }, ' ' + t))),
      el('button', { class: 'menu', title: 'Altre azioni', 'aria-label': `Azioni per ${nome}`, onclick: () => menuDocumento(x) }, '⋯'));
  }), ...(d.length && !visti.length ? [el('li', {}, 'Nessun documento con questi filtri.')] : []));
}
$('#filtro-tipo').onchange = $('#filtro-anno').onchange = disegnaDocumenti;
const carica = prova(async file => {
  if (!file.length) return;
  const f = new FormData(); for (const x of file) f.append('files', x);
  const esiti = await api('documenti', { metodo: 'POST', file: f });
  for (const e of esiti.filter(e => !e.accettato)) avvisa(`${e.nome}: ${e.motivo}`, null, 14000);
  await aggiorna();
});
$('#aggiungi').onclick = () => $('#file').click();
$('#file').onchange = e => { carica([...e.target.files]); e.target.value = ''; };
addEventListener('dragover', e => { e.preventDefault(); document.body.classList.add('trascina'); });
addEventListener('dragleave', e => { if (!e.relatedTarget) document.body.classList.remove('trascina'); });
addEventListener('drop', e => { e.preventDefault(); document.body.classList.remove('trascina'); if (!$('#app').hidden) carica([...e.dataTransfer.files]); });
function menuDocumento(x) {
  apriFinestra(el('div', { class: 'dentro' }, el('h3', {}, x.nome),
    x.stato === 'pronto' && el('div', { class: 'campo' }, el('button', { onclick: prova(async () => { await api(`documenti/${x.id}/scansione-completa`, { metodo: 'POST' }); chiudi(); avvisa('Rileggo tutto il documento: può servire qualche minuto.'); await aggiorna(); }) }, 'Cerca altre scadenze'), el('span', { class: 'tenue' }, 'Analizza ogni paragrafo, anche quelli senza parole tipiche. È più lento.')),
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

// --- lettore con fonte evidenziata ---
const apriDocumento = prova(async (id, pagina = 1, paragrafo = null) => {
  const c = await api(`documenti/${id}/contenuto`);
  const disegna = (n, scelto) => {
    const info = c.pagine[n - 1], foglio = el('div', { class: 'foglio' }, el('img', { src: `/api/documenti/${id}/pagine/${n}.png`, alt: `Pagina ${n}` }));
    const posiziona = (nodo, r) => { nodo.style.left = r[0] * 100 + '%'; nodo.style.top = r[1] * 100 + '%'; nodo.style.width = (r[2] - r[0]) * 100 + '%'; nodo.style.height = (r[3] - r[1]) * 100 + '%'; return nodo; };
    const p = c.paragrafi.find(x => x.id === scelto);
    if (p?.riquadro) foglio.append(posiziona(el('div', { class: 'segno' }), p.riquadro));
    for (const w of info.incerte) foglio.append(posiziona(el('div', { class: 'incerta', title: `Lettura incerta: ${w.testo}` }), w.riquadro));
    const testi = el('div', {}, info.scansione && el('p', { class: 'tenue' }, 'Testo riconosciuto dalla scansione. Confrontalo con l\'immagine: le parole incerte sono tratteggiate.'),
      c.paragrafi.filter(x => x.numero_pagina === n).map(x => blocco(x, x.id === scelto, n)));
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
function annullabile(s, testo) { avvisa(testo, { nome: 'Annulla', fai: agisci(s, 'annulla') }, 14000); }
const conferma = s => prova(async () => { const r = await agisci(s, 'conferma')(); if (r) annullabile(s, `Nel calendario: ${r.descrizione}, ${it(r.data_calcolata)}. Avvisi: ${quandoAvvisa(r)}.`); });
const scarta = s => prova(async () => { if (await agisci(s, 'scarta')()) annullabile(s, 'Proposta scartata.'); });
function modulo(s, fine) {
  const relativa = !!s.offset, f = el('form', { 'data-aperto': '1', class: 'campo' });
  const campo = (nome, tipo, valore, altro) => el('label', {}, nome, el('input', { type: tipo, value: valore ?? '', ...altro }));
  const data = campo('Data della scadenza', 'date', s.data_calcolata), descr = campo('Descrizione', 'text', s.descrizione, { maxLength: 120, required: true });
  const titolo = campo('Titolo nelle notifiche', 'text', s.titolo_breve ?? s.descrizione, { maxLength: 80 });
  const cat = el('label', {}, 'Categoria', el('select', {}, Object.entries(CATEGORIE).map(([v, t]) => el('option', { value: v, selected: v === s.categoria }, t))));
  const ancora = relativa && campo(`Data di ${s.ancora.nome}`, 'date', s.ancora.data), valore = relativa && campo('Quantità', 'number', s.offset.valore, { min: 0, max: 3650 });
  const unita = relativa && el('label', {}, 'Unità', el('select', {}, ['giorni', 'mesi', 'anni'].map(u => el('option', { value: u, selected: u === s.offset.unita }, u))));
  const v = n => n.querySelector('input,select').value;
  f.append(el('div', { class: 'campi' }, data, descr, cat, titolo, ancora, valore, unita), el('div', { class: 'riga' }, el('button', { class: 'primario' }, 'Salva'), el('button', { type: 'button', onclick: fine }, 'Annulla')));
  f.addEventListener('submit', prova(async e => {
    e.preventDefault(); const dati = { descrizione: v(descr), categoria: v(cat), titolo_breve: v(titolo) || null };
    if (v(data) && v(data) !== s.data_calcolata) dati.data = v(data);
    else if (relativa) { dati.offset = { ...s.offset, valore: Number(v(valore)), unita: v(unita) }; dati.ancora = { ...s.ancora, data: v(ancora) || null }; }
    await api(`scadenze/${s.id}`, { metodo: 'PATCH', dati }); fine(); stato.firma = ''; await aggiorna();
  }));
  return f;
}
function proposta(s) {
  const nodo = el('article', { class: 'proposta', id: 's-' + s.id });
  const disegna = () => nodo.replaceChildren(...[
    el('div', { class: 'riga' }, el('h3', {}, s.descrizione), el('span', { class: 'livello ' + s.confidenza }, `Confidenza ${s.confidenza}`)),
    el('p', { class: 'tenue' }, `${TIPI[s.tipo]}, ${CATEGORIE[s.categoria].toLowerCase()}. ${s.documento}`),
    s.data_calcolata && el('p', { class: 'data' }, it(s.data_calcolata)), s.conseguenza && el('p', {}, el('strong', {}, s.conseguenza)),
    s.domanda && el('div', { class: 'domanda' }, el('strong', {}, s.domanda), el('form', { onsubmit: prova(async e => { e.preventDefault(); const d = e.target.querySelector('input').value; await api(`scadenze/${s.id}/ancora`, { metodo: 'POST', dati: { data: d } }); document.activeElement.blur(); stato.firma = ''; await aggiorna(); }) }, el('input', { type: 'date', required: true, 'aria-label': s.domanda }), el('button', { class: 'primario' }, 'Calcola la data'))),
    linea(s), s.avvisi.map(a => el('p', { class: 'bassa' }, ' ' + a.replace('Coerenza: ', '').replace(/^./, c => c.toUpperCase()))), s.nota_weekend && el('p', { class: 'tenue' }, s.nota_weekend),
    s.anteprima.length > 1 && el('p', { class: 'tenue' }, 'Prossimi 12 mesi: ' + s.anteprima.map(breve).join(', ')),
    el('details', { open: s.confidenza !== 'alta' }, el('summary', {}, 'Da dove viene questa data'), el('p', {}, s.calcolo), s.note_calcolo.map(n => el('p', { class: 'tenue' }, n)), el('blockquote', {}, s.evidenza.testo_blocco),
      s.documento_id && el('button', { class: 'link', onclick: () => apriDocumento(s.documento_id, s.evidenza.pagina, s.evidenza.paragrafo_id) }, s.evidenza.ocr_confidenza != null ? `Confronta con l'immagine, pagina ${s.evidenza.pagina}` : `Apri a pagina ${s.evidenza.pagina}`)),
    s.data_calcolata && el('p', { class: 'tenue' }, `Se confermi: entra nel calendario, con ${quandoAvvisa(s)}.`),
    el('div', { class: 'riga' }, el('button', { class: 'primario', disabled: !s.data_calcolata, onclick: conferma(s) }, 'Conferma'), el('button', { onclick: () => { nodo.replaceChildren(el('h3', {}, 'Modifica'), modulo(s, disegna)); nodo.querySelector('input').focus(); } }, 'Modifica'), el('button', { onclick: scarta(s) }, 'Scarta'))
  ].flat().filter(Boolean));
  disegna(); return nodo;
}
function disegnaProposte() {
  const da = stato.scadenze.filter(s => ['proposta', 'in_attesa_ancora'].includes(s.stato));
  $('#proposte').replaceChildren(...(da.length ? da.map(proposta) : [el('div', { class: 'vuoto' }, el('h3', {}, 'Niente da rivedere'), el('p', { class: 'tenue' }, 'Quando aggiungi un documento, le scadenze trovate arrivano qui e aspettano la tua conferma.'))]));
}

// --- scadenze confermate e calendario ---
const attive = () => stato.scadenze.filter(s => s.stato === 'confermata');
function tra(iso) {
  const n = Math.round((giorno(iso) - oggi()) / 864e5);
  return n < 0 ? `Scaduta il ${breve(iso)}` : n === 0 ? 'Oggi' : n === 1 ? 'Domani' : n < 60 ? `Tra ${n} giorni` : `Tra ${Math.round(n / 30.4)} mesi`;
}
function disegnaProssime() {
  const l = attive().sort((a, b) => a.data_calcolata.localeCompare(b.data_calcolata));
  $('#prossime').replaceChildren(...(l.length ? l.map(s => el('li', { class: s.superata ? 'superata' : '' }, el('strong', {}, tra(s.data_calcolata)), el('button', { class: 'nome', onclick: () => apriScheda(s.id) }, s.descrizione), el('span', { class: 'tenue' }, it(s.data_calcolata)),
    el('button', { onclick: prova(async () => { if (await agisci(s, 'completa')() && s.tipo !== 'RICORRENTE') annullabile(s, 'Segnata come fatta.'); }) }, 'Fatto'))) : [el('li', { class: 'tenue' }, 'Le scadenze che confermi compaiono qui.')]));
}
function eventi() {
  const m = new Map(), metti = (d, s, t) => m.set(d, [...(m.get(d) ?? []), { s, t }]);
  for (const s of attive()) { for (const d of s.anteprima.length ? s.anteprima : [s.data_calcolata]) metti(d, s, s.descrizione); if (s.data_contratto) metti(s.data_contratto, s, 'Fine contratto: ' + s.descrizione); }
  return m;
}
function disegnaCalendario() {
  stato.mese ??= new Date(oggi().getFullYear(), oggi().getMonth(), 1);
  const m = stato.mese, e = eventi(), vuoti = (m.getDay() + 6) % 7, quanti = new Date(m.getFullYear(), m.getMonth() + 1, 0).getDate(), ora = isoLocale(oggi());
  const sposta = n => () => { stato.mese = new Date(m.getFullYear(), m.getMonth() + n, 1); disegnaCalendario(); };
  $('#calendario').replaceChildren(el('div', { class: 'mese' }, el('button', { onclick: sposta(-1), 'aria-label': 'Mese precedente' }, '‹'), el('strong', {}, m.toLocaleDateString('it-IT', { month: 'long', year: 'numeric' })), el('button', { onclick: sposta(1), 'aria-label': 'Mese successivo' }, '›')),
    el('div', { class: 'giorni' }, ['lu', 'ma', 'me', 'gi', 've', 'sa', 'do'].map(g => el('span', { class: 'tenue' }, g)), Array.from({ length: vuoti }, () => el('span')),
      Array.from({ length: quanti }, (_, i) => { const d = isoLocale(new Date(m.getFullYear(), m.getMonth(), i + 1)), l = e.get(d), c = d === ora ? ' oggi' : '';
        return l ? el('button', { class: (d < ora ? 'passato' : 'evento') + c, title: l.map(x => x.t).join('\n'), 'aria-label': `${i + 1}: ${l.map(x => x.t).join(', ')}`, onclick: () => l.length === 1 ? apriScheda(l[0].s.id) : apriFinestra(el('div', { class: 'dentro' }, el('h3', {}, it(d)), l.map(x => el('button', { onclick: () => apriScheda(x.s.id) }, x.t)), el('div', { class: 'azioni' }, el('button', { onclick: chiudi }, 'Chiudi')))) }, String(i + 1)) : el('span', { class: c }, String(i + 1)); })));
}
const apriScheda = prova(async id => {
  const s = await api('scadenze/' + id);
  if (['proposta', 'in_attesa_ancora'].includes(s.stato)) { chiudi(); vai('inbox'); await aggiorna(); const n = document.getElementById('s-' + id); n?.scrollIntoView({ block: 'center' }); n?.classList.add('mirata'); return setTimeout(() => n?.classList.remove('mirata'), 3000); }
  const corpo = el('div', { class: 'dentro' }), stati = { confermata: 'Confermata', scartata: 'Scartata', completata: 'Completata' };
  const disegna = () => corpo.replaceChildren(...[el('h3', {}, s.descrizione), el('p', { class: 'data' }, it(s.data_calcolata)), el('p', { class: 'tenue' }, `${stati[s.stato]}. ${s.documento}`), s.conseguenza && el('p', {}, s.conseguenza), linea(s), el('p', {}, s.calcolo), s.avvisi.map(a => el('p', { class: 'bassa' }, ' ' + a)), el('blockquote', {}, s.evidenza.testo_blocco),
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
function vai(nome) { for (const n of ['chat', 'inbox']) { $('#' + n).hidden = n !== nome; $('#scheda-' + n).setAttribute('aria-selected', n === nome); } }
$('#scheda-chat').onclick = () => vai('chat'); $('#scheda-inbox').onclick = () => vai('inbox');
function messaggio(ruolo, testo, r) {
  const nodo = el('div', { class: 'msg ' + ruolo }, r?.interpretazione && r.intento === 'scadenza' && el('p', { class: 'tenue' }, r.interpretazione), el('p', {}, testo),
    r?.citazioni?.map(c => el('button', { class: 'link fonte', onclick: () => apriDocumento(c.documento_id, c.evidenza.pagina, c.evidenza.paragrafo_id) }, `Fonte: ${c.documento.replace(/\.pdf$/i, '')}, pagina ${c.evidenza.pagina}`)),
    r?.scadenze?.map(s => el('button', { class: 'link fonte', onclick: () => apriScheda(s.id) }, `${s.descrizione}${s.data_calcolata ? ', ' + breve(s.data_calcolata) : ''}`)),
    r?.alternative?.length ? el('div', { class: 'riga' }, el('button', { onclick: () => $('#ricerca').focus() }, r.alternative[0]), el('button', { onclick: () => $('#file').click() }, r.alternative[1])) : null);
  $('#messaggi').querySelector('.vuoto')?.remove(); $('#messaggi').append(nodo); nodo.scrollIntoView({ block: 'end' }); return nodo;
}
async function caricaChat() {
  const m = await api('chat'); $('#messaggi').replaceChildren();
  if (!m.length) $('#messaggi').append(el('div', { class: 'vuoto' }, el('h3', {}, 'Chiedi qualcosa ai tuoi documenti'), el('p', { class: 'tenue' }, 'Le risposte arrivano solo dai PDF che hai aggiunto, con il documento e la pagina da cui provengono.')));
  for (const x of m) messaggio(x.ruolo, x.testo, x.dati);
  $('#suggerite').replaceChildren(...['Quali scadenze ho questo mese?', 'Entro quando posso disdire?', 'Quanto devo pagare?'].map(t => el('button', { onclick: () => invia(t) }, t)));
}
const invia = prova(async testo => {
  if (!testo || $('#messaggio').disabled) return;
  messaggio('utente', testo); const attesa = messaggio('offload', 'Cerco nei documenti…'); $('#messaggio').disabled = true;
  try { const r = await api('chat', { metodo: 'POST', dati: { testo } }); attesa.remove(); messaggio('offload', r.testo, r); await aggiorna(); }
  catch (e) { attesa.remove(); messaggio('offload', e.message); }
  finally { $('#messaggio').disabled = false; $('#messaggio').focus(); }
});
$('#modulo-chat').addEventListener('submit', e => { e.preventDefault(); const t = $('#messaggio').value.trim(); $('#messaggio').value = ''; invia(t); });

// --- ricerca globale ---
let attesaRicerca;
$('#modulo-ricerca').addEventListener('submit', e => e.preventDefault());
$('#ricerca').addEventListener('input', () => { clearTimeout(attesaRicerca); attesaRicerca = setTimeout(prova(async () => {
  const q = $('#ricerca').value.trim(), box = $('#risultati'); if (q.length < 2) return box.hidden = true;
  const r = await api('ricerca', { metodo: 'POST', dati: { testo: q } }), chiudiBox = f => () => { box.hidden = true; f(); };
  const gruppo = (t, l) => l.length ? [el('p', { class: 'tenue' }, t), ...l] : [];
  const nodi = [...gruppo('Documenti', r.documenti.map(d => el('button', { onclick: chiudiBox(() => apriDocumento(d.id)) }, d.nome))), ...gruppo('Scadenze', r.scadenze.map(s => el('button', { onclick: chiudiBox(() => apriScheda(s.id)) }, s.descrizione + (s.data ? `, ${breve(s.data)}` : '')))),
    ...gruppo('Nel testo', r.paragrafi.map(p => el('button', { onclick: chiudiBox(() => apriDocumento(p.documento_id, p.pagina, p.id)) }, `${p.documento}, pagina ${p.pagina}: ${p.estratto}`))), ...gruppo('Chat', r.chat.map(m => el('button', { onclick: chiudiBox(() => vai('chat')) }, m.estratto)))];
  box.replaceChildren(...(nodi.length ? nodi : [el('p', {}, 'Nessun risultato.')])); box.hidden = false;
}), 200); });
addEventListener('click', e => { if (!e.target.closest('#modulo-ricerca')) $('#risultati').hidden = true; });
addEventListener('keydown', e => { if (e.key === 'Escape') $('#risultati').hidden = true; });

// --- impostazioni ---
$('#apri-impostazioni').onclick = prova(async () => {
  const i = await api('impostazioni');
  const spunta = (t, v) => { const n = el('input', { type: 'checkbox', checked: v }); return [n, el('label', { class: 'spunta' }, n, el('span', {}, t))]; };
  const campo = (t, a) => { const n = el('input', a); return [n, el('label', { class: 'campo' }, t, n)]; };
  const [avvio, lAvvio] = spunta('Avvisami anche quando Offload è chiuso. Un piccolo servizio parte al login e mostra le notifiche.', i.avvio_automatico);
  const [riservata, lRiservata] = spunta('Modalità riservata: nelle notifiche compare «Scadenza #12» invece del titolo.', i.modalita_riservata), [mattino, lMattino] = spunta('Riepilogo del mattino con le scadenze dei prossimi 7 giorni.', i.riepilogo_mattutino);
  const [silenzio, lSilenzio] = spunta('Ore di silenzio', i.silenzio_attivo), [da, lDa] = campo('Dalle', { type: 'time', value: i.silenzio_inizio }), [a, lA] = campo('Alle', { type: 'time', value: i.silenzio_fine });
  const [blocco, lBlocco] = campo('Blocca dopo minuti di inattività', { type: 'number', min: 1, max: 240, value: i.minuti_blocco }), [ora, lOra] = campo('Ora dei promemoria', { type: 'number', min: 0, max: 23, value: i.ora_promemoria });
  const giorni = Object.entries(CATEGORIE).map(([k, t]) => [k, ...campo(t, { value: i.promemoria[k].join(', '), pattern: '[0-9, ]*' })]);
  const f = el('form', { class: 'dentro' }, el('h3', {}, 'Impostazioni'), lAvvio, i.avvio_automatico && i.notifiche_negate && el('p', { class: 'attenzione' }, 'Il sistema non permette le notifiche con i pulsanti. Su Mac attivale in Impostazioni di Sistema > Notifiche > Python. Intanto ricevi avvisi semplici.'), lRiservata, lMattino, lSilenzio, el('div', { class: 'campi' }, lDa, lA, lOra, lBlocco), el('p', {}, 'Quanti giorni prima vuoi essere avvisato (separa con una virgola; 0 è il giorno stesso)'), el('div', { class: 'campi' }, giorni.map(g => g[2])),
    el('div', { class: 'azioni' }, el('button', { type: 'button', onclick: chiudi }, 'Annulla'), el('button', { class: 'primario' }, 'Salva')), el('h3', {}, 'I tuoi dati'), el('p', { class: 'tenue' }, `Modello: ${i.modello}. Cartella: ${i.cartella_dati}`),
    el('div', { class: 'riga' }, el('button', { type: 'button', onclick: esportaTutto }, 'Esporta tutto'), el('button', { type: 'button', onclick: prova(async () => { await api('chat', { metodo: 'DELETE' }); await caricaChat(); avvisa('Chat svuotata.'); }) }, 'Svuota la chat'), i.portachiavi && el('button', { type: 'button', onclick: prova(async () => { await api('portachiavi', { metodo: 'DELETE' }); chiudi(); avvisa('Chiave tolta dal portachiavi.'); }) }, 'Togli la chiave dal portachiavi'), el('button', { type: 'button', class: 'pericolo', onclick: cancellaTutto }, 'Cancella tutti i dati')));
  f.addEventListener('submit', prova(async e => {
    e.preventDefault(); const lista = t => [...new Set(t.split(',').map(x => x.trim()).filter(Boolean).map(Number))].filter(n => n <= 365).sort((x, y) => y - x);
    await api('impostazioni', { metodo: 'PUT', dati: { modalita_riservata: riservata.checked, riepilogo_mattutino: mattino.checked, silenzio_attivo: silenzio.checked, silenzio_inizio: da.value, silenzio_fine: a.value, ora_promemoria: Number(ora.value), minuti_blocco: Number(blocco.value), promemoria: Object.fromEntries(giorni.map(([k, n]) => [k, lista(n.value)])) } });
    if (avvio.checked !== i.avvio_automatico) await api('avvio-automatico', { metodo: avvio.checked ? 'POST' : 'DELETE' });
    chiudi(); avvisa('Impostazioni salvate.'); stato.firma = ''; await aggiorna();
  })); apriFinestra(f);
});
function esportaTutto() {
  const p = el('input', { type: 'password', minLength: 10, required: true, autocomplete: 'off' });
  apriFinestra(el('form', { class: 'dentro', onsubmit: prova(async e => { e.preventDefault(); scarica(await api('esporta/tutto', { metodo: 'POST', dati: { passphrase: p.value } }), 'offload-archivio.offload'); chiudi(); }) }, el('h3', {}, 'Esporta tutto'), el('p', {}, 'Crea un file cifrato con documenti, scadenze e chat. Per aprirlo servirà questa passphrase.'), el('label', { class: 'campo' }, 'Passphrase del file (almeno 10 caratteri)', p), el('div', { class: 'azioni' }, el('button', { type: 'button', onclick: chiudi }, 'Annulla'), el('button', { class: 'primario' }, 'Esporta'))));
}
function cancellaTutto() {
  const c = el('input', { autocomplete: 'off', required: true });
  apriFinestra(el('form', { class: 'dentro', onsubmit: prova(async e => { e.preventDefault(); await api('cancella-tutto', { metodo: 'POST', dati: { conferma: c.value } }); await mostraAccesso(); }) }, el('h3', {}, 'Cancellare tutti i dati?'), el('p', {}, `Verranno eliminati ${stato.documenti.length} documenti, ${stato.scadenze.length} scadenze, la chat e le impostazioni. Non si può annullare.`), el('label', { class: 'campo' }, 'Scrivi CANCELLA per confermare', c), el('div', { class: 'azioni' }, el('button', { type: 'button', onclick: chiudi }, 'Tieni i dati'), el('button', { class: 'pericolo' }, 'Cancella tutto'))));
}

// --- collegamenti dalle notifiche ---
function vaiAlCollegamento() { const m = location.hash.match(/^#scadenza=([0-9a-f]{32})$/); if (m) { history.replaceState(null, '', '/'); apriScheda(m[1]); } }
addEventListener('hashchange', () => { if (!$('#app').hidden) vaiAlCollegamento(); });
(async () => { try { stato.info = await api('stato'); if (stato.info.sbloccato) { try { return await entra(); } catch { /* sessione di un altro browser */ } } await mostraAccesso(); } catch (e) { avvisa(e.message, null, 60000); } })();
