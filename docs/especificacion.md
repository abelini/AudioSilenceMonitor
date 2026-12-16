# Monitor de silencio de audio con notificación a Telegram

Especificación completa para construir el proyecto desde cero con un agente de código local (Claude Code, Cursor, Aider u otro). Léela entera antes de escribir código y sigue el plan por fases de la sección 14.

---

## 1. Objetivo

Un servicio en segundo plano para **Windows 10** que vigila de forma continua la **línea de entrada de audio** de la computadora. Si el audio permanece en silencio durante un tiempo configurable, envía una alerta por **Telegram**. Cuando el audio regresa, envía un aviso de recuperación.

Contexto de uso: vigilancia de una señal de audio de transmisión (radio). Debe ser confiable, correr 24/7 sin supervisión y no generar spam de notificaciones.

## 2. Stack y decisiones

| Aspecto | Decisión |
|---|---|
| Lenguaje | Python 3.15 |
| Captura de audio | `sounddevice` (PortAudio, usa WASAPI en Windows) con `InputStream` continuo |
| Cálculo | `numpy` |
| Notificación | Telegram Bot API vía `requests` |
| Configuración | `config.json` (parámetros) + `.env` (secretos) |
| Pruebas | `pytest` |
| Ejecución en producción | Programador de tareas de Windows |
| Empaquetado opcional | `PyInstaller` |

**Por qué no un servicio clásico de Windows:** los servicios corren en una sesión aislada y suelen no tener acceso a los dispositivos de audio. Se usa el Programador de tareas con sesión de usuario iniciada.

**Por qué `InputStream` y no `sd.rec()` en bucle:** `sd.rec()` + `sd.wait()` deja huecos entre bloques en los que se pierde audio. Un stream continuo con cola no tiene huecos.

## 3. Requisitos funcionales

1. Capturar audio mono del dispositivo configurado, en bloques de duración fija (por defecto 1 s).
2. Calcular el nivel RMS de cada bloque (y su equivalente en dBFS para logs y calibración).
3. Considerar un bloque como silencio si su RMS está por debajo de `silenceThresholdRms`.
4. Si el silencio es continuo durante `silenceDurationSeconds`, enviar **una** alerta.
5. Mientras el silencio continúe, no repetir la alerta antes de `notificationCooldownSeconds`.
6. Cuando vuelva el audio después de una alerta enviada, enviar un aviso de **recuperación** indicando cuánto duró el silencio.
7. Si el audio vuelve **antes** de alcanzar `silenceDurationSeconds`, no enviar nada (el silencio breve es normal).
8. Si el dispositivo de audio falla o desaparece, registrar el error, notificar una vez por Telegram y reintentar abrirlo cada `deviceRetrySeconds`.
9. Si falla el envío a Telegram, reintentar con espera creciente; no perder la alerta ni detener el monitoreo.
10. Modo CLI de **calibración** que imprime el nivel de audio en tiempo real sin enviar notificaciones.
11. Modo CLI para **listar dispositivos** de entrada disponibles.
12. Opcional: mensaje diario de "sigo activo" (heartbeat) a una hora configurable, para saber que el monitor mismo no está caído.

## 4. Requisitos no funcionales

- Debe poder correr semanas sin reiniciarse: sin fugas de memoria, sin crecimiento ilimitado de logs ni de colas.
- Consumo de CPU mínimo.
- Un error inesperado no debe matar el proceso: se registra, se notifica si procede y se reintenta.
- Los secretos (token del bot, chat id) nunca se escriben en el código ni se suben al repositorio.
- Cierre ordenado con `Ctrl+C`: detener el stream, volcar el log y salir con código 0.

## 5. Convenciones de código (obligatorias)

- **Paradigma orientado a objetos**, con buenas prácticas (SOLID, inyección de dependencias por constructor, sin estado global).
- **Una clase por archivo.**
- **Nombres en inglés.** Clases en `PascalCase`; métodos, funciones, propiedades, variables y constantes de instancia en `camelCase`. Los nombres de archivo y módulos en `snake_case`, que es lo que exige Python para importar.
- **Código completamente tipificado:** anotaciones en todos los parámetros, retornos y propiedades. Debe pasar `mypy --strict`.
- **Comentarios:** solo cortos y sencillos, en líneas donde la lógica no sea del todo clara. Nada de comentarios obvios.
- **Docstring en español en cada clase y en cada método**, estilo Docblock, que explique qué hace. Ejemplo:

```python
def calculateRms(self, samples: np.ndarray) -> float:
    """
    Calcula el valor RMS (nivel de energía) de un bloque de muestras.
    """
```

- Como Python recomienda `snake_case`, desactivar la regla de nombres del linter (`invalid-name` en pylint o `N802`/`N803`/`N806` en ruff) para respetar el `camelCase` acordado.
- Constantes de módulo en `UPPER_SNAKE_CASE` si fueran necesarias; preferir constantes dentro de la configuración.

## 6. Estructura del proyecto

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
├── src/
│   └── silencemonitor/
│       ├── __init__.py
│       ├── app_config.py
│       ├── config_loader.py
│       ├── silence_event.py
│       ├── audio_level_analyzer.py
│       ├── audio_input_stream.py
│       ├── silence_tracker.py
│       ├── notifier_interface.py
│       ├── telegram_notifier.py
│       ├── logger_factory.py
│       ├── device_lister.py
│       ├── calibration_runner.py
│       └── silence_monitor_service.py
└── tests/
    ├── test_audio_level_analyzer.py
    ├── test_silence_tracker.py
    ├── test_telegram_notifier.py
    └── test_config_loader.py
```

`.gitignore` debe excluir como mínimo: `.env`, `config.json`, `.venv/`, `logs/`, `__pycache__/`, `dist/`, `build/`, `*.spec`.

## 7. Especificación de clases

### 7.1 `AppConfig` (`app_config.py`)

`@dataclass(frozen=True)` con la configuración ya validada.

| Propiedad | Tipo | Descripción |
|---|---|---|
| `inputDeviceName` | `str \| None` | Nombre (o fragmento) del dispositivo. `None` = el predeterminado |
| `sampleRate` | `int` | Frecuencia de muestreo (44100 por defecto) |
| `blockDurationSeconds` | `float` | Duración de cada bloque analizado (1.0) |
| `silenceThresholdRms` | `float` | Umbral RMS bajo el cual hay silencio (0.01, a calibrar) |
| `silenceDurationSeconds` | `float` | Silencio continuo requerido para alertar (30) |
| `notificationCooldownSeconds` | `float` | Espera mínima entre alertas repetidas (300) |
| `deviceRetrySeconds` | `float` | Espera entre reintentos de abrir el dispositivo (15) |
| `telegramRetryAttempts` | `int` | Reintentos de envío por mensaje (3) |
| `heartbeatEnabled` | `bool` | Activa el mensaje diario de vida (false) |
| `heartbeatHour` | `int` | Hora local 0–23 del heartbeat (9) |
| `logDirectory` | `str` | Carpeta de logs (`logs`) |
| `logLevel` | `str` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `stationName` | `str` | Nombre que aparece en los mensajes (p. ej. "Radio UAS") |
| `telegramBotToken` | `str` | Desde `.env` |
| `telegramChatId` | `str` | Desde `.env` |

### 7.2 `ConfigLoader` (`config_loader.py`)

- `load(configPath: str, envPath: str) -> AppConfig`: lee `config.json`, carga `.env` (`python-dotenv`), combina y valida.
- Validaciones: `sampleRate > 0`, `blockDurationSeconds > 0`, umbral entre 0 y 1, `silenceDurationSeconds >= blockDurationSeconds`, token y chat id no vacíos, `heartbeatHour` entre 0 y 23.
- Ante un valor inválido o faltante, lanzar `ValueError` con un mensaje claro en español que nombre el campo.
- Agregar `python-dotenv` a `requirements.txt`.

### 7.3 `SilenceEvent` (`silence_event.py`)

`Enum` con los valores `NONE`, `SILENCE_ALERT`, `RECOVERY`.

### 7.4 `AudioLevelAnalyzer` (`audio_level_analyzer.py`)

Lógica pura, sin hardware.

- `calculateRms(samples: np.ndarray) -> float`: devuelve `0.0` si el arreglo está vacío.
- `calculateDbfs(rms: float) -> float`: `20 * log10(rms)`, con piso en `-120.0` para `rms == 0`.
- `isSilent(rms: float, thresholdRms: float) -> bool`.

### 7.5 `AudioInputStream` (`audio_input_stream.py`)

Encapsula `sounddevice.InputStream` y una `queue.Queue` acotada (`maxsize` razonable, p. ej. 30 bloques).

- `__init__(deviceName: str | None, sampleRate: int, blockDurationSeconds: float)`.
- `resolveDeviceIndex() -> int | None`: busca por nombre (comparación sin distinguir mayúsculas, coincidencia parcial) entre los dispositivos con canales de entrada; si no encuentra, lanza `RuntimeError` con la lista de dispositivos disponibles.
- `start() -> None`: abre el stream mono `float32` con `blocksize = sampleRate * blockDurationSeconds` y un callback que encola copias de cada bloque.
- `readBlock(timeoutSeconds: float) -> np.ndarray`: toma un bloque de la cola; lanza `TimeoutError` si no llega a tiempo (señal de dispositivo colgado).
- `stop() -> None`: cierra el stream de forma segura.
- El callback debe **descartar el bloque más antiguo** si la cola está llena, en lugar de bloquearse, y registrar el desbordamiento.
- Debe poder usarse como *context manager* (`__enter__` / `__exit__`).

### 7.6 `SilenceTracker` (`silence_tracker.py`)

**Máquina de estados pura, sin I/O, con reloj inyectable** para poder probarla sin esperar tiempo real.

- `__init__(silenceDurationSeconds: float, cooldownSeconds: float, clock: Callable[[], float] = time.monotonic)`.
- `update(isSilent: bool) -> SilenceEvent`: recibe el resultado de cada bloque y devuelve el evento que corresponda.
- `currentSilenceSeconds() -> float`: duración del silencio actual (0 si hay audio).
- `lastSilenceSeconds() -> float`: duración del último silencio ya terminado, para el mensaje de recuperación.

Estados y transiciones:

```
SOUND ──silencio──▶ SILENT_PENDING ──(≥ silenceDurationSeconds)──▶ ALERTED
  ▲                       │                                          │
  └──────audio────────────┘                                          │
  ▲                                                                  │
  └────────────audio (devuelve RECOVERY)─────────────────────────────┘
```

Reglas:
- `SOUND` → `SILENT_PENDING` al primer bloque silencioso; se guarda el instante de inicio.
- `SILENT_PENDING` → `SOUND` si llega audio antes del plazo: devuelve `NONE`.
- `SILENT_PENDING` → `ALERTED` al cumplirse `silenceDurationSeconds`: devuelve `SILENCE_ALERT`.
- En `ALERTED`, si el silencio continúa y pasó el `cooldownSeconds` desde la última alerta, devuelve `SILENCE_ALERT` otra vez (recordatorio); si no, `NONE`.
- `ALERTED` → `SOUND` cuando llega audio: devuelve `RECOVERY`.

### 7.7 `NotifierInterface` (`notifier_interface.py`)

Clase abstracta (`ABC`) con un único método:

- `sendMessage(message: str) -> bool`.

Permite sustituir Telegram por otro canal (WhatsApp, correo) sin tocar el servicio, y simplifica las pruebas con un doble.

### 7.8 `TelegramNotifier` (`telegram_notifier.py`)

Implementa `NotifierInterface`.

- `__init__(botToken: str, chatId: str, retryAttempts: int, logger: logging.Logger)`.
- `sendMessage(message: str) -> bool`: `POST` a `https://api.telegram.org/bot<TOKEN>/sendMessage` con `timeout=10`. Reintenta hasta `retryAttempts` veces con espera exponencial (1 s, 2 s, 4 s…). Devuelve `True` solo si Telegram responde 200 con `"ok": true`.
- **El token no debe aparecer jamás en los logs** (ni en URLs ni en excepciones): enmascararlo antes de registrar cualquier error de `requests`.
- Capturar `requests.RequestException` y no propagarla.

### 7.9 `LoggerFactory` (`logger_factory.py`)

- `create(logDirectory: str, logLevel: str) -> logging.Logger`: crea la carpeta si no existe; usa `RotatingFileHandler` (p. ej. 1 MB × 5 archivos) más salida a consola; formato con fecha, nivel y mensaje.

### 7.10 `DeviceLister` (`device_lister.py`)

- `listInputDevices() -> list[str]`: devuelve líneas con índice, nombre y número de canales de entrada, solo para dispositivos con entrada.
- `printDevices() -> None`.

### 7.11 `CalibrationRunner` (`calibration_runner.py`)

- `run(durationSeconds: float) -> None`: abre el stream y, por cada bloque, imprime una línea con el RMS, los dBFS y una barra de nivel sencilla. Al terminar muestra mínimo, máximo y promedio, y sugiere un `silenceThresholdRms` (por ejemplo, un poco por encima del máximo observado en silencio). No envía nada a Telegram.

### 7.12 `SilenceMonitorService` (`silence_monitor_service.py`)

Orquesta todo. Recibe sus dependencias por constructor: `AppConfig`, `AudioInputStream`, `AudioLevelAnalyzer`, `SilenceTracker`, `NotifierInterface`, `logging.Logger`.

- `run() -> None`: bucle principal con reconexión; captura `KeyboardInterrupt` para cerrar de forma ordenada.
- `processBlock(samples: np.ndarray) -> None`: calcula RMS, decide silencio, actualiza el tracker y despacha el evento.
- `handleEvent(event: SilenceEvent) -> None`: construye y envía el mensaje según el evento.
- `buildSilenceMessage() -> str` y `buildRecoveryMessage() -> str`.
- `handleDeviceFailure(error: Exception) -> None`: registra, notifica **una sola vez** por incidente, espera `deviceRetrySeconds` y reintenta abrir el stream.
- `sendHeartbeatIfDue() -> None` (solo si está activado).

Formato de mensajes (ejemplo):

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

### 7.13 `main.py`

Punto de entrada con `argparse`:

- Sin argumentos: carga configuración y ejecuta el servicio.
- `--list-devices`: imprime los dispositivos de entrada y sale.
- `--calibrate [segundos]`: ejecuta la calibración (60 s por defecto).
- `--config RUTA`: ruta alternativa del `config.json`.
- `--test-notification`: envía un mensaje de prueba a Telegram y sale, para validar token y chat id.

El `main.py` solo ensambla objetos (composición) y no contiene lógica de negocio.

## 8. Configuración

`config.example.json`:

```json
{
  "stationName": "Radio UAS",
  "inputDeviceName": null,
  "sampleRate": 44100,
  "blockDurationSeconds": 1.0,
  "silenceThresholdRms": 0.01,
  "silenceDurationSeconds": 30,
  "notificationCooldownSeconds": 300,
  "deviceRetrySeconds": 15,
  "telegramRetryAttempts": 3,
  "heartbeatEnabled": false,
  "heartbeatHour": 9,
  "logDirectory": "logs",
  "logLevel": "INFO"
}
```

`.env.example`:

```
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
```

## 9. Dependencias

`requirements.txt`:

```
sounddevice>=0.4.6
numpy>=1.24
requests>=2.31
python-dotenv>=1.0
```

`requirements-dev.txt`:

```
pytest>=8.0
pytest-cov>=5.0
mypy>=1.10
ruff>=0.5
types-requests
pyinstaller>=6.0
```

## 10. Manejo de errores

| Situación | Comportamiento |
|---|---|
| Dispositivo no encontrado al arrancar | Error claro con la lista de dispositivos; reintentar cada `deviceRetrySeconds` |
| Dispositivo desaparece en ejecución (`TimeoutError`, `PortAudioError`) | Notificar una vez, reintentar abrir el stream |
| Telegram sin respuesta o error HTTP | Reintentos con backoff; si agota, registrar y continuar |
| `config.json` ausente o inválido | Salir con código 1 y mensaje en español |
| Excepción no controlada en el bucle | Registrar con traza, esperar unos segundos y continuar |
| Cola de audio llena | Descartar el bloque más antiguo y registrar una advertencia |

## 11. Pruebas

Con `pytest`, sin hardware ni red:

- **`AudioLevelAnalyzer`:** silencio total da RMS 0; una onda senoidal de amplitud conocida da el RMS esperado; arreglo vacío devuelve 0.
- **`SilenceTracker`** (con reloj falso): silencio corto no alerta; silencio largo alerta una vez; no repite antes del cooldown; repite pasado el cooldown; recuperación tras alerta devuelve `RECOVERY`; recuperación sin alerta previa devuelve `NONE`.
- **`TelegramNotifier`** (con `requests` simulado): éxito devuelve `True`; reintenta ante fallo; devuelve `False` al agotar reintentos; el token no aparece en ningún mensaje de log.
- **`ConfigLoader`:** acepta configuración válida; rechaza cada campo inválido con el mensaje esperado.
- **`SilenceMonitorService`** (con dobles de stream y notificador): una secuencia de bloques produce exactamente los mensajes esperados.

Objetivo de cobertura: al menos 85 % en lógica de negocio.

## 12. Instalación y puesta en marcha en Windows 10

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy config.example.json config.json
copy .env.example .env
```

1. En Telegram, crear el bot con `@BotFather` (`/newbot`) y copiar el token en `.env`.
2. Escribir cualquier mensaje al bot y consultar `https://api.telegram.org/bot<TOKEN>/getUpdates` para obtener el `chat.id`; ponerlo en `.env`. Si se usará un grupo, agregar el bot al grupo.
3. Verificar Telegram: `python main.py --test-notification`.
4. Listar dispositivos: `python main.py --list-devices`, y poner el nombre de la línea de entrada en `inputDeviceName`.
5. En Windows, comprobar en *Panel de sonido → Grabar* que la entrada de línea está habilitada.
6. Calibrar: `python main.py --calibrate 60`, primero con audio normal y luego en silencio real; ajustar `silenceThresholdRms`.
7. Ejecutar: `python main.py`.

## 13. Despliegue 24/7 en Windows 10

**Programador de tareas** (opción recomendada):

1. *Crear tarea* (no "tarea básica").
2. *General:* "Ejecutar solo cuando el usuario haya iniciado sesión" y "Ejecutar con los privilegios más altos".
3. *Desencadenadores:* "Al iniciar sesión".
4. *Acciones:* iniciar `C:\ruta\.venv\Scripts\pythonw.exe` con argumento `main.py` y "Iniciar en" la carpeta del proyecto (`pythonw.exe` evita la ventana de consola).
5. *Configuración:* reiniciar cada 1 minuto si falla; desmarcar "Detener la tarea si se ejecuta durante más de 3 días".

Si el equipo debe arrancar solo, configurar el inicio de sesión automático de Windows para esa cuenta.

**Empaquetado opcional:**

```powershell
pyinstaller --onefile --noconsole --name silence-monitor main.py
```

Entregar el `.exe` junto con `config.json` y `.env` en la misma carpeta.

## 14. Plan de implementación por fases

Ejecutar las fases en orden y detenerse al final de cada una para validar antes de continuar.

1. **Andamiaje:** estructura de carpetas, `pyproject.toml` (ruff, mypy estricto, pytest), `.gitignore`, `requirements*.txt`, `README.md` básico.
2. **Configuración:** `AppConfig`, `ConfigLoader`, `LoggerFactory` y sus pruebas.
3. **Lógica pura:** `SilenceEvent`, `AudioLevelAnalyzer`, `SilenceTracker` y sus pruebas (esta es la parte más importante de cubrir bien).
4. **Notificación:** `NotifierInterface`, `TelegramNotifier` y sus pruebas con `requests` simulado.
5. **Audio:** `AudioInputStream`, `DeviceLister`, `CalibrationRunner`.
6. **Orquestación:** `SilenceMonitorService`, `main.py` con todos los modos CLI y pruebas del servicio con dobles.
7. **Calidad:** pasar `ruff` y `mypy --strict`, completar el `README.md`, revisar que ningún secreto quede en el repositorio.
8. **Despliegue:** guía de Programador de tareas y empaquetado con PyInstaller.

## 15. Criterios de aceptación

- [ ] `pytest` pasa completo y la cobertura de lógica de negocio es ≥ 85 %.
- [ ] `mypy --strict` y `ruff` sin errores.
- [ ] Un archivo por clase; todos los métodos con tipos y docstring en español.
- [ ] Nombres en inglés con `camelCase` (clases en `PascalCase`).
- [ ] `--list-devices`, `--calibrate` y `--test-notification` funcionan.
- [ ] Con audio presente no se envía ninguna notificación.
- [ ] Tras `silenceDurationSeconds` de silencio llega **una** alerta; no hay repetición antes del cooldown.
- [ ] Al volver el audio llega el aviso de recuperación con la duración correcta.
- [ ] Desconectar y reconectar el dispositivo de audio no mata el proceso; se notifica una vez y se recupera solo.
- [ ] Sin internet, el monitoreo continúa y las alertas se reintentan sin bloquear la captura.
- [ ] El token de Telegram no aparece en logs, código ni repositorio.
- [ ] Corre 24 horas seguidas sin crecimiento de memoria ni de logs sin control.

## 16. Prompt inicial sugerido para el agente

> Lee completo el archivo `PROYECTO_MONITOR_SILENCIO.md`. Crea el proyecto siguiendo exactamente la estructura, las convenciones de código (sección 5) y el plan por fases (sección 14). Implementa una fase a la vez; al terminar cada una, ejecuta las pruebas y espera mi confirmación antes de pasar a la siguiente. No pongas secretos en el código. Si algo de la especificación es ambiguo, pregúntame antes de decidir.
