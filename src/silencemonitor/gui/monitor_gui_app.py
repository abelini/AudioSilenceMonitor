"""Ventana de configuración para elegir la fuente de audio en el exe."""

import logging
import os
import queue
import threading
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any

from dotenv import load_dotenv

from silencemonitor.app_config import AppConfig
from silencemonitor.audio_device_info import AudioDeviceInfo
from silencemonitor.audio_input_stream import AudioInputStream
from silencemonitor.audio_level_analyzer import AudioLevelAnalyzer
from silencemonitor.config_loader import ConfigLoader
from silencemonitor.config_writer import ConfigWriter
from silencemonitor.device_lister import DeviceLister
from silencemonitor.gui.device_level_sampler import DeviceLevelSampler
from silencemonitor.gui.monitor_child_process import MonitorChildProcess
from silencemonitor.telegram_chat_id_parser import TelegramChatIdParser
from silencemonitor.telegram_notifier import TelegramNotifier

_SAMPLER_BLOCK_SECONDS = 0.25
_POLL_INTERVAL_MS = 100
_METER_MIN_DBFS = -60.0
_METER_MAX_DBFS = 0.0


class MonitorGuiApp:
    """
    Ventana de puesta en marcha para el exe en la máquina de producción.

    Lista los dispositivos de entrada reales de esa máquina, muestra el
    nivel en vivo de la fuente elegida y permite guardar la selección en
    `config.json`, cargar los secretos en `.env`, probar Telegram e
    iniciar/detener el monitoreo. Opera esa ventana la persona que se
    conecta por sesión remota; el monitoreo luego sigue en segundo plano.
    """

    def __init__(
        self,
        configPath: str,
        envPath: str,
        mainScriptPath: Path,
        root: tk.Tk | None = None,
    ) -> None:
        """
        Crea la ventana y carga la configuración sin exigir secretos.

        Si el `config.json` falta o es inválido, la ventana igual muestra
        los dispositivos y el error, pero deshabilita guardar/iniciar.
        """
        self._configPath = configPath
        self._envPath = envPath
        self._configLoader = ConfigLoader()
        self._configWriter = ConfigWriter()
        self._deviceLister = DeviceLister()
        self._audioLevelAnalyzer = AudioLevelAnalyzer()
        self._childProcess = MonitorChildProcess(mainScriptPath)

        self._config: AppConfig | None = None
        self._configError: str | None = None
        try:
            self._config = self._configLoader.load(
                configPath,
                envPath,
                requireTelegramSecrets=False,
            )
        except ValueError as error:
            self._configError = str(error)

        self._root = root if root is not None else tk.Tk()
        self._root.title("Monitor de silencio — fuente de audio")
        self._root.geometry("760x620")
        self._root.minsize(640, 520)

        self._devices: list[AudioDeviceInfo] = []
        self._selectedDevice: AudioDeviceInfo | None = None
        self._levelQueue: queue.Queue[tuple[int, str, float, float, str]] = (
            queue.Queue()
        )
        self._samplingSession = 0
        self._stopSamplingEvent = threading.Event()
        self._samplingThread: threading.Thread | None = None
        self._currentStream: AudioInputStream | None = None
        self._closing = False
        self._monitorRunningByGui = False

        initialBotToken, initialChatId = self._initialTelegramFieldValues()
        initialThreshold = (
            str(self._config.silenceThresholdRms)
            if self._config is not None
            else "0.01"
        )
        self._configInfoVar = tk.StringVar(master=self._root, value="")
        self._thresholdVar = tk.StringVar(
            master=self._root, value=initialThreshold
        )
        self._botTokenVar = tk.StringVar(
            master=self._root, value=initialBotToken
        )
        self._chatIdVar = tk.StringVar(master=self._root, value=initialChatId)
        self._meterValueVar = tk.DoubleVar(master=self._root, value=0.0)
        self._levelTextVar = tk.StringVar(
            master=self._root, value="RMS: — | dBFS: —"
        )
        self._stateTextVar = tk.StringVar(master=self._root, value="")
        self._statusVar = tk.StringVar(master=self._root, value="")

        self._buildWidgets()
        self._updateConfigInfo()
        self.refreshDevices()
        self._root.protocol("WM_DELETE_WINDOW", self._onClose)
        self._pollLevelQueue()

    def run(self) -> None:
        """
        Entra en el bucle principal de la ventana hasta cerrarla.
        """
        self._root.mainloop()

    def refreshDevices(self) -> None:
        """
        Vuelve a listar los dispositivos de entrada y los muestra.

        Si la fuente ya configurada aparece en la lista, queda
        seleccionada y su nivel comienza a medirse automáticamente.
        """
        self._requestSamplingStop()
        self._selectedDevice = None
        try:
            self._devices = self._deviceLister.listInputDeviceInfos()
        except Exception as error:
            self._devices = []
            self._statusVar.set(
                f"Error al listar dispositivos de audio: {error}"
            )
        self._deviceListbox.delete(0, tk.END)
        for device in self._devices:
            self._deviceListbox.insert(
                tk.END,
                f"{device.index}: {device.name} "
                f"(entradas: {device.inputChannels})",
            )
        if not self._devices:
            self._stateTextVar.set("No se encontraron dispositivos de entrada.")
            self._refreshControls()
            return

        preselectedPosition = self._findConfiguredDevicePosition()
        if preselectedPosition is not None:
            self._deviceListbox.selection_set(preselectedPosition)
            self._deviceListbox.see(preselectedPosition)
            self._selectedDevice = self._devices[preselectedPosition]
            self._startSampling(self._selectedDevice)
        self._refreshControls()

    def _buildWidgets(self) -> None:
        """
        Construye todos los widgets de la ventana principal.
        """
        self._root.columnconfigure(0, weight=1)
        self._root.rowconfigure(0, weight=1)
        frame = ttk.Frame(self._root, padding=12)
        frame.grid(row=0, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=1)

        titleLabel = ttk.Label(
            frame,
            text="Fuente de audio del monitor",
            font=("TkDefaultFont", 13, "bold"),
        )
        titleLabel.grid(row=0, column=0, sticky="w")
        ttk.Label(
            frame,
            textvariable=self._configInfoVar,
            wraplength=720,
            justify="left",
        ).grid(row=1, column=0, sticky="w", pady=(4, 10))

        ttk.Label(frame, text="Dispositivos de entrada:").grid(
            row=2, column=0, sticky="w"
        )
        devicesFrame = ttk.Frame(frame)
        devicesFrame.grid(row=3, column=0, sticky="ew", pady=(2, 6))
        devicesFrame.columnconfigure(0, weight=1)
        self._deviceListbox = tk.Listbox(devicesFrame, height=6)
        self._deviceListbox.grid(row=0, column=0, sticky="ew")
        self._deviceListbox.bind(
            "<<ListboxSelect>>", self._onDeviceListSelection
        )
        listScrollbar = ttk.Scrollbar(
            devicesFrame,
            orient="vertical",
            command=self._deviceListbox.yview,
        )
        listScrollbar.grid(row=0, column=1, sticky="ns")
        self._deviceListbox.configure(yscrollcommand=listScrollbar.set)

        devicesButtonsFrame = ttk.Frame(frame)
        devicesButtonsFrame.grid(row=4, column=0, sticky="w", pady=(0, 10))
        self._refreshButton = ttk.Button(
            devicesButtonsFrame,
            text="Actualizar lista",
            command=self.refreshDevices,
        )
        self._refreshButton.pack(side="left")
        self._stopMeasurementButton = ttk.Button(
            devicesButtonsFrame,
            text="Detener medición",
            command=self._stopMeasurement,
        )
        self._stopMeasurementButton.pack(side="left", padx=(8, 0))

        ttk.Label(frame, text="Nivel de la fuente elegida:").grid(
            row=5, column=0, sticky="w"
        )
        self._meterBar = ttk.Progressbar(
            frame,
            orient="horizontal",
            mode="determinate",
            variable=self._meterValueVar,
        )
        self._meterBar.grid(row=6, column=0, sticky="ew", pady=(2, 2))
        ttk.Label(frame, textvariable=self._levelTextVar).grid(
            row=7, column=0, sticky="w"
        )
        ttk.Label(frame, textvariable=self._stateTextVar).grid(
            row=8, column=0, sticky="w", pady=(0, 10))

        thresholdFrame = ttk.Frame(frame)
        thresholdFrame.grid(row=9, column=0, sticky="w", pady=(0, 10))
        ttk.Label(
            thresholdFrame, text="Umbral de silencio (RMS, 0 a 1):"
        ).pack(side="left")
        self._thresholdEntry = ttk.Entry(
            thresholdFrame, textvariable=self._thresholdVar, width=10
        )
        self._thresholdEntry.pack(side="left", padx=(8, 0))

        telegramFrame = ttk.LabelFrame(
            frame, text="Telegram (se guarda en .env, junto al exe)"
        )
        telegramFrame.grid(row=10, column=0, sticky="ew", pady=(0, 10))
        telegramFrame.columnconfigure(1, weight=1)
        ttk.Label(telegramFrame, text="Token del bot (enmascarado):").grid(
            row=0, column=0, sticky="w", padx=6, pady=3
        )
        self._botTokenEntry = ttk.Entry(
            telegramFrame, textvariable=self._botTokenVar, show="*"
        )
        self._botTokenEntry.grid(row=0, column=1, sticky="ew", padx=6, pady=3)
        ttk.Label(
            telegramFrame,
            text="Chat id (uno o varios, separados por comas):",
        ).grid(
            row=1, column=0, sticky="w", padx=6, pady=3
        )
        self._chatIdEntry = ttk.Entry(
            telegramFrame, textvariable=self._chatIdVar
        )
        self._chatIdEntry.grid(row=1, column=1, sticky="ew", padx=6, pady=3)
        self._saveTelegramButton = ttk.Button(
            telegramFrame,
            text="Guardar datos de Telegram",
            command=self._saveTelegramSecrets,
        )
        self._saveTelegramButton.grid(
            row=2, column=1, sticky="e", padx=6, pady=(2, 6)
        )

        buttonsFrame = ttk.Frame(frame)
        buttonsFrame.grid(row=11, column=0, sticky="w", pady=(0, 8))
        self._saveButton = ttk.Button(
            buttonsFrame,
            text="Usar esta fuente",
            command=self._saveSelection,
        )
        self._saveButton.pack(side="left")
        self._testTelegramButton = ttk.Button(
            buttonsFrame,
            text="Probar Telegram",
            command=self._testTelegram,
        )
        self._testTelegramButton.pack(side="left", padx=(8, 0))
        self._startButton = ttk.Button(
            buttonsFrame,
            text="Iniciar monitoreo",
            command=self._startMonitor,
        )
        self._startButton.pack(side="left", padx=(8, 0))
        self._stopButton = ttk.Button(
            buttonsFrame,
            text="Detener monitoreo",
            command=self._stopMonitor,
        )
        self._stopButton.pack(side="left", padx=(8, 0))
        self._stopButton.config(state="disabled")

        ttk.Button(
            buttonsFrame, text="Cerrar", command=self._onClose
        ).pack(side="left", padx=(8, 0))
        ttk.Label(
            frame,
            textvariable=self._statusVar,
            wraplength=720,
            justify="left",
        ).grid(row=12, column=0, sticky="w")

    def _initialTelegramFieldValues(self) -> tuple[str, str]:
        """
        Devuelve el token y el chat id ya guardados para precargar los campos.

        El token irá en un campo enmascarado con asteriscos y el chat id
        visible. Si la configuración no cargó, se leen directamente del
        `.env` con la misma precedencia que usa `ConfigLoader`.
        """
        parser = TelegramChatIdParser()
        if self._config is not None:
            try:
                chatDisplay = parser.formatForDisplay(
                    parser.parse(self._config.telegramChatId)
                )
            except ValueError:
                chatDisplay = self._config.telegramChatId
            return self._config.telegramBotToken, chatDisplay

        load_dotenv(dotenv_path=self._envPath, override=False)
        botToken = os.getenv("TELEGRAM_BOT_TOKEN", "")
        rawChatId = os.getenv("TELEGRAM_CHAT_ID", "").strip()
        try:
            chatDisplay = parser.formatForDisplay(parser.parse(rawChatId))
        except ValueError:
            chatDisplay = rawChatId
        return botToken, chatDisplay

    def _updateConfigInfo(self) -> None:
        """
        Refresca el resumen de configuración mostrado arriba de la lista.
        """
        if self._config is None:
            self._configInfoVar.set(
                f"Configuración: problema — {self._configError or ''}"
            )
            return
        secretsText = "sin configurar (completa los campos de abajo y guárdalos)"
        if self._hasTelegramSecrets() and self._config is not None:
            chatCount = len(
                TelegramChatIdParser().parse(self._config.telegramChatId)
            )
            chatSuffix = "chats" if chatCount != 1 else "chat"
            secretsText = f"configurado ({chatCount} {chatSuffix})"
        deviceText = self._config.inputDeviceName or (
            "(predeterminada de Windows)"
        )
        self._configInfoVar.set(
            f"Estación: {self._config.stationName} | "
            f"Fuente guardada: {deviceText} | Telegram: {secretsText}"
        )

    def _findConfiguredDevicePosition(self) -> int | None:
        """
        Busca en la lista la posición de la fuente ya configurada.
        """
        if self._config is None or not self._config.inputDeviceName:
            return None
        targetName = self._config.inputDeviceName.casefold()
        for position, device in enumerate(self._devices):
            deviceName = device.name.casefold()
            if deviceName == targetName or targetName in deviceName:
                return position
        return None

    def _onDeviceListSelection(self, event: tk.Event[Any]) -> None:
        """
        Comienza a medir la fuente que el usuario acaba de elegir.
        """
        activeIndex = self._deviceListbox.index(tk.ACTIVE)
        if activeIndex < 0 or activeIndex >= len(self._devices):
            return
        selectedText = self._deviceListbox.get(activeIndex)
        if not isinstance(selectedText, str):
            return
        for device in self._devices:
            if device.name in selectedText:
                self._selectedDevice = device
                self._startSampling(device)
                self._refreshControls()
                return

    def _startSampling(self, device: AudioDeviceInfo) -> None:
        """
        Lanza el hilo que mide el nivel del dispositivo elegido.
        """
        self._requestSamplingStop()
        self._samplingSession += 1
        session = self._samplingSession
        stopEvent = threading.Event()
        self._stopSamplingEvent = stopEvent
        sampleRate = (
            self._config.sampleRate if self._config is not None else 44100
        )
        stream = AudioInputStream(
            device.name, sampleRate, _SAMPLER_BLOCK_SECONDS
        )
        self._currentStream = stream
        thread = threading.Thread(
            target=self._runSamplingWorker,
            args=(session, stream, stopEvent),
            daemon=True,
            name="device-level-sampler",
        )
        self._samplingThread = thread
        thread.start()
        self._meterValueVar.set(0.0)
        self._levelTextVar.set("RMS: — | dBFS: —")
        self._stateTextVar.set(f"Midiendo: {device.name}…")

    def _runSamplingWorker(
        self,
        session: int,
        stream: AudioInputStream,
        stopEvent: threading.Event,
    ) -> None:
        """
        Muestrea en segundo plano y encola cada nivel para la ventana.

        Corre fuera del hilo de Tk; solo coloca tuplas en la cola, que la
        ventana consume periódicamente en su propio hilo.
        """
        def reportLevel(rms: float, dbfs: float) -> None:
            """Encola un nivel medido para que la ventana lo muestre."""
            self._levelQueue.put((session, "level", rms, dbfs, ""))

        try:
            sampler = DeviceLevelSampler(stream, self._audioLevelAnalyzer)
            summary = sampler.sample(
                durationSeconds=86400.0,
                shouldStop=stopEvent.is_set,
                onLevel=reportLevel,
            )
        except Exception as error:
            self._levelQueue.put((session, "error", 0.0, 0.0, str(error)))
            return
        kind = "done-timeout" if summary.timedOut else "done"
        self._levelQueue.put(
            (session, kind, summary.lastRms, summary.lastDbfs, "")
        )

    def _requestSamplingStop(self) -> None:
        """
        Pide detener la medición actual sin esperar a que termine.
        """
        self._stopSamplingEvent.set()
        if self._currentStream is not None:
            self._currentStream.stop()

    def _stopCurrentSampling(self) -> None:
        """
        Detiene la medición actual y espera brevemente a que salga.
        """
        self._requestSamplingStop()
        thread = self._samplingThread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        self._samplingThread = None
        self._currentStream = None

    def _stopMeasurement(self) -> None:
        """
        Detiene el medidor en vivo desde el botón correspondiente.
        """
        self._stopCurrentSampling()
        self._meterValueVar.set(0.0)
        self._levelTextVar.set("RMS: — | dBFS: —")
        self._stateTextVar.set("Medición detenida. Elige una fuente para medir.")

    def _pollLevelQueue(self) -> None:
        """
        Consume los niveles del hilo de muestreo y refresca la pantalla.

        Se reprograma a sí mismo cada 100 ms mientras la ventana exista.
        """
        try:
            while True:
                session, kind, rms, dbfs, message = (
                    self._levelQueue.get_nowait()
                )
                if kind == "telegram":
                    self._statusVar.set(message)
                    continue
                if session != self._samplingSession:
                    continue
                if kind == "level":
                    self._showLevel(rms, dbfs)
                elif kind == "error":
                    self._showSamplingError(message)
                elif kind == "done-timeout":
                    self._stateTextVar.set(
                        "No llegaron bloques de este dispositivo: puede "
                        "estar mudo, deshabilitado o sin señal compatible."
                    )
                elif kind == "done":
                    self._stateTextVar.set("Medición detenida.")
        except queue.Empty:
            pass
        self._syncMonitorButtons()
        if not self._closing:
            self._root.after(_POLL_INTERVAL_MS, self._pollLevelQueue)

    def _showLevel(self, rms: float, dbfs: float) -> None:
        """
        Muestra un nivel medido en la barra, los números y el estado.
        """
        normalized = min(
            1.0,
            max(
                0.0,
                (dbfs - _METER_MIN_DBFS) / (_METER_MAX_DBFS - _METER_MIN_DBFS),
            ),
        )
        self._meterValueVar.set(normalized * 100.0)
        self._levelTextVar.set(f"RMS {rms:.4f} | {dbfs:.1f} dBFS")
        threshold = self._parseThreshold()
        if threshold is None:
            self._stateTextVar.set(
                "Umbral inválido: escribe un número entre 0 y 1."
            )
        elif rms >= threshold:
            self._stateTextVar.set("Con audio (por encima del umbral).")
        else:
            self._stateTextVar.set(
                "Silencio: llegan bloques, pero con nivel bajo."
            )

    def _showSamplingError(self, message: str) -> None:
        """
        Muestra un error de medición sin pantalla de error bloqueante.
        """
        self._meterValueVar.set(0.0)
        self._levelTextVar.set("RMS: — | dBFS: —")
        self._stateTextVar.set(f"Error al medir la fuente: {message}")

    def _parseThreshold(self) -> float | None:
        """
        Lee el umbral escrito en la ventana, o None si no es válido.
        """
        text = self._thresholdVar.get().strip().replace(",", ".")
        try:
            value = float(text)
        except ValueError:
            return None
        return value if 0.0 <= value <= 1.0 else None

    def _saveSelection(self) -> None:
        """
        Guarda la fuente elegida y el umbral en el `config.json` junto al exe.
        """
        if self._config is None:
            messagebox.showerror(
                "Configuración inválida",
                f"La ventana necesita un config.json válido:\n"
                f"{self._configError or ''}",
            )
            return
        if self._selectedDevice is None:
            messagebox.showerror(
                "Sin fuente elegida", "Elige primero un dispositivo de la lista."
            )
            return
        threshold = self._parseThreshold()
        if threshold is None:
            messagebox.showerror(
                "Umbral inválido",
                "El umbral de silencio debe ser un número entre 0 y 1.",
            )
            return

        updatedConfig = replace(
            self._config,
            inputDeviceName=self._selectedDevice.name,
            silenceThresholdRms=threshold,
        )
        try:
            self._configWriter.save(self._configPath, updatedConfig)
        except OSError as error:
            messagebox.showerror(
                "No se pudo guardar", f"No se pudo escribir la configuración: {error}"
            )
            return
        self._config = updatedConfig
        self._updateConfigInfo()
        self._statusVar.set(
            f"Fuente guardada: {self._selectedDevice.name}. "
            "El monitoreo la usará al iniciar."
        )
        self._refreshControls()

    def _saveTelegramSecrets(self) -> None:
        """
        Guarda token y chats en el `.env` junto al exe.

        Los campos quedan cargados tras guardar: el token se sigue
        viendo enmascarado y los chats visibles y normalizados.
        """
        botToken = self._botTokenVar.get().strip()
        chatIdText = self._chatIdVar.get()
        parser = TelegramChatIdParser()
        try:
            chatIds = parser.parse(chatIdText)
            if not chatIds:
                raise ValueError("Campo 'chatId': no puede estar vacío.")
            self._configWriter.saveTelegramSecrets(
                self._envPath, botToken, parser.formatForEnv(chatIds)
            )
        except (OSError, ValueError) as error:
            messagebox.showerror("Datos de Telegram inválidos", str(error))
            return
        if self._config is not None:
            self._config = replace(
                self._config,
                telegramBotToken=botToken,
                telegramChatId=parser.formatForEnv(chatIds),
            )
        self._chatIdVar.set(parser.formatForDisplay(chatIds))
        self._updateConfigInfo()
        self._statusVar.set("Datos de Telegram guardados en el .env.")
        self._refreshControls()

    def _testTelegram(self) -> None:
        """
        Prueba el envío a Telegram en un hilo para no congelar la ventana.
        """
        if self._config is None or not self._hasTelegramSecrets():
            self._statusVar.set(
                "Faltan los datos de Telegram: complétalos y guárdalos primero."
            )
            return
        self._statusVar.set("Probando Telegram…")
        configSnapshot = self._config
        thread = threading.Thread(
            target=self._runTelegramTestWorker,
            args=(configSnapshot,),
            daemon=True,
            name="telegram-test",
        )
        thread.start()

    def _runTelegramTestWorker(self, config: AppConfig) -> None:
        """
        Envía la notificación de prueba y encola el resultado para la ventana.
        """
        logger = logging.getLogger("silencemonitor.gui")
        notifier = TelegramNotifier(
            config.telegramBotToken,
            config.telegramChatId,
            config.telegramRetryAttempts,
            logger,
        )
        message = (
            f"🔔 [{config.stationName}] Notificación de prueba del monitor "
            "de silencio de audio."
        )
        if notifier.sendMessage(message):
            result = "Telegram: notificación de prueba enviada correctamente."
        else:
            result = (
                "Telegram: no se pudo enviar la prueba. Revisa el token, "
                "chat id y conexión; el detalle está en el log."
            )
        self._levelQueue.put((-1, "telegram", 0.0, 0.0, result))

    def _startMonitor(self) -> None:
        """
        Inicia el monitoreo como proceso hijo `--monitor` en segundo plano.

        Antes detiene la medición en vivo, que mantiene abierto el mismo
        dispositivo de audio que el servicio necesita abrir.
        """
        if self._config is None or not self._hasTelegramSecrets():
            self._statusVar.set(
                "Faltan los datos de Telegram: complétalos y guárdalos primero."
            )
            return
        if self._selectedDevice is not None and (
            self._config.inputDeviceName is None
            or self._selectedDevice.name.casefold()
            != self._config.inputDeviceName.casefold()
        ):
            self._statusVar.set(
                "Primero guarda la fuente elegida con «Usar esta fuente»."
            )
            return
        self._stopCurrentSampling()
        if self._childProcess.start(self._configPath):
            self._monitorRunningByGui = True
            self._statusVar.set(
                "Monitoreo iniciado en segundo plano. Puede cerrar esta "
                "ventana: el monitoreo sigue corriendo."
            )
        else:
            self._statusVar.set("El monitoreo ya estaba corriendo.")
        self._refreshControls()

    def _stopMonitor(self) -> None:
        """
        Detiene el proceso hijo de monitoreo iniciado desde la ventana.
        """
        self._childProcess.stop()
        self._monitorRunningByGui = False
        self._statusVar.set("Monitoreo detenido.")
        self._refreshControls()

    def _hasTelegramSecrets(self) -> bool:
        """
        Indica si la configuración cargada tiene token y chat utilizables.
        """
        if self._config is None or not self._config.telegramBotToken.strip():
            return False
        try:
            return len(TelegramChatIdParser().parse(self._config.telegramChatId)) > 0
        except ValueError:
            return False

    def _canStartMonitor(self) -> bool:
        """
        Indica si están dadas las condiciones mínimas para monitorear.
        """
        return (
            self._config is not None
            and self._hasTelegramSecrets()
            and bool(self._config.inputDeviceName)
        )

    def _refreshControls(self) -> None:
        """
        Habilita o deshabilita los botones según el estado actual.
        """
        self._saveButton.config(
            state=(
                "normal"
                if self._config is not None and self._selectedDevice is not None
                else "disabled"
            )
        )
        self._testTelegramButton.config(
            state="normal" if self._hasTelegramSecrets() else "disabled"
        )
        self._thresholdEntry.config(
            state="normal" if self._config is not None else "disabled"
        )
        self._syncMonitorButtons()

    def _syncMonitorButtons(self) -> None:
        """
        Alinea Iniciar/Detener con lo que el proceso hijo está haciendo.
        """
        runningNow = self._childProcess.isRunning()
        if self._monitorRunningByGui and not runningNow and not self._closing:
            self._monitorRunningByGui = False
            self._statusVar.set(
                "El monitoreo iniciado desde la ventana se detuvo; revisa el log."
            )
        self._startButton.config(
            state=(
                "disabled"
                if runningNow or not self._canStartMonitor()
                else "normal"
            )
        )
        self._stopButton.config(
            state="normal" if runningNow else "disabled"
        )

    def _onClose(self) -> None:
        """
        Detiene la medición en vivo y cierra la ventana.

        El monitoreo iniciado con «Iniciar» sigue corriendo como proceso
        separado; se detiene con su botón «Detener monitoreo».
        """
        self._closing = True
        self._stopCurrentSampling()
        self._root.destroy()
