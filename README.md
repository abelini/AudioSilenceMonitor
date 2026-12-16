# Monitor de silencio de audio con notificación a Telegram

Servicio en segundo plano para **Windows 10** que vigila de forma continua la
**línea de entrada de audio** de la computadora. Si el audio permanece en
silencio durante un tiempo configurable, envía **una** alerta por Telegram;
cuando el audio regresa, envía el aviso de recuperación con la duración del
silencio. Está pensado para correr 24/7 sin supervisión y sin generar spam:
los silencios breves no notifican y, mientras dura un silencio, la alerta se
repite recién pasado el `notificationCooldownSeconds`.

Funciones:

- Captura continua mono con `sounddevice` (PortAudio/WASAPI) en bloques de
  duración fija, sin huecos entre bloques.
- Cálculo de nivel RMS y dBFS por bloque, con umbral de silencio configurable.
- Alertas de silencio y recuperación por la Bot API de Telegram, con
  reintentos y espera exponencial; un fallo de red nunca detiene el monitoreo.
- Reconexión automática si el dispositivo de audio falla o desaparece
  (aviso único por incidente).
- Modos de línea de comandos para listar dispositivos, calibrar el umbral y
  probar la notificación.
- Mensaje diario opcional de «sigo activo» (heartbeat).
- Logs rotativos acotados (1 MB × 5 archivos) y cierre ordenado con `Ctrl+C`
  (código de salida 0).

El producto principal es el proyecto Python ejecutado con el Programador de
tareas (Opción A). Al final se puede generar además un ejecutable único con
PyInstaller (Opción B) para equipos sin Python. La especificación completa
está en [`docs/especificacion.md`](docs/especificacion.md).

## Requisitos

- Windows 10 con una entrada de línea de audio habilitada.
- Python 3.12 a 3.15 (rango `>=3.12,<3.16` de `pyproject.toml`); para
  compilar el exe usa exactamente Python 3.15.3 (ver «Versión de Python
  para compilar el exe»), con el lanzador `py` disponible — o la ruta a
  `python.exe` si no está en el `PATH`.
- Una cuenta de Telegram para crear el bot y recibir las alertas.

## Instalación (Opción A: proyecto Python)

En PowerShell, dentro de la carpeta del proyecto:

```powershell
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install -e .
copy config.example.json config.json
copy .env.example .env
```

`pip install -e .` registra el paquete `silencemonitor` (ubicado en `src/`)
para que `python main.py` funcione; gracias a la configuración de
`pyproject.toml`, también hace falta si se quiere recompilar el exe.

### Configurar Telegram

1. En Telegram, habla con **@BotFather**, ejecuta `/newbot`, elige un nombre
   y un usuario para el bot, y copia el token que devuelve en `.env`
   (`TELEGRAM_BOT_TOKEN=`). El token es un secreto: nunca lo subas a un
   repositorio ni lo pegues en capturas; el programa además lo enmascara
   en todos los mensajes de log.
2. Escribe cualquier mensaje a tu bot y abre en el navegador
   `https://api.telegram.org/bot<TOKEN>/getUpdates`. En el JSON busca el
   `chat.id` y ponlo en `.env` (`TELEGRAM_CHAT_ID=`). Si los avisos van a un
   grupo, agrega primero el bot al grupo y usa el id de ese chat. Para avisar
   a **varios chats**, separa sus ids por comas en la misma variable
   (`TELEGRAM_CHAT_ID=111,-222,333`): cada persona/grupo debe haber iniciado
   conversación con el bot (o tenerlo de miembro), y el envío se considera
   correcto solo si reciben **todos**.
3. Comprueba el envío:

```powershell
python main.py --test-notification
```

Si el mensaje llega y el comando termina con código 0, token y chat son
correctos.

### Configurar el dispositivo de entrada

```powershell
python main.py --list-devices
```

Este modo no necesita `config.json` ni secretos. Elige la línea de entrada y
pon un fragmento de su nombre en `inputDeviceName` (por ejemplo
`"Line In USB"`). La comparación no distingue mayúsculas. Si dejas
`inputDeviceName` en `null` se usa el dispositivo de entrada predeterminado
de Windows; si la máquina no tiene uno válido, la captura falla con un error
claro y conviene fijar el nombre explícito.

En Windows, verifica en *Panel de sonido → Grabar* que la entrada de línea
está habilitada y no silenciada.

### Calibrar el umbral de silencio

```powershell
python main.py --calibrate 60
```

Esto imprime por bloque el RMS, los dBFS y una barra de nivel, y al terminar
muestra mínimo, máximo y promedio, más una sugerencia de
`silenceThresholdRms` calculada desde los niveles más bajos observados
(percentil 10). No envía nada a Telegram y no exige los secretos.

Procedimiento recomendado:

1. Corre la calibración con el audio normal de la radio y anota el RMS
   habitual (y el más bajo durante pasajes tranquilos).
2. Córrela de nuevo en silencio real (sin señal en la línea) y anota el RMS
   máximo de ese piso de ruido.
3. Ajusta `silenceThresholdRms` en `config.json` con un valor entre ambos:
   por encima del máximo silencio y por debajo del audio más bajo que quieras
   considerar «hay señal». El valor de ejemplo es `0.01` (−40 dBFS).

### Ejecutar el monitor

```powershell
python main.py
```

Sin argumentos carga `config.json` + `.env` y entra en el bucle de monitoreo.
Para detenerlo, `Ctrl+C`: se detiene el stream, se escribe el cierre en el
log y el proceso sale con código 0.

## Configuración

Parámetros de `config.json` (si falta alguno, se usa el valor por defecto):

| Parámetro | Por defecto | Significado |
|---|---|---|
| `stationName` | `Radio UAS` | Nombre que aparece en los mensajes |
| `inputDeviceName` | `null` | Fragmento del nombre del dispositivo; `null` = predeterminado |
| `sampleRate` | `44100` | Frecuencia de muestreo |
| `blockDurationSeconds` | `1.0` | Duración de cada bloque analizado |
| `silenceThresholdRms` | `0.01` | RMS bajo el cual hay silencio (a calibrar) |
| `silenceDurationSeconds` | `30` | Silencio continuo necesario para alertar |
| `notificationCooldownSeconds` | `300` | Espera mínima entre alertas repetidas |
| `deviceRetrySeconds` | `15` | Espera entre reintentos de abrir el dispositivo |
| `telegramRetryAttempts` | `3` | Reintentos de envío por mensaje |
| `heartbeatEnabled` | `false` | Activa el mensaje diario de vida |
| `heartbeatHour` | `9` | Hora local (0–23) del heartbeat |
| `logDirectory` | `logs` | Carpeta de logs |
| `logLevel` | `INFO` | `DEBUG`, `INFO`, `WARNING` o `ERROR` |

Secretos en `.env`:

```ini
TELEGRAM_BOT_TOKEN=
# Uno o varios chat ids, separados por comas:
TELEGRAM_CHAT_ID=111,-222,333
```

Reglas de validación destacadas: el umbral debe estar entre 0 y 1,
`silenceDurationSeconds` debe ser mayor o igual que `blockDurationSeconds`,
el token y al menos un chat id no pueden estar vacíos (salvo en los modos
`--list-devices` y `--calibrate`) y cada chat id debe ser un entero
(los de grupo, negativos), y cualquier valor inválido termina el
programa con código 1 y un mensaje en español que nombra el campo.

Opciones de línea de comandos:

```powershell
python main.py                            # monitoreo continuo
python main.py --list-devices             # dispositivos de entrada
python main.py --calibrate 60             # calibrar (60 s por defecto)
python main.py --config otra-ruta.json    # usar otro config.json
python main.py --test-notification        # probar Telegram y salir
python main.py --gui                      # ventana de selección de fuente
python main.py --monitor                  # monitoreo sin ventana (exe)
```

Con el `.exe` compilado, abrirlo sin argumentos muestra la ventana de
configuración; el Programador de tareas debe lanzarlo con `--monitor`.

El `.env` buscado es el que está junto al `config.json` en uso. Cuando se
ejecuta el `.exe`, el `config.json` por defecto es el que está junto al
ejecutable.

## Mensajes de Telegram

```
⚠️ [Radio UAS] Silencio en la línea de audio
Duración: 45 s
Inicio: 2026-12-16 14:03:10
```

```
✅ [Radio UAS] Audio recuperado
Duración del silencio: 2 min 15 s
Hora: 2026-12-16 14:05:25
```

Los recordatorios durante un mismo silencio llevan su duración acumulada.

## Despliegue 24/7 con el Programador de tareas

> Las instrucciones exactas paso a paso, para dejar la tarea corriendo
> solo con el `.exe`, están en [INSTRUCCIONES.md](INSTRUCCIONES.md).

1. Abre *Programador de tareas → Crear tarea* (no «tarea básica»).
2. **General:** nombre `Monitor de silencio de audio`; marca «Ejecutar solo
   cuando el usuario haya iniciado sesión» y «Ejecutar con los privilegios
   más altos».
3. **Desencadenadores:** «Al iniciar sesión».
4. **Acción:** iniciar un programa.
   - Opción A (Python): `C:\ruta\del\proyecto\.venv\Scripts\pythonw.exe`,
     argumento `main.py`.
   - Opción B (exe): `C:\ruta\del\proyecto\silence-monitor.exe`,
     argumento `--monitor` (sin argumentos abriría la ventana de
     configuración, no el servicio).
   - En ambos casos, «Iniciar en»: la carpeta del proyecto (o la carpeta del
     exe), para que se encuentren `config.json`, `.env` y `logs\`.
5. **Configuración:** «Reiniciar cada 1 minuto si la tarea falla» y desmarca
   «Detener la tarea si se ejecuta durante más de 3 días».

Si el equipo debe arrancar solo tras un corte de luz, configura el inicio de
sesión automático de Windows para esa cuenta de usuario.

> **Aviso de seguridad:** no dejes el proyecto bajo una raíz web pública
> (por ejemplo `htdocs` de XAMPP) con Apache corriendo: el `.env` contiene
> secretos. Para producción, mueve la carpeta fuera del servidor web o
> bloquea el acceso a esos archivos en el servidor.

## Empaquetado opcional con PyInstaller (Opción B)

Cuando la Opción A esté estable en la máquina de desarrollo, genera el exe
con las dependencias de desarrollo instaladas:

### Versión de Python para compilar el exe

- **Recomendada para compilar:** Python **3.15.3** (64-bit, Windows).
  Compruébalo con `py -3.15 --version` (debe imprimir `Python 3.15.3`).
- **Usada en la última compilación (Release v0.1.0):** Python 3.15.3 con
  PyInstaller 6.22.3 y estas versiones instaladas: sounddevice 0.5.6,
  numpy 2.5.5, requests 2.34.2, python-dotenv 1.2.4 y cffi 2.1.1.
- El rango admitido por el proyecto es `>=3.12,<3.16` (`requires-python`):
  el mínimo lo impone numpy 2.5.5 y el máximo, PyInstaller 6.22.3
  (soporta 3.8–3.15; no uses 3.16 o posterior).
- Soporte oficial en 3.15: numpy, requests y PyInstaller lo declaran;
  python-dotenv lo prueba en su CI (3.15 y 3.15t, incluido Windows 3.15)
  aunque sus clasificadores de PyPI llegan a 3.14; sounddevice no declara
  3.15 ni lo prueba en su CI (llega a 3.14) y depende de que CFFI lo
  soporte (cffi 2.1.1 sí clasifica 3.15), que es el riesgo residual
  aceptado al mantener 3.15.3.
- Al cambiar de versión menor de Python o cualquier dependencia fijada:
  recrea el `.venv`, instala desde los `requirements*.txt` fijados, corre
  `pytest`, `ruff` y `mypy --strict`, recompila el exe y haz la prueba de
  humo de la ventana y de `--monitor` antes de publicar.

```powershell
pip install -r requirements-dev.txt
pyinstaller --onefile --noconsole --name silence-monitor --paths src main.py
```

Entrega en la PC destino una carpeta con:

- `silence-monitor.exe`
- `config.json` (editable sin recompilar: umbral, tiempos, dispositivo…)
- `.env` (token y chat id)

### Puesta en marcha remota solo con el exe (sin Python en esa PC)

La máquina de producción puede estar en otra ciudad y sin nadie presente:
con una sesión remota (AnyDesk/RDP) basta la carpeta de arriba.

1. Copia la carpeta con `silence-monitor.exe`, un `config.json` (desde
   `config.example.json`, con `inputDeviceName: null`) y deja que el
   programa cree `logs\`; el `.env` lo completa la ventana.
2. Abre el exe con doble clic (sin argumentos abre la **ventana de
   configuración**; no hace falta Python ni consola en esa máquina).
3. En la lista de dispositivos elige la línea de entrada: el medidor en
   vivo muestra el nivel de la fuente elegida. Con la radio al aire la
   barra se mueve («Con audio»); en un horario sin transmisión deben
   seguir llegando bloques con nivel bajo («Silencio»). Si no llegan
   bloques, esa fuente no sirve. La correcta es la que sigue el sonido
   de la radio, no la «Mezcla estéreo» (que captura lo que esa PC
   reproduce) ni el micrófono ambiente.
4. Ajusta el umbral de silencio con el medidor a la vista y pulsa
   **«Usar esta fuente»**: guarda la elección en `config.json`.
5. Completa token y chat id(s) de Telegram y guárdalos en el `.env` junto
   al exe: el token ya guardado se precarga enmascarado con asteriscos y
   el chat id se ve visible; puedes poner varios ids separados por comas
   para avisar a varias personas/grupos (el envío vale solo si reciben
   todos). Usa **«Probar Telegram»** para confirmar.
6. **«Iniciar monitoreo»** deja el servicio corriendo en segundo plano;
   puedes cerrar la ventana y la sesión remota. Para el arranque
   automático, la tarea del Programador lanza el exe con `--monitor`.

Solo hay que recompilar si cambia el **código**; los ajustes de
configuración se editan en `config.json` o desde la ventana. Detalles:

- El exe es `--noconsole`, por lo que los modos de consola
  (`--list-devices`, `--calibrate`) no se ven al lanzarlo: la selección
  de fuente y la medición se hacen con la ventana de configuración. El
  monitoreo sí funciona igual, porque escribe en el log.
- Algunos antivirus marcan los exe de PyInstaller como sospechosos. Si
  ocurre, agrega una excepción para la carpeta del monitor en el antivirus.

## Estructura del proyecto

```
audio-silence-monitor/
├── .env.example
├── .gitignore
├── README.md
├── config.example.json
├── pyproject.toml
├── requirements.txt
├── requirements-dev.txt
├── main.py
├── docs/
│   └── especificacion.md
├── src/
│   └── silencemonitor/
│       ├── __init__.py
│       ├── app_config.py
│       ├── audio_device_info.py
│       ├── config_loader.py
│       ├── config_writer.py
│       ├── silence_event.py
│       ├── audio_level_analyzer.py
│       ├── audio_input_stream.py
│       ├── silence_tracker.py
│       ├── notifier_interface.py
│       ├── telegram_chat_id_parser.py
│       ├── telegram_notifier.py
│       ├── logger_factory.py
│       ├── device_lister.py
│       ├── calibration_runner.py
│       ├── silence_monitor_service.py
│       └── gui/
│           ├── __init__.py
│           ├── device_level_summary.py
│           ├── device_level_sampler.py
│           ├── monitor_child_process.py
│           └── monitor_gui_app.py
└── tests/
    ├── test_audio_level_analyzer.py
    ├── test_silence_tracker.py
    ├── test_telegram_chat_id_parser.py
    ├── test_telegram_notifier.py
    ├── test_config_loader.py
    ├── test_config_writer.py
    ├── test_logger_factory.py
    ├── test_silence_monitor_service.py
    ├── test_audio_input_stream.py
    ├── test_device_lister.py
    ├── test_device_level_sampler.py
    ├── test_monitor_child_process.py
    ├── test_monitor_gui_app.py
    └── test_calibration_runner.py
```

## Desarrollo: pruebas y calidad

Sin hardware ni red (todo está simulado):

```powershell
python -m pytest
python -m pytest --cov=src/silencemonitor --cov-report=term-missing
ruff check src tests main.py
mypy --strict src main.py tests
```

Cobertura objetivo: ≥ 85 % en la lógica de negocio. Los módulos que hablan
con PortAudio se prueban con dobles, así que su cobertura real en una máquina
con señal depende de la calibración manual.

## Resolución de problemas

| Síntoma | Qué revisar |
|---|---|
| «No se encontró ningún dispositivo... parecido a...» | `--list-devices` y el fragmento exacto en `inputDeviceName`; que la línea esté habilitada en *Panel de sonido → Grabar*. |
| Calibración: «no llegó audio del dispositivo» | Sin dispositivo predeterminado válido (`inputDeviceName: null`) se produce el error «device -1»: fija el nombre explícito. Algunas entradas loopback (mezcla estéreo) solo entregan audio mientras haya reproducción. |
| `--test-notification` falla | Token/chats correctos en `.env`, haber escrito al bot antes desde cada chat (o tenerlo de miembro en cada grupo), y conexión a internet. Con varios ids separados por comas, la prueba solo pasa si reciben **todos**; el detalle queda en `logs\silence-monitor.log` (sin el token). |
| No llegan alertas nunca | Umbral calibrado demasiado bajo: en silencio real el RMS debe quedar **por debajo** del umbral y con audio normal, por encima. Repite la calibración en ambas condiciones. |
| Alertas por cualquier pausa | Umbral calibrado demasiado alto o `silenceDurationSeconds` demasiado corto. |
| Muchos avisos de «cola de audio llena» en el log | La PC no da abasto para procesar en tiempo real; revisa la carga del equipo. Esos bloques se descartan, el monitoreo sigue. |
| El exe no arranca en la PC destino | Debe estar junto a su `config.json` y `.env`; la tarea debe «Iniciar en» esa carpeta. Revisa la excepción del antivirus. |
| Lancé el exe con `--monitor` y no veo ninguna ventana | Es el comportamiento esperado del modo servicio: corre sin ventana y su actividad queda en `logs\silence-monitor.log`. Para configurar, ábrelo **sin argumentos**: muestra la ventana de selección de fuente. |
| La ventana dice «No llegaron bloques» | Esa fuente no entrega audio (muteada, deshabilitada o incompatible): elige otra de la lista y mira el medidor. En WASAPI los endpoints estéreo se abren con sus canales nativos y se mezclan a mono; no fuerces una entrada que no sigue el sonido de la radio. |

## Seguridad

- `.env` y `config.json` están en `.gitignore`: los secretos nunca se suben
  al repositorio ni se escriben en el código (solo hay valores de ejemplo
  falsos en las pruebas).
- El `TelegramNotifier` enmascara el token antes de registrar cualquier
  error de `requests`.
- Si un token se filtra alguna vez, revócalo con `/revoke` en @BotFather y
  genera uno nuevo.
