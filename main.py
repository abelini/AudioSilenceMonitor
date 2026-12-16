"""Punto de entrada del monitor de silencio de audio.

Este módulo solo ensambla los objetos (composición) y despacha los
modos de la línea de comandos; no contiene lógica de negocio.
"""

import argparse
import sys
from pathlib import Path

_BASE_DIRECTORY = Path(__file__).resolve().parent
_SOURCE_DIRECTORY = _BASE_DIRECTORY / "src"
if _SOURCE_DIRECTORY.is_dir() and str(_SOURCE_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(_SOURCE_DIRECTORY))

from silencemonitor.app_config import AppConfig
from silencemonitor.audio_input_stream import AudioInputStream
from silencemonitor.audio_level_analyzer import AudioLevelAnalyzer
from silencemonitor.calibration_runner import CalibrationRunner
from silencemonitor.config_loader import ConfigLoader
from silencemonitor.device_lister import DeviceLister
from silencemonitor.logger_factory import LoggerFactory
from silencemonitor.notifier_interface import NotifierInterface
from silencemonitor.silence_monitor_service import SilenceMonitorService
from silencemonitor.silence_tracker import SilenceTracker
from silencemonitor.telegram_notifier import TelegramNotifier

_DEFAULT_CALIBRATION_SECONDS = 60.0


def main() -> int:
    """
    Analiza los argumentos y ejecuta el modo pedido.

    Devuelve 0 ante una ejecución correcta y 1 ante errores de
    configuración, de dispositivo o de envío de la notificación de prueba.
    """
    parser = _buildArgumentParser()
    args = parser.parse_args()

    if args.list_devices:
        return _runListDevices()

    configPath, envPath = _resolveConfigPaths(args)

    if args.calibrate is not None:
        config = _tryLoadConfig(configPath, envPath, requireTelegramSecrets=False)
        if config is None:
            return 1
        return _runCalibration(config, float(args.calibrate))

    isFrozen = bool(getattr(sys, "frozen", False))
    useGui: bool = bool(args.gui) or (
        isFrozen and not args.monitor and not args.test_notification
    )
    if useGui:
        return _runGui(configPath, envPath)

    config = _tryLoadConfig(configPath, envPath, requireTelegramSecrets=True)
    if config is None:
        return 1

    if args.test_notification:
        return _runTestNotification(config)

    return _runService(config)


def _buildArgumentParser() -> argparse.ArgumentParser:
    """
    Construye el parser de argumentos de la línea de comandos.
    """
    parser = argparse.ArgumentParser(
        description=(
            "Monitor de silencio de la línea de audio con alerta "
            "a Telegram."
        )
    )
    parser.add_argument(
        "--config",
        default=None,
        metavar="RUTA",
        help="Ruta al config.json (por defecto: config.json junto al programa).",
    )
    modesGroup = parser.add_mutually_exclusive_group()
    modesGroup.add_argument(
        "--list-devices",
        action="store_true",
        help="Lista los dispositivos de entrada de audio y sale.",
    )
    modesGroup.add_argument(
        "--calibrate",
        nargs="?",
        const=_DEFAULT_CALIBRATION_SECONDS,
        default=None,
        type=float,
        metavar="SEGUNDOS",
        help="Calibra midiendo el nivel de audio (60 s por defecto).",
    )
    modesGroup.add_argument(
        "--test-notification",
        action="store_true",
        help="Envía un mensaje de prueba a Telegram y sale.",
    )
    modesGroup.add_argument(
        "--gui",
        action="store_true",
        help="Abre la ventana para elegir la fuente de audio y configurar.",
    )
    modesGroup.add_argument(
        "--monitor",
        action="store_true",
        help="Corre el monitoreo sin ventana (modo del exe en producción).",
    )
    return parser


def _resolveConfigPaths(args: argparse.Namespace) -> tuple[str, str]:
    """
    Resuelve las rutas de `config.json` y de su `.env` hermano.

    Sin `--config` se usa el `config.json` de la carpeta del programa
    (importante cuando se ejecuta el .exe de PyInstaller desde otra
    carpeta de trabajo).
    """
    requestedConfig: str | None = args.config
    if requestedConfig is not None:
        configPath = Path(requestedConfig)
    elif getattr(sys, "frozen", False):
        configPath = Path(sys.executable).resolve().parent / "config.json"
    else:
        configPath = _BASE_DIRECTORY / "config.json"
    envPath = configPath.parent / ".env"
    return str(configPath), str(envPath)


def _tryLoadConfig(
    configPath: str,
    envPath: str,
    requireTelegramSecrets: bool,
) -> AppConfig | None:
    """
    Carga la configuración o imprime el error y devuelve None.
    """
    try:
        return ConfigLoader().load(
            configPath,
            envPath,
            requireTelegramSecrets=requireTelegramSecrets,
        )
    except ValueError as error:
        print(f"Error de configuración: {error}", file=sys.stderr)
        return None


def _runListDevices() -> int:
    """
    Modo `--list-devices`: imprime los dispositivos y sale.

    No necesita configuración ni secretos, por lo que funciona antes de
    completar el `.env`.
    """
    try:
        DeviceLister().printDevices()
    except Exception as error:
        print(f"Error al listar los dispositivos de audio: {error}", file=sys.stderr)
        return 1
    return 0


def _runCalibration(config: AppConfig, durationSeconds: float) -> int:
    """
    Modo `--calibrate`: mide el nivel de audio sin notificar nada.
    """
    audioInputStream = AudioInputStream(
        config.inputDeviceName,
        config.sampleRate,
        config.blockDurationSeconds,
    )
    runner = CalibrationRunner(audioInputStream, AudioLevelAnalyzer())
    try:
        runner.run(durationSeconds)
    except Exception as error:
        print(f"Error durante la calibración: {error}", file=sys.stderr)
        return 1
    return 0


def _runGui(configPath: str, envPath: str) -> int:
    """
    Modo `--gui`: abre la ventana de selección de fuente de audio.

    La ventana se importa recién en este modo para que el monitoreo
    nunca dependa de Tk. Devuelve 1 si no se puede abrir la interfaz.
    """
    from silencemonitor.gui.monitor_gui_app import MonitorGuiApp

    try:
        app = MonitorGuiApp(
            configPath, envPath, _BASE_DIRECTORY / "main.py"
        )
        app.run()
    except Exception as error:
        print(f"Error al abrir la interfaz gráfica: {error}", file=sys.stderr)
        return 1
    return 0


def _createTelegramNotifier(config: AppConfig) -> TelegramNotifier:
    """
    Crea el notificador de Telegram con el logger de la aplicación.
    """
    logger = LoggerFactory().create(config.logDirectory, config.logLevel)
    return TelegramNotifier(
        config.telegramBotToken,
        config.telegramChatId,
        config.telegramRetryAttempts,
        logger,
    )


def _runTestNotification(config: AppConfig) -> int:
    """
    Modo `--test-notification`: valida token y chat id enviando un aviso.
    """
    notifier: NotifierInterface = _createTelegramNotifier(config)
    message = (
        f"🔔 [{config.stationName}] Notificación de prueba del monitor "
        "de silencio de audio."
    )
    if notifier.sendMessage(message):
        print("Notificación de prueba enviada correctamente a Telegram.")
        return 0
    print(
        "No se pudo enviar la notificación de prueba. Revisa el token, "
        "el chat id y la conexión a internet; detalle en el log.",
        file=sys.stderr,
    )
    return 1


def _runService(config: AppConfig) -> int:
    """
    Modo principal: ensambla todas las dependencias y corre el servicio.
    """
    logger = LoggerFactory().create(config.logDirectory, config.logLevel)
    audioInputStream = AudioInputStream(
        config.inputDeviceName,
        config.sampleRate,
        config.blockDurationSeconds,
        logger,
    )
    notifier: NotifierInterface = TelegramNotifier(
        config.telegramBotToken,
        config.telegramChatId,
        config.telegramRetryAttempts,
        logger,
    )
    service = SilenceMonitorService(
        config,
        audioInputStream,
        AudioLevelAnalyzer(),
        SilenceTracker(
            config.silenceDurationSeconds,
            config.notificationCooldownSeconds,
        ),
        notifier,
        logger,
    )
    service.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
