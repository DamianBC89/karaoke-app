'use strict';
const $ = id => document.getElementById(id);
const el = (t, p = {}, ...h) => { const e = Object.assign(document.createElement(t), p); e.append(...h); return e; };
const mmss = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
async function api(url, op = {}) {
  if (op.json !== undefined) { op.body = JSON.stringify(op.json); op.headers = { 'Content-Type': 'application/json' }; }
  let r;
  try { r = await fetch('/api' + url, op); } catch { throw new Error('La app no responde. Ábrela de nuevo con Karaoke.cmd.'); }
  if (!r.ok) { const d = await r.json().catch(() => ({})); throw new Error(typeof d.detail === 'string' ? d.detail : 'Falló la operación. Intenta de nuevo.'); }
  return r;
}
const apij = async (u, o) => (await api(u, o)).json();
const avisar = t => { $('aviso').textContent = t; };
let relojMsg;
function alerta(t) { $('msg').textContent = t; $('msg').hidden = false; clearTimeout(relojMsg); relojMsg = setTimeout(() => { $('msg').hidden = true; }, 7000); }
const aqui = fn => async (...a) => { try { await fn(...a); } catch (e) { $('escenario').hidden ? alerta(e.message) : avisar(e.message); } };

/* ---------- biblioteca ---------- */
let canciones = [], firma = '', filtro = '';
async function cargar() {
  try { canciones = await apij('/canciones'); } catch (e) { alerta(e.message); return; }
  const f = JSON.stringify(canciones);
  if (f !== firma) { firma = f; pintarLista(); }
}
function pintarLista() {
  const sin = s => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
  const q = sin($('buscar').value);
  const artistas = [...new Set(canciones.map(c => c.artista).filter(Boolean))].sort();
  if (!artistas.includes(filtro)) filtro = '';
  $('chips').hidden = artistas.length < 2;
  $('chips').replaceChildren(...['', ...artistas].map(a => el('button', { textContent: a || 'Todas', ariaPressed: String(a === filtro), onclick: () => { filtro = a; pintarLista(); } })));
  const v = canciones.filter(c => (!filtro || c.artista === filtro) && sin(c.titulo + ' ' + (c.artista || '')).includes(q));
  $('lista').replaceChildren(...v.map(c => {
    const li = el('li', {}, tarjeta(c)), pie = el('div', { className: 'pie' });
    if (c.estado === 'error') pie.append(el('button', { textContent: 'Reintentar', onclick: aqui(async () => { await api(`/canciones/${c.id}/sincronizar`, { method: 'POST', json: {} }); cargar(); }) }));
    if (c.estado !== 'procesando') { pie.append(botonBorrar(() => api(`/canciones/${c.id}`, { method: 'DELETE' }).then(cargar))); li.append(pie); }
    return li;
  }));
  if (!v.length) $('lista').append(el('li', { className: 'vacio', textContent: canciones.length ? 'Ninguna canción coincide con tu búsqueda.' : 'Todavía no hay canciones. Pulsa «Agregar» y trae una de tu computadora o de YouTube: la app le quita la voz y sincroniza la letra.' }));
}
const TONOS = ['#1b1f8f', '#8f1b52', '#0f5e5a', '#6a3d00', '#4d1b8f', '#1c5a2a'];
function tarjeta(c) {
  const m = el('span', { className: 'mini' }, el('span', { className: 'nombre', textContent: c.titulo }));
  m.style.background = TONOS[parseInt(c.id.slice(0, 4), 16) % TONOS.length];
  if (c.estado === 'lista' && !c.sin_portada) {
    const im = el('img', { alt: '', src: `/api/canciones/${c.id}/portada` });
    im.style.position = 'absolute'; im.onerror = () => im.remove();
    m.append(im);
  }
  if (c.duracion) m.append(el('span', { className: 'dur', textContent: mmss(c.duracion) }));
  if (c.estado === 'procesando') m.append(el('span', { className: 'paso', textContent: c.paso + '…' }));
  return el('button', { className: 'abrir', disabled: c.estado !== 'lista', onclick: aqui(() => { if (!grab && !ocupado) return abrir(c.id); }) }, m,
    el('span', {}, el('b', { textContent: c.titulo }), el('span', { className: c.estado === 'error' ? 'det mal' : 'det', textContent: c.estado === 'error' ? c.error : c.artista || '' })));
}
function botonBorrar(fn) { // dos toques: el primero pregunta
  const b = el('button', { textContent: 'Borrar' });
  b.onclick = aqui(async () => {
    if (b.dataset.seguro) return fn();
    b.dataset.seguro = 1; b.textContent = '¿Seguro? Borrar';
    setTimeout(() => { delete b.dataset.seguro; b.textContent = 'Borrar'; }, 4000);
  });
  return b;
}
$('buscar').oninput = () => { if (!$('biblioteca').hidden) pintarLista(); };
$('buscar').onkeydown = e => { if (e.key === 'Enter' && $('biblioteca').hidden) $('volver').click(); };
$('marca').onclick = () => $('volver').click();
$('verExportados').onclick = aqui(() => api('/abrir-carpeta', { method: 'POST' }));
document.addEventListener('click', e => { if (!$('agregar').contains(e.target) || e.target.closest('#agregar div')) $('agregar').open = false; });
setInterval(() => { if (!$('biblioteca').hidden) cargar(); }, 2500);
for (const [bt, dl] of [['abrirArchivo', 'dArchivo'], ['abrirYt', 'dYt'], ['abrirVoces', 'dVoces'], ['abrirCarpeta', 'dCarpeta']]) {
  $(bt).onclick = () => { $(dl).querySelector('.error').textContent = ''; $(dl).showModal(); };
  $(dl).querySelector('.cancelar').onclick = () => $(dl).close();
}
$('dArchivo').querySelector('[name=archivo]').onchange = e => {
  const f = e.target.form, n = (e.target.files[0]?.name || '').replace(/\.[^.]+$/, '');
  if (f.titulo.value) return;
  const m = n.match(/^(.+?) - (.+)$/);
  f.titulo.value = m ? m[2] : n;
  if (m && !f.artista.value) f.artista.value = m[1];
};
function enviar(dl, fn) {
  const f = $(dl).querySelector('form');
  f.onsubmit = async e => {
    e.preventDefault();
    const b = f.querySelector('.fuerte'); b.disabled = true;
    try { await fn(f); f.reset(); $(dl).close(); cargar(); } catch (x) { f.querySelector('.error').textContent = x.message; }
    b.disabled = false;
  };
}
enviar('dArchivo', f => api('/canciones', { method: 'POST', body: new FormData(f) }));
enviar('dYt', f => api('/youtube', { method: 'POST', json: Object.fromEntries(new FormData(f)) }));

/* ---------- reproductor ---------- */
let ctx, buffer, fuente, inicio = 0, punto = 0, sonando = false, carga = 0;
const contexto = () => { ctx ||= new AudioContext({ latencyHint: 'interactive' }); return ctx; };
async function bajarBuffer(url) { const r = await api(url); return contexto().decodeAudioData(await r.arrayBuffer()); }
const crudo = () => sonando ? ctx.currentTime - inicio : punto;
const latencia = () => ctx?.outputLatency || ctx?.baseLatency || 0;
const ahora = () => Math.max(0, Math.min(buffer?.duration || 0, sonando ? crudo() - latencia() : punto));
function arrancar(desde, cuando) {
  detener(false);
  fuente = ctx.createBufferSource(); fuente.buffer = buffer; fuente.connect(ctx.destination);
  const t = cuando ?? ctx.currentTime + 0.05;
  fuente.start(t, desde); inicio = t - desde; sonando = true;
  const yo = fuente;
  fuente.onended = () => { if (fuente !== yo || !sonando) return; detener(false); punto = 0; if (grab) terminarGrabacion(); };
  botones();
}
function detener(guardar = true) {
  if (guardar && sonando) punto = Math.max(0, Math.min(crudo(), buffer.duration));
  sonando = false;
  if (fuente) { fuente.onended = null; try { fuente.stop(); } catch { } fuente.disconnect(); fuente = null; }
  botones();
}
async function alternar() {
  if (!buffer) return;
  await contexto().resume();
  if (sonando) detener(); else arrancar(punto >= buffer.duration - 0.05 ? 0 : punto);
}
function saltar(t) { punto = t; if (sonando) arrancar(t); }
function botones() {
  const g = !!grab;
  $('tocar').querySelector('use').setAttribute('href', sonando ? '#pausa' : '#play'); $('tocar').ariaLabel = sonando ? 'Pausar' : 'Tocar';
  $('edTocar').textContent = sonando ? 'Pausar' : 'Tocar con voz';
  for (const i of ['tocar', 'pos', 'menos', 'mas', 'usarTono']) $(i).disabled = g || !buffer;
  for (const i of ['volver', 'marca', 'irEditor', 'bajarVideo', 'abrirVoces']) $(i).disabled = g;
  $('grabar').disabled = !buffer || ocupado;
  $('grabar').textContent = g ? 'Terminar grabación' : 'Grabarme';
  $('grabar').classList.toggle('activo', g);
}

/* ---------- escenario ---------- */
let cancion, tono = 0, lineas = [], actual = -2, grab = null, ocupado = false;
function ver(q) { for (const s of ['biblioteca', 'escenario', 'editor', 'cdg']) $(s).hidden = s !== q; $('lado').hidden = q === 'escenario' && innerWidth > 640; $('volver').classList.toggle('aqui', q === 'biblioteca'); $('irCdg').classList.toggle('aqui', q === 'cdg'); scrollTo(0, 0); }
async function abrir(id) {
  detener(false);
  cancion = await apij('/canciones/' + id);
  lineas = cancion.lineas; tono = 0; punto = 0; actual = -2; buffer = null;
  $('rotulo').textContent = cancion.titulo; $('artista').textContent = cancion.artista || '';
  $('siguientes').replaceChildren(...canciones.filter(c => c.estado === 'lista' && c.id !== id).slice(0, 30).map(c => el('li', {}, tarjeta(c))));
  $('tono').textContent = '0';
  ver('escenario'); pintarTomas(); avisar(''); pintarConsejo();
  const c = cancion;
  if (!c.rango) apij(`/canciones/${c.id}/tono`, { method: 'POST' }).then(r => { c.rango = r; if (cancion === c) pintarConsejo(); }).catch(() => { if (cancion === c) $('rangoTxt').textContent = 'No pude reconocer el tono.'; });
  return ponerTono(0);
}
async function ponerTono(n) {
  const turno = ++carga;
  avisar('Preparando la pista…');
  for (const i of ['menos', 'mas', 'grabar', 'tocar', 'usarTono']) $(i).disabled = true;
  try {
    const b = await bajarBuffer(`/canciones/${cancion.id}/audio?tono=${n}`);
    if (turno !== carga) return;
    const seguia = sonando, t = crudo();
    buffer = b; tono = n;
    $('tono').textContent = signo(n); pintarConsejo();
    $('pos').max = b.duration; $('t1').textContent = mmss(b.duration); avisar('');
    if (seguia) arrancar(Math.max(0, t));
  } finally { if (turno === carga) botones(); }
}
$('menos').onclick = aqui(() => tono > -7 && ponerTono(tono - 1));
$('mas').onclick = aqui(() => tono < 7 && ponerTono(tono + 1));
$('tocar').onclick = aqui(alternar);
$('pos').oninput = e => saltar(+e.target.value);
$('volver').onclick = () => { if (!$('biblioteca').hidden) return; if (!$('cdg').hidden) { ver('biblioteca'); return cargar(); } if (!$('editor').hidden) return $('edVolver').click(); carga++; detener(false); buffer = null; $('tomas').replaceChildren(); $('siguientes').replaceChildren(); if (document.fullscreenElement) document.exitFullscreen(); ver('biblioteca'); pintarLista(); cargar(); };
$('letra').onclick = () => { if (!$('tocar').disabled) $('tocar').click(); };
$('pantalla').onclick = () => document.fullscreenElement ? document.exitFullscreen() : $('reproductor').requestFullscreen();
$('bajarVideo').onclick = aqui(async () => {
  $('bajarVideo').disabled = true; avisar('Armando el video…');
  try {
    exportado((await apij(`/canciones/${cancion.id}/video?tono=${tono}`, { method: 'POST' })).archivo);
  } finally { botones(); }
});
function exportado(n) { $('aviso').replaceChildren(`Exportado: ${n}. `, el('button', { textContent: 'Abrir carpeta', onclick: aqui(() => api('/abrir-carpeta', { method: 'POST' })) })); }
document.addEventListener('keydown', e => {
  if (e.code === 'Space' && !$('escenario').hidden && buffer && !grab && !/INPUT|BUTTON|TEXTAREA|AUDIO/.test(e.target.tagName)) { e.preventDefault(); alternar(); }
  if (e.code === 'F2' && !$('editor').hidden) { e.preventDefault(); marcar(); }
});

const texto = l => l.palabras.map(w => w.t).join(' ');
function pintarLetra(t) {
  // El renglón nuevo entra 1.5 s antes, o en cuanto acaba el anterior.
  let k = -1;
  for (let i = 0; i < lineas.length; i++) {
    const s = lineas[i].palabras[0].s, prev = i ? lineas[i - 1].palabras.at(-1).e : 0;
    if (t >= Math.max(s - 1.5, Math.min(prev, s))) k = i;
  }
  if (k !== actual) {
    actual = k;
    const d = [];
    if (k < 0) d.push(el('div', { textContent: cancion.titulo }), el('div', { className: 'sig', textContent: cancion.artista || '' }));
    else {
      d.push(el('div', { className: 'ant', textContent: k ? texto(lineas[k - 1]) : ' ' }));
      const r = el('div');
      lineas[k].palabras.forEach((w, j) => { if (j) r.append(' '); r.append(el('span', { className: 'pal', textContent: w.t })); });
      d.push(r);
    }
    d.push(el('div', { className: 'sig', textContent: lineas[k + 1] ? texto(lineas[k + 1]) : ' ' }), el('div', { className: 'sig cuenta', textContent: ' ' }));
    $('letra').replaceChildren(...d);
  }
  if (k >= 0) $('letra').querySelectorAll('.pal').forEach((s, j) => {
    const w = lineas[k].palabras[j], p = Math.max(0, Math.min(1, (t - w.s) / Math.max(.05, w.e - w.s)));
    s.style.backgroundPositionX = (100 - p * 100) + '%';
  });
  const j = lineas.findIndex(l => l.palabras[0].s > t), c = $('letra').lastChild;
  const falta = j >= 0 ? lineas[j].palabras[0].s - t : 9, antes = j > 0 ? lineas[j - 1].palabras.at(-1).e : 0;
  if (c) c.textContent = j >= 0 && falta <= 3 && lineas[j].palabras[0].s - antes > 5 ? '●'.repeat(Math.ceil(falta)) : ' ';
}
(function cuadro() {
  requestAnimationFrame(cuadro);
  if (!$('escenario').hidden && buffer) { const t = ahora(); pintarLetra(t); $('t0').textContent = mmss(t); $('pos').value = t; }
  if (!$('editor').hidden) { const t = ahora(); $('edT').textContent = `${mmss(t)}.${Math.floor(t * 10) % 10}`; }
})();

/* ---------- grabación ---------- */
const PROC = `registerProcessor('cap',class extends AudioWorkletProcessor{process(i){const c=i[0][0];if(c)this.port.postMessage({f:currentFrame,d:c.slice()});return true}})`;
let modulo;
async function grabarse() {
  ocupado = true; botones();
  let flujo;
  try {
    const c = contexto(); await c.resume();
    try { flujo = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 1 } }); }
    catch { throw new Error('No pude usar el micrófono. Conéctalo y dale permiso en el navegador.'); }
    modulo ||= c.audioWorklet.addModule(URL.createObjectURL(new Blob([PROC], { type: 'text/javascript' })));
    await modulo;
    const ent = c.createMediaStreamSource(flujo), nodo = new AudioWorkletNode(c, 'cap'), mudo = c.createGain();
    mudo.gain.value = 0; ent.connect(nodo).connect(mudo).connect(c.destination);
    const g = { flujo, ent, nodo, trozos: [], frame0: null, t0: null };
    nodo.port.onmessage = e => {
      g.frame0 ??= e.data.f; g.trozos.push(e.data.d);
      let p = 0; for (const x of e.data.d) p = Math.max(p, Math.abs(x));
      $('nivel').value = Math.max(p, $('nivel').value * .93);
    };
    grab = g; $('nivelFila').hidden = false;
    if (buffer) { detener(false); punto = 0; g.t0 = c.currentTime + 0.4; arrancar(0, g.t0); }
    avisar(buffer ? 'Grabando. Usa audífonos para que la pista no se meta al micrófono.' : 'Grabando solo tu voz.');
  } catch (e) { flujo?.getTracks().forEach(t => t.stop()); throw e; } finally { ocupado = false; botones(); }
}
async function terminarGrabacion() {
  const g = grab; if (!g) return;
  grab = null; ocupado = true;
  detener(false); punto = 0;
  g.nodo.port.onmessage = null; g.ent.disconnect(); g.nodo.disconnect(); g.flujo.getTracks().forEach(t => t.stop());
  $('nivelFila').hidden = true; botones();
  try {
    const n = g.trozos.reduce((a, x) => a + x.length, 0);
    if (!n) throw new Error('El micrófono no entregó audio. Revisa que sea el correcto.');
    const pcm = new Int16Array(n); let k = 0, pico = 0;
    for (const t of g.trozos) for (const x of t) { pico = Math.max(pico, Math.abs(x)); pcm[k++] = Math.max(-1, Math.min(1, x)) * 32767; }
    // Desfase exacto entre la primera muestra y la pista, más lo que tarda en salir el sonido.
    const ms = g.t0 === null ? 0 : Math.round((g.t0 - g.frame0 / ctx.sampleRate + latencia()) * 1000);
    const f = new FormData();
    f.append('audio', wav(pcm, ctx.sampleRate), 'toma.wav');
    f.append('tono', g.t0 === null ? 0 : tono); f.append('retraso', Math.max(-2000, Math.min(2000, ms)));
    avisar('Guardando la grabación…');
    cancion.tomas.unshift(await apij(`/canciones/${cancion.id}/tomas`, { method: 'POST', body: f })); pintarTomas();
    avisar(pico < 0.005 ? 'Guardada, pero casi no se oye nada. Revisa el micrófono.' : pico > .99 ? 'Guardada, pero se saturó. Baja el volumen del micrófono.' : 'Grabación guardada.');
  } catch (e) { avisar(e.message); } finally { ocupado = false; botones(); }
}
function wav(pcm, sr) {
  const h = new DataView(new ArrayBuffer(44)), s = (o, t) => [...t].forEach((c, i) => h.setUint8(o + i, c.charCodeAt(0)));
  s(0, 'RIFF'); h.setUint32(4, 36 + pcm.byteLength, true); s(8, 'WAVEfmt '); h.setUint32(16, 16, true); h.setUint16(20, 1, true); h.setUint16(22, 1, true);
  h.setUint32(24, sr, true); h.setUint32(28, sr * 2, true); h.setUint16(32, 2, true); h.setUint16(34, 16, true); s(36, 'data'); h.setUint32(40, pcm.byteLength, true);
  return new Blob([h, pcm], { type: 'audio/wav' });
}
$('grabar').onclick = aqui(() => grab ? terminarGrabacion() : grabarse());
addEventListener('beforeunload', e => { if (grab || ocupado || sucio) e.preventDefault(); });
function pintarTomas() {
  $('tomasTit').hidden = !cancion.tomas.length;
  $('tomas').replaceChildren(...cancion.tomas.map(t => {
    const voz = el('input', { type: 'range', min: 0, max: 3, step: .1, value: t.voz ?? 1 }), pista = el('input', { type: 'range', min: 0, max: 1.5, step: .1, value: t.pista ?? .8 });
    const ret = el('input', { type: 'number', step: 10, min: -2000, max: 2000, value: t.retraso }), au = el('audio', { controls: true, hidden: true });
    voz.oninput = () => { t.voz = +voz.value; }; pista.oninput = () => { t.pista = +pista.value; }; ret.oninput = () => { t.retraso = Math.round(+ret.value); };
    t.efectos = { ...FABRICA, ...t.efectos };
    const mezcla = exp => api(`/canciones/${cancion.id}/tomas/${t.id}/mezcla?exportar=${!!exp}`, { method: 'POST', json: { retraso: Math.round(+ret.value), voz: +voz.value, pista: +pista.value, efectos: t.efectos } });
    const nombre = `${new Date(t.creada * 1000).toLocaleString('es-MX', { dateStyle: 'medium', timeStyle: 'short' })}, ${mmss(t.duracion)}${t.tono ? `, tono ${signo(t.tono)}` : ''}`;
    const trabajar = fn => aqui(async e => { const b = e.currentTarget; b.disabled = true; try { await fn(); } finally { b.disabled = false; } });
    const fila = el('div', { className: 'toma' }, el('span', { textContent: nombre }), el('label', {}, 'Voz', voz), el('label', {}, 'Pista', pista), el('label', {}, 'Adelantar mi voz (ms)', ret),
      el('button', { textContent: 'Efectos', onclick: () => abrirEfectos(t, mezcla) }),
      el('button', { textContent: 'Escuchar mezcla', onclick: trabajar(async () => { detener(); await sonar(au, mezcla); }) }),
      el('button', { textContent: 'Exportar MP3', onclick: trabajar(async () => { avisar('Armando el MP3…'); exportado((await (await mezcla(true)).json()).archivo); }) }),
      botonBorrar(async () => { await api(`/canciones/${cancion.id}/tomas/${t.id}`, { method: 'DELETE' }); cancion.tomas = cancion.tomas.filter(x => x !== t); pintarTomas(); }), au);
    return fila;
  }));
}

async function sonar(au, mezcla) {
  const b = await (await mezcla()).blob(), t = au.src ? au.currentTime : 0;
  URL.revokeObjectURL(au.src); au.src = URL.createObjectURL(b); au.hidden = false; au.currentTime = t; await au.play();
}

/* ---------- efectos ---------- */
const FABRICA = { ruido: 0, graves: 0, agudos: 0, cuerpo: 40, coro: 0, eco: 0, eco_ms: 220, reverb: 0, salon: 40 };
const PRESETS = { 'Natural': {}, 'Estudio': { ruido: 30, agudos: 2, cuerpo: 60, reverb: 15, salon: 20 }, 'Salón': { reverb: 40, salon: 50 }, 'Concierto': { cuerpo: 60, eco: 30, eco_ms: 320, reverb: 50, salon: 85 }, 'Balada': { agudos: 1, coro: 25, eco: 25, eco_ms: 280, reverb: 35, salon: 60 } };
let efToma, efMezcla;
const niveles = [...document.querySelectorAll('[data-ef]')];
function pintarNiveles() { for (const n of niveles) { n.value = efToma.efectos[n.dataset.ef]; dibujarPerilla(n); } }
function abrirEfectos(t, mezcla) {
  detener(); document.querySelectorAll('#tomas audio').forEach(a => a.pause());
  efToma = t; efMezcla = mezcla; pintarNiveles();
  $('efAudio').hidden = true; $('efAudio').removeAttribute('src'); $('dEfectos').querySelector('.error').textContent = '';
  $('dEfectos').showModal();
}
// Perillas: arrastrar arriba/abajo, rueda, flechas; doble clic = de fábrica.
function dibujarPerilla(n) {
  const g = n.parentElement.querySelector('.giro'), a = +n.min, b = +n.max, v = +n.value, f = (v - a) / (b - a);
  const ang = x => (-135 + 270 * x) * Math.PI / 180, pt = (x, r) => [50 + r * Math.sin(ang(x)), 50 - r * Math.cos(ang(x))];
  const arco = (x0, x1) => { const [p, q] = pt(x0, 42), [r, s] = pt(x1, 42); return `M${p} ${q}A42 42 0 ${Math.abs(x1 - x0) > 2 / 3 ? 1 : 0} ${x1 > x0 ? 1 : 0} ${r} ${s}`; };
  const cero = a < 0 ? .5 : 0, [px, py] = pt(f, 22);
  let marcas = ''; for (let k = 0; k <= 10; k++) { const [x1, y1] = pt(k / 10, 47), [x2, y2] = pt(k / 10, k % 5 ? 44 : 42.5); marcas += `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}"/>`; }
  g.innerHTML = `<svg viewBox="0 0 100 100" aria-hidden="true"><g stroke="#6a6a72" stroke-width="1.6">${marcas}</g>
    <path d="${arco(0, 1)}" fill="none" stroke="#2c2c31" stroke-width="5" stroke-linecap="round"/>
    ${Math.abs(f - cero) > .004 ? `<path d="${arco(Math.min(cero, f), Math.max(cero, f))}" fill="none" stroke="#ffb44a" stroke-width="5" stroke-linecap="round"/>` : ''}
    <circle cx="50" cy="50" r="33" fill="url(#metal)"/><circle cx="50" cy="50" r="33" fill="none" stroke="#000" stroke-opacity=".55" stroke-width="2"/>
    <circle cx="50" cy="50" r="27" fill="#26262b" stroke="#ffffff1c"/>
    <line x1="50" y1="50" x2="${px}" y2="${py}" stroke="#f4f4f6" stroke-width="4.5" stroke-linecap="round" transform="translate(${(px - 50) * .25} ${(py - 50) * .25})"/></svg>`;
  g.ariaValueMin = a; g.ariaValueMax = b; g.ariaValueNow = v; g.ariaValueText = v + g.dataset.unidad;
  n.nextElementSibling.value = (a < 0 && v > 0 ? '+' : '') + v + g.dataset.unidad;
}
document.body.insertAdjacentHTML('beforeend', '<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs><radialGradient id="metal" cx=".35" cy=".3" r=".9"><stop offset="0" stop-color="#6b6b73"/><stop offset=".55" stop-color="#3a3a40"/><stop offset="1" stop-color="#1c1c20"/></radialGradient></defs></svg>');
function ponerNivel(n, v) {
  v = Math.round(Math.max(+n.min, Math.min(+n.max, v)));
  if (v === +n.value) return;
  n.value = v; efToma.efectos[n.dataset.ef] = v; dibujarPerilla(n);
}
for (const n of niveles) {
  const g = n.parentElement.querySelector('.giro'), paso = (+n.max - +n.min) / 100;
  let y0, v0;
  g.onpointerdown = e => { g.setPointerCapture(e.pointerId); y0 = e.clientY; v0 = +n.value; g.focus(); };
  g.onpointermove = e => { if (y0 === undefined) return; ponerNivel(n, v0 + (y0 - e.clientY) * (+n.max - +n.min) / (e.shiftKey ? 600 : 180)); };
  g.onpointerup = g.onpointercancel = () => { y0 = undefined; };
  g.onwheel = e => { e.preventDefault(); ponerNivel(n, +n.value + Math.sign(-e.deltaY) * Math.max(1, Math.round(paso * 2))); };
  g.ondblclick = () => ponerNivel(n, FABRICA[n.dataset.ef]);
  g.onkeydown = e => {
    const d = { ArrowUp: 1, ArrowRight: 1, ArrowDown: -1, ArrowLeft: -1, PageUp: 10, PageDown: -10 }[e.key];
    if (d) ponerNivel(n, +n.value + d * Math.max(1, Math.round(paso)));
    else if (e.key === 'Home') ponerNivel(n, +n.min); else if (e.key === 'End') ponerNivel(n, +n.max); else return;
    e.preventDefault();
  };
}
for (const [k, v] of Object.entries(PRESETS)) $('presets').append(el('button', { textContent: k, onclick: () => { efToma.efectos = { ...FABRICA, ...v }; pintarNiveles(); } }));
$('efOir').onclick = async () => {
  const er = $('dEfectos').querySelector('.error'); er.textContent = ''; $('efOir').disabled = true;
  try { await sonar($('efAudio'), efMezcla); if (!$('dEfectos').open) $('efAudio').pause(); } catch (e) { er.textContent = e.message; } finally { $('efOir').disabled = false; }
};
$('efListo').onclick = () => $('dEfectos').close();
$('dEfectos').onclose = () => $('efAudio').pause();

/* ---------- tono según la voz ---------- */
const NOTAS = ['Do', 'Do#', 'Re', 'Re#', 'Mi', 'Fa', 'Fa#', 'Sol', 'Sol#', 'La', 'La#', 'Si'];
const signo = n => n > 0 ? '+' + n : '' + n;
const nota = m => NOTAS[m % 12] + (Math.floor(m / 12) - 1);
let perfiles = [];
// El tono que deja la melodía dentro de la voz. Quien canta puede ir una octava arriba o abajo.
function sugerir(r, p) {
  let mejor;
  for (let n = -7; n <= 7; n++) for (const oct of [0, -12, 12]) {
    const arriba = Math.max(0, r.hi + n + oct - p.hi), abajo = Math.max(0, p.lo - (r.lo + n + oct));
    const costo = arriba * 10 + abajo * 8 + Math.abs(n) + (oct ? 6 : 0);
    if (!mejor || costo < mejor.costo) mejor = { costo, n, oct, arriba, abajo };
  }
  return mejor;
}
const semis = n => `${n} ${n === 1 ? 'semitono' : 'semitonos'}`;
function pintarConsejo() {
  const r = cancion?.rango;
  $('usarTono').hidden = true; $('consejo').textContent = '';
  if (!r) { $('rangoTxt').textContent = cancion ? 'Reconociendo el tono…' : ''; return; }
  const clave = r.tonalidad === null ? '' : `Tonalidad aproximada: ${NOTAS[(r.tonalidad + tono + 12) % 12]} ${r.menor ? 'menor' : 'mayor'}. `;
  $('rangoTxt').textContent = clave + (r.lo === null ? 'No pude reconocer la melodía.' : `Va de ${nota(r.lo + tono)} a ${nota(r.hi + tono)}.`);
  const p = perfiles.find(x => x.nombre === $('quien').value);
  if (!p) { $('consejo').textContent = perfiles.length ? 'Elige quién canta.' : 'Guarda tu voz en «Mi voz» para sugerirte el tono.'; return; }
  if (r.lo === null) return;
  const s = sugerir(r, p), oct = s.oct ? `, cantando una octava ${s.oct < 0 ? 'abajo' : 'arriba'}` : '';
  const sobra = [s.arriba && `${semis(s.arriba)} muy aguda`, s.abajo && `${semis(s.abajo)} muy grave`].filter(Boolean).join(' y ');
  $('consejo').textContent = (s.n === tono ? `Este tono le queda${oct}.` : `Le conviene ${signo(s.n)}${oct}.`) + (sobra ? ` No cabe completa: queda ${sobra}.` : '');
  if (s.n !== tono) { $('usarTono').hidden = false; $('usarTono').textContent = `Usar ${signo(s.n)}`; $('usarTono').onclick = aqui(() => ponerTono(s.n)); }
}
function ponerPerfiles(ps) {
  perfiles = ps;
  const q = localStorage.quien;
  $('quien').replaceChildren(el('option', { value: '', textContent: 'Elegir' }), ...ps.map(p => el('option', { value: p.nombre, textContent: p.nombre })));
  $('quien').value = ps.some(p => p.nombre === q) ? q : '';
  $('vocesLista').replaceChildren(...ps.map(p => el('li', {}, el('span', { textContent: `${p.nombre}: ${nota(p.lo)} a ${nota(p.hi)}` }),
    botonBorrar(async () => ponerPerfiles(await apij('/perfiles', { method: 'PUT', json: perfiles.filter(x => x.nombre !== p.nombre) }))))));
}
$('quien').onchange = () => { localStorage.quien = $('quien').value; pintarConsejo(); };
const fv = $('dVoces').querySelector('form');
for (const s of [fv.lo, fv.hi]) for (let m = 28; m <= 88; m++) s.append(el('option', { value: m, textContent: nota(m) }));
function limpiarVoz() { fv.reset(); fv.lo.value = 45; fv.hi.value = 64; }
limpiarVoz();
fv.onsubmit = async e => {
  e.preventDefault(); pararMedir();
  const er = fv.querySelector('.error'); er.textContent = '';
  const n = fv.nombre.value.trim();
  try {
    const ps = await apij('/perfiles', { method: 'PUT', json: [...perfiles.filter(p => p.nombre !== n), { nombre: n, lo: +fv.lo.value, hi: +fv.hi.value }] });
    localStorage.quien = n; ponerPerfiles(ps); limpiarVoz(); $('notaViva').textContent = 'Guardada';
  } catch (x) { er.textContent = x.message; }
};
// YIN: devuelve la nota MIDI (con decimales) o null si no hay una nota clara.
function detectar(x, sr) {
  const W = x.length >> 1, max = Math.min(W - 1, Math.floor(sr / 60)), min = Math.floor(sr / 1100);
  let e = 0; for (let i = 0; i < x.length; i++) e += x[i] * x[i];
  if (Math.sqrt(e / x.length) < 0.008) return null;
  const d = new Float32Array(max + 1); let suma = 0; d[0] = 1;
  for (let t = 1; t <= max; t++) {
    let s = 0; for (let i = 0; i < W; i++) { const q = x[i] - x[i + t]; s += q * q; }
    suma += s; d[t] = suma ? s * t / suma : 1;
  }
  for (let t = min; t < max; t++) if (d[t] < 0.12) {
    while (t + 1 < max && d[t + 1] < d[t]) t++;
    const a = d[t - 1], b = d[t], c = d[t + 1], k = a + c - 2 * b;
    return 69 + 12 * Math.log2(sr / (t + (k ? (a - c) / (2 * k) : 0)) / 440);
  }
  return null;
}
let med = null;
function pararMedir() { if (!med) return; clearInterval(med.reloj); med.flujo.getTracks().forEach(t => t.stop()); med.ent.disconnect(); med = null; $('medir').textContent = 'Medir'; }
$('medir').onclick = async () => {
  const er = fv.querySelector('.error'); er.textContent = '';
  if (med) return pararMedir();
  $('medir').disabled = true;
  try {
    const c = contexto(); await c.resume();
    const flujo = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 1 } });
    if (!$('dVoces').open) { flujo.getTracks().forEach(t => t.stop()); return; }
    const ent = c.createMediaStreamSource(flujo), an = c.createAnalyser(); an.fftSize = 2048; ent.connect(an);
    const x = new Float32Array(2048); let racha = [], lo = null, hi = null;
    $('medir').textContent = 'Terminar'; $('notaViva').textContent = '–';
    med = { flujo, ent, reloj: setInterval(() => {
      an.getFloatTimeDomainData(x);
      const m = detectar(x, c.sampleRate);
      $('notaViva').textContent = m === null ? '–' : nota(Math.round(m));
      if (m === null || (racha.length && Math.abs(m - racha[0]) > .7)) racha = [];
      if (m !== null) racha.push(m);
      if (racha.length < 10) return; // medio segundo sostenida
      const n = Math.round([...racha].sort((a, b) => a - b)[racha.length >> 1]); racha = [];
      lo = lo === null ? n : Math.min(lo, n); hi = hi === null ? n : Math.max(hi, n);
      fv.lo.value = Math.max(28, lo); fv.hi.value = Math.min(88, hi);
    }, 50) };
  } catch { er.textContent = 'No pude usar el micrófono. Dale permiso, o elige tus notas a mano.'; } finally { $('medir').disabled = false; }
};
$('dVoces').onclose = pararMedir;

/* ---------- carpeta ---------- */
const fc = $('dCarpeta').querySelector('form');
async function leerConfig() { const c = await apij('/config'); ponerPerfiles(c.perfiles); fc.carpeta.value = c.carpeta; fc.mover.checked = c.existe; }
const abreCarpeta = $('abrirCarpeta').onclick;
$('abrirCarpeta').onclick = aqui(async () => { await leerConfig(); abreCarpeta(); });
const enCarpeta = fn => async e => { const b = e.currentTarget, er = fc.querySelector('.error'); er.textContent = ''; b.disabled = true; try { await fn(); } catch (x) { er.textContent = x.message; } b.disabled = false; };
$('examinar').onclick = enCarpeta(async () => { const r = await apij('/elegir-carpeta', { method: 'POST' }); if (r.carpeta) fc.carpeta.value = r.carpeta; });
$('verCarpeta').onclick = enCarpeta(() => api('/abrir-carpeta', { method: 'POST' }));
fc.onsubmit = async e => {
  e.preventDefault();
  const b = fc.querySelector('.fuerte'), er = fc.querySelector('.error'); er.textContent = ''; b.disabled = true; b.textContent = 'Guardando…';
  try { await apij('/carpeta', { method: 'PUT', json: { carpeta: fc.carpeta.value, mover: fc.mover.checked } }); $('dCarpeta').close(); cargar(); } catch (x) { er.textContent = x.message; }
  b.disabled = false; b.textContent = 'Guardar carpeta';
};
aqui(leerConfig)();

/* ---------- CDG a MP4 ---------- */
let cdgPares = [];
const base = n => n.replace(/\.[^.]+$/, '').toLowerCase().trim();
function juntarCdg(archivos) {
  const grupos = new Map();
  for (const f of archivos) {
    const ext = (f.name.match(/\.([^.]+)$/) || [])[1]?.toLowerCase();
    if (ext === 'zip') { cdgPares.push({ nombre: f.name.replace(/\.zip$/i, ''), zip: f, estado: 'listo' }); continue; }
    if (!['cdg', 'mp3', 'wav', 'ogg', 'm4a'].includes(ext)) continue;
    const k = base(f.name), g = grupos.get(k) || { nombre: f.name.replace(/\.[^.]+$/, '') };
    if (ext === 'cdg') g.cdg = f; else g.audio = f;
    grupos.set(k, g);
  }
  for (const g of grupos.values()) {
    const ya = cdgPares.find(p => !p.zip && base(p.nombre) === base(g.nombre) && p.estado !== 'hecho');
    if (ya) { ya.cdg ||= g.cdg; ya.audio ||= g.audio; ya.estado = ya.cdg && ya.audio ? 'listo' : 'falta'; continue; }
    cdgPares.push({ ...g, estado: g.cdg && g.audio ? 'listo' : 'falta' });
  }
  pintarCdg();
}
function pintarCdg() {
  const txt = p => ({ listo: ['Listo para convertir', ''], falta: [p.cdg ? 'Falta la música (.mp3 con el mismo nombre)' : 'Falta la letra (.cdg con el mismo nombre)', 'mal'],
    subiendo: ['Subiendo…', ''], cola: ['En espera', ''], trabajando: ['Convirtiendo…', ''], hecho: ['Listo: ' + p.archivo, 'bien'], error: [p.error, 'mal'] })[p.estado];
  $('cdgLista').replaceChildren(...cdgPares.map(p => {
    const [t, c] = txt(p), li = el('li', {}, el('b', { textContent: p.nombre }), el('span', { className: 'det ' + c, textContent: t }));
    if (!['subiendo', 'cola', 'trabajando'].includes(p.estado)) li.append(el('button', { textContent: 'Quitar', onclick: () => { cdgPares = cdgPares.filter(x => x !== p); pintarCdg(); } }));
    return li;
  }));
  $('cdgConvertir').disabled = !cdgPares.some(p => p.estado === 'listo');
  if (cdgPares.some(p => p.estado === 'hecho') && !$('cdgLista').querySelector('.abrirExp')) $('cdgLista').append(el('li', { className: 'abrirExp' }, el('button', { textContent: 'Abrir carpeta de Exportados', onclick: aqui(() => api('/abrir-carpeta', { method: 'POST' })) })));
}
$('irCdg').onclick = () => { if (grab || ocupado || !$('editor').hidden) return; carga++; detener(false); buffer = null; if (document.fullscreenElement) document.exitFullscreen(); ver('cdg'); pintarCdg(); };
$('cdgArchivos').onchange = e => { juntarCdg([...e.target.files]); e.target.value = ''; };
$('cdgCarpeta').onclick = () => { const i = el('input', { type: 'file', multiple: true }); i.webkitdirectory = true; i.onchange = () => juntarCdg([...i.files]); i.click(); };
for (const ev of ['dragenter', 'dragover']) $('soltar').addEventListener(ev, e => { e.preventDefault(); $('soltar').classList.add('encima'); });
for (const ev of ['dragleave', 'drop']) $('soltar').addEventListener(ev, () => $('soltar').classList.remove('encima'));
$('soltar').addEventListener('drop', e => { e.preventDefault(); juntarCdg([...e.dataTransfer.files]); });
$('cdgConvertir').onclick = aqui(async () => {
  for (const p of cdgPares.filter(x => x.estado === 'listo')) {
    p.estado = 'subiendo'; pintarCdg();
    const f = new FormData(); f.append('nombre', p.nombre);
    if (p.zip) f.append('zip', p.zip); else { f.append('cdg', p.cdg); f.append('audio', p.audio); }
    try { p.id = (await apij('/cdg', { method: 'POST', body: f })).id; p.estado = 'cola'; } catch (e) { p.estado = 'error'; p.error = e.message; }
    pintarCdg();
  }
  vigilarCdg();
});
let relojCdg;
function vigilarCdg() {
  clearTimeout(relojCdg);
  if (!cdgPares.some(p => ['cola', 'trabajando'].includes(p.estado))) return;
  relojCdg = setTimeout(async () => {
    try {
      const t = await apij('/cdg');
      for (const p of cdgPares) { const x = t[p.id]; if (x && ['cola', 'trabajando'].includes(p.estado)) Object.assign(p, x); }
      pintarCdg();
    } catch { }
    vigilarCdg();
  }, 1500);
}

/* ---------- editor ---------- */
let ed = [], cual = 0, sucio = false;
$('irEditor').onclick = aqui(async () => {
  carga++; detener(); buffer = null; botones(); avisar('Preparando la voz…');
  try { buffer = await bajarBuffer(`/canciones/${cancion.id}/audio?voz=true`); } catch (e) { await ponerTono(tono); throw e; }
  punto = 0; ed = structuredClone(lineas); cual = 0; sucio = false;
  $('edRotulo').textContent = cancion.titulo; $('edTexto').value = cancion.letra || lineas.map(texto).join('\n');
  avisar(''); ver('editor'); pintarEd(); botones();
});
function repartir(l, txt, s, e) { // reparte el tiempo según el largo de cada palabra
  const p = txt.trim().split(/\s+/), tot = p.reduce((a, w) => a + w.length + 1, 0);
  let t = s;
  l.palabras = p.map(w => { const d = (e - s) * (w.length + 1) / tot, x = { t: w, s: t, e: t + d }; t += d; return x; });
}
const ini = l => l.palabras[0].s, fin = l => l.palabras.at(-1).e;
function mover(l, s) { const d = Math.max(0, s) - ini(l); for (const w of l.palabras) { w.s += d; w.e += d; } }
function pintarEd() {
  $('edLineas').replaceChildren(...ed.map((l, i) => {
    const tx = el('input', { className: 'txt', value: texto(l), ariaLabel: 'Renglón' });
    const a = el('input', { className: 'num', type: 'number', step: .1, value: ini(l).toFixed(2), ariaLabel: 'Inicio' });
    const b = el('input', { className: 'num', type: 'number', step: .1, value: fin(l).toFixed(2), ariaLabel: 'Fin' });
    tx.onchange = () => { if (tx.value.trim() && tx.value !== texto(l)) { repartir(l, tx.value, ini(l), fin(l)); sucio = true; } else tx.value = texto(l); };
    a.onchange = () => { mover(l, +a.value || 0); l.revisar = false; sucio = true; pintarEd(); };
    b.onchange = () => {
      const s = ini(l), f = fin(l), n = Math.max(s + .2, +b.value || 0);
      if (f - s < .05) repartir(l, texto(l), s, n); else for (const w of l.palabras) { w.s = s + (w.s - s) * (n - s) / (f - s); w.e = s + (w.e - s) * (n - s) / (f - s); }
      l.revisar = false; sucio = true; pintarEd();
    };
    const li = el('li', { className: (l.revisar ? 'revisar ' : '') + (i === cual ? 'activa' : '') }, tx, a, b,
      el('button', { textContent: 'Oír', onclick: async () => { await contexto().resume(); elegir(i); arrancar(Math.max(0, ini(l) - .5)); } }),
      el('button', { textContent: 'Quitar', onclick: () => { ed.splice(i, 1); cual = Math.max(0, Math.min(cual, ed.length - 1)); sucio = true; pintarEd(); } }));
    li.addEventListener('focusin', () => elegir(i));
    return li;
  }));
}
function elegir(i) { cual = i; [...$('edLineas').children].forEach((x, j) => x.classList.toggle('activa', j === i)); }
function marcar() {
  if (!ed[cual]) return;
  mover(ed[cual], ahora()); ed[cual].revisar = false; sucio = true;
  if (cual < ed.length - 1) cual++;
  pintarEd(); $('edLineas').children[cual].scrollIntoView({ block: 'center' });
}
$('edMarcar').onclick = marcar;
$('edTocar').onclick = aqui(alternar);
$('edAplicar').onclick = () => { const d = +$('edMover').value || 0; ed.forEach(l => mover(l, ini(l) + d)); $('edMover').value = 0; sucio = true; pintarEd(); };
$('edMas').onclick = () => { const l = {}, t = ahora(); repartir(l, 'Nuevo renglón', t, t + 2); ed.push(l); ed.sort((x, y) => ini(x) - ini(y)); cual = ed.indexOf(l); sucio = true; pintarEd(); };
async function regresar() { sucio = false; detener(false); await abrir(cancion.id); }
$('edGuardar').onclick = aqui(async () => { await api(`/canciones/${cancion.id}/letra`, { method: 'PUT', json: ed }); await regresar(); avisar('Letra guardada.'); });
$('edVolver').onclick = aqui(async () => {
  if (sucio && $('edVolver').textContent === 'Volver') { $('edVolver').textContent = 'Salir sin guardar'; setTimeout(() => { $('edVolver').textContent = 'Volver'; }, 4000); return; }
  $('edVolver').textContent = 'Volver'; await regresar();
});
$('edSync').onclick = aqui(async () => { await api(`/canciones/${cancion.id}/sincronizar`, { method: 'POST', json: { letra: $('edTexto').value } }); sucio = false; detener(false); buffer = null; ver('biblioteca'); cargar(); });
cargar();
