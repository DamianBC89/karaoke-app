# Karaoke

Convierte cualquier canción en karaoke en tu propia computadora: le quita la voz, sincroniza la letra palabra por palabra y te deja cantar, grabarte y exportar el video. Todo corre en tu PC; tus canciones no se suben a ningún lado.

![La biblioteca](docs/inicio.png)

## Qué hace

- **Quita la voz** de un MP3, WAV o video con [Demucs](https://github.com/facebookresearch/demucs).
- **Sincroniza la letra** palabra por palabra con Whisper. Si pegas la letra queda mejor; si no, la saca escuchando la voz.
- **Cambia el tono** de −7 a +7 semitonos sin cambiar la velocidad.
- **Te sugiere el tono**: mide hasta dónde llega tu voz con el micrófono y te dice cuánto subirle o bajarle a cada canción.
- **Te graba cantando** y mezcla tu voz con la pista, con efectos (eco, reverberación, coro, quitar ruido y más).
- **Exporta** el karaoke como video MP4 en 1080p y tus grabaciones como MP3.
- **Baja canciones de YouTube** y las convierte en karaoke.
- **Convierte tus karaokes viejos CDG + MP3** en video MP4.
- **Corrige la letra** a mano si algo quedó desfasado.

| Cantar | Efectos de la voz |
|---|---|
| ![Cantar](docs/cantar.png) | ![Efectos](docs/efectos.png) |

| CDG a MP4 | En el celular |
|---|---|
| ![CDG a MP4](docs/cdg.png) | ![Celular](docs/celular.png) |

*Las canciones de las capturas son inventadas.*

## Qué necesitas

- **Windows 10 u 11.**
- **[Python](https://www.python.org/downloads/)** 3.10 o más nuevo. El instalador baja por su cuenta Python 3.12 para la app.
- **ffmpeg**: `winget install Gyan.FFmpeg`
- **Node.js**, solo para bajar de YouTube: `winget install OpenJS.NodeJS.LTS`
- **Una tarjeta de video NVIDIA** es lo ideal: quitar la voz de una canción tarda segundos. Sin ella funciona, pero puede tardar varios minutos por canción.
- **Unos 8 GB libres** para las librerías y los modelos.

## Instalar

1. Descarga el proyecto (botón verde **Code → Download ZIP**) y descomprímelo, o clónalo con git.
2. Doble clic en **`instalar.cmd`**. La primera vez baja unos 3 GB.
3. Doble clic en **`Karaoke.cmd`**. Se abre en tu navegador en `http://localhost:8765`. Cierra la ventana negra para apagarlo.

La primera canción tarda más porque baja los modelos de inteligencia artificial (otros 3 GB, más o menos). Después ya no.

## Cómo se usa

1. **Agregar → Desde un archivo** (o **Desde YouTube**) y, si puedes, pega la letra.
2. Espera a que termine de procesar y ábrela.
3. Toca **▶**. Ajusta el tono con **− / +**, o usa el que te sugiere en «Canta».
4. **Grabarme** para cantar encima. **Usa audífonos**; si no, la música se mete al micrófono.
5. En tus grabaciones: **Efectos**, **Escuchar mezcla** y **Exportar MP3**. Si tu voz se oye tarde, sube «Adelantar mi voz».
6. **Exportar MP4** saca el video de karaoke con el tono que tengas puesto.

Todo lo que exportas queda en la carpeta **Exportados**. En **Carpeta** puedes elegir dónde se guarda todo (por ejemplo, en otro disco).

## Sobre YouTube y los derechos

Bajar videos va contra los términos de servicio de YouTube, y las canciones tienen derechos de autor. Esta app es para uso personal; cada quien es responsable de cómo la usa. No publiques los karaokes que hagas con canciones ajenas.

## Cómo está hecho

| Archivo | Qué hace |
|---|---|
| `app.py` | Servidor local (FastAPI), la API y las colas de trabajo |
| `motor.py` | Quitar la voz, sincronizar, reconocer el tono, efectos, CDG, YouTube y video (Demucs, stable-ts + faster-whisper, torchcrepe, ffmpeg, yt-dlp) |
| `web/` | La interfaz: HTML, CSS y JavaScript sin frameworks |
| `instalar.cmd`, `Karaoke.cmd` | Instalar y abrir |

- El servidor escucha solo en `127.0.0.1` y rechaza peticiones que vengan de otras páginas.
- Cada canción vive en `biblioteca/<id>/`: el original, la pista sin voz (`pista.m4a`), la voz para sincronizar (`voz16.flac`), la letra y las grabaciones. Los demás archivos de trabajo se borran solos y se regeneran cuando hacen falta. La carpeta de datos se elige en la app y queda en `config.json`; nada de eso va a git.
- Si bajar de YouTube falla, la app actualiza yt-dlp y lo intenta una vez más.
- Los nombres de los efectos tienen que coincidir en `EFECTOS` (`motor.py`) y en `FABRICA` y `PRESETS` (`web/app.js`).
- El logo sale de `web/logo.svg`; `logo.png` y `karaoke.ico` se generan a partir de él.
- Para probar sin tocar tus canciones: `KARAOKE_DIR` (otra carpeta de datos), `KARAOKE_PUERTO` y `KARAOKE_SIN_NAVEGADOR=1`.

## Contribuir

¿Encontraste una falla o tienes una idea? Abre un **issue** y cuenta qué pasó. Si hubo un error, copia lo que salió en la ventana negra.

Si quieres mandar un cambio:

1. Haz un *fork* y una rama para tu cambio.
2. Pruébalo con una canción real, de principio a fin.
3. Abre un *pull request* explicando qué cambia y cómo lo probaste.

Ideas que caben bien: puntaje de afinación mientras cantas, una voz guía opcional, soporte para Mac y Linux, más idiomas para sincronizar y una lista de reproducción para fiestas.

## Licencia

[MIT](LICENSE). Puedes usar, copiar y modificar el código; solo conserva el aviso de la licencia.
