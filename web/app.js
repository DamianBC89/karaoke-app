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
let canciones = [], firma = '';
async function cargar() {
  try { canciones = await apij('/canciones'); } catch (e) { alerta(e.message); return; }
  const f = JSON.stringify(canciones);
  if (f !== firma) { firma = f; pintarLista(); }
}
function pintarLista() {
  const sin = s => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
  const q = sin($('buscar').value);
  const v = canciones.filter(c => sin(c.titulo + ' ' + (c.artista || '')).includes(q));
  $('lista').replaceChildren(...v.map(c => {
    const detalle = c.estado === 'procesando' ? c.paso + '…' : c.estado === 'error' ? c.error
      : [c.artista, c.tipo === 'youtube' ? 'YouTube' : c.duracion && mmss(c.duracion)].filter(Boolean).join(', ');
    const li = el('li', {}, el('button', { className: 'abrir', disabled: c.estado !== 'lista', onclick: aqui(() => abrir(c.id)) },
      el('b', { textContent: c.titulo }), el('span', { textContent: detalle, className: c.estado === 'error' ? 'mal' : '' })));
    if (c.estado === 'error') li.append(el('button', { textContent: 'Reintentar', onclick: aqui(async () => { await api(`/canciones/${c.id}/sincronizar`, { method: 'POST', json: {} }); cargar(); }) }));
    if (c.estado !== 'procesando') li.append(botonBorrar(() => api(`/canciones/${c.id}`, { method: 'DELETE' }).then(cargar)));
    return li;
  }));
  if (!v.length) $('lista').append(el('li', { className: 'vacio', textContent: canciones.length ? 'Ninguna canción coincide con tu búsqueda.' : 'Todavía no hay canciones. Agrega un archivo de tu computadora y la app le quita la voz y sincroniza la letra.' }));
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
$('buscar').oninput = pintarLista;
setInterval(() => { if (!$('biblioteca').hidden) cargar(); }, 2500);
for (const [bt, dl] of [['abrirArchivo', 'dArchivo'], ['abrirYt', 'dYt']]) {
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
enviar('dYt', f => api('/youtube', { method: 'POST', json: { url: f.url.value } }));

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
  const g = !!grab, yt = cancion?.tipo === 'youtube';
  $('tocar').textContent = sonando ? 'Pausar' : 'Tocar';
  $('edTocar').textContent = sonando ? 'Pausar' : 'Tocar con voz';
  for (const i of ['tocar', 'pos', 'menos', 'mas']) $(i).disabled = g || !buffer;
  for (const i of ['volver', 'irEditor', 'bajarVideo']) $(i).disabled = g;
  $('grabar').disabled = (!buffer && !yt) || ocupado;
  $('grabar').textContent = g ? 'Terminar grabación' : 'Grabarme';
  $('grabar').classList.toggle('activo', g);
}

/* ---------- escenario ---------- */
let cancion, tono = 0, lineas = [], actual = -2, grab = null, ocupado = false;
function ver(q) { for (const s of ['biblioteca', 'escenario', 'editor']) $(s).hidden = s !== q; scrollTo(0, 0); }
async function abrir(id) {
  detener(false);
  cancion = await apij('/canciones/' + id);
  lineas = cancion.lineas; tono = 0; punto = 0; actual = -2; buffer = null;
  const yt = cancion.tipo === 'youtube';
  $('rotulo').textContent = cancion.titulo + (cancion.artista ? ', ' + cancion.artista : '');
  for (const i of ['letra', 'tiempoFila', 'soloArchivo', 'tonoFila', 'tocar']) $(i).hidden = yt;
  $('yt').hidden = !yt; $('yt').replaceChildren(); $('tono').textContent = '0';
  ver('escenario'); pintarTomas(); avisar('');
  if (!yt) return ponerTono(0);
  $('yt').append(el('iframe', { referrerPolicy: 'strict-origin-when-cross-origin', allow: 'autoplay; encrypted-media; fullscreen', title: cancion.titulo, src: `https://www.youtube-nocookie.com/embed/${cancion.video}?rel=0` }));
  const liga = el('a', { href: `https://www.youtube.com/watch?v=${cancion.video}`, target: '_blank', rel: 'noreferrer', textContent: 'ábrelo en YouTube' });
  liga.style.color = 'inherit';
  $('aviso').replaceChildren('Si el video no se deja reproducir aquí, ', liga, '.');
  botones();
}
async function ponerTono(n) {
  const turno = ++carga;
  avisar('Preparando la pista…');
  for (const i of ['menos', 'mas', 'grabar', 'tocar']) $(i).disabled = true;
  try {
    const b = await bajarBuffer(`/canciones/${cancion.id}/audio?tono=${n}`);
    if (turno !== carga) return;
    const seguia = sonando, t = crudo();
    buffer = b; tono = n;
    $('tono').textContent = n > 0 ? '+' + n : n;
    $('pos').max = b.duration; $('t1').textContent = mmss(b.duration); avisar('');
    if (seguia) arrancar(Math.max(0, t));
  } finally { if (turno === carga) botones(); }
}
$('menos').onclick = aqui(() => tono > -7 && ponerTono(tono - 1));
$('mas').onclick = aqui(() => tono < 7 && ponerTono(tono + 1));
$('tocar').onclick = aqui(alternar);
$('pos').oninput = e => saltar(+e.target.value);
$('volver').onclick = () => { carga++; detener(false); buffer = null; $('yt').replaceChildren(); $('tomas').replaceChildren(); if (document.fullscreenElement) document.exitFullscreen(); ver('biblioteca'); cargar(); };
$('pantalla').onclick = () => document.fullscreenElement ? document.exitFullscreen() : $('escenario').requestFullscreen();
$('bajarVideo').onclick = aqui(async () => {
  $('bajarVideo').disabled = true; avisar('Armando el video…');
  try {
    const r = await api(`/canciones/${cancion.id}/video?tono=${tono}`);
    bajar(await r.blob(), `${cancion.titulo} - karaoke.mp4`); avisar('Video exportado a tu carpeta de descargas.');
  } finally { botones(); }
});
function bajar(blob, n) { const u = URL.createObjectURL(blob); el('a', { href: u, download: n }).click(); setTimeout(() => URL.revokeObjectURL(u), 60000); }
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
  $('tomas').replaceChildren(...cancion.tomas.map(t => {
    const voz = el('input', { type: 'range', min: 0, max: 3, step: .1, value: 1 }), pista = el('input', { type: 'range', min: 0, max: 1.5, step: .1, value: .8 });
    const ret = el('input', { type: 'number', step: 10, min: -2000, max: 2000, value: t.retraso }), eco = el('input', { type: 'checkbox' }), au = el('audio', { controls: true, hidden: true });
    const url = () => `/canciones/${cancion.id}/tomas/${t.id}/mezcla?retraso=${Math.round(+ret.value)}&voz=${voz.value}&pista=${pista.value}&eco=${eco.checked}`;
    const oir = el('button', { textContent: 'Escuchar mezcla' });
    oir.onclick = aqui(async () => {
      oir.disabled = true;
      try { detener(); const b = await (await api(url())).blob(); URL.revokeObjectURL(au.src); au.src = URL.createObjectURL(b); au.hidden = false; await au.play(); } finally { oir.disabled = false; }
    });
    const nombre = `${new Date(t.creada * 1000).toLocaleString('es-MX', { dateStyle: 'medium', timeStyle: 'short' })}, ${mmss(t.duracion)}${t.tono ? `, tono ${t.tono > 0 ? '+' : ''}${t.tono}` : ''}`;
    const fila = el('div', { className: 'toma' }, el('span', { textContent: nombre }), el('label', {}, 'Voz', voz));
    if (cancion.tipo === 'archivo') fila.append(el('label', {}, 'Pista', pista), el('label', {}, 'Adelantar mi voz (ms)', ret));
    fila.append(el('label', {}, eco, 'Eco'), oir,
      el('button', { textContent: 'Bajar MP3', onclick: aqui(async () => bajar(await (await api(url())).blob(), `${cancion.titulo} - mi voz.mp3`)) }),
      botonBorrar(async () => { await api(`/canciones/${cancion.id}/tomas/${t.id}`, { method: 'DELETE' }); cancion.tomas = cancion.tomas.filter(x => x !== t); pintarTomas(); }), au);
    return fila;
  }));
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
