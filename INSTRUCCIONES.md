# Instrucciones: dejar corriendo el monitor en Windows 10 (solo el `.exe`)

Esta guía es para la máquina de producción: allí solo va el ejecutable
`silence-monitor.exe`, sin Python ni consola. El monitor se lanza con el
Programador de tareas de Windows usando el argumento `--monitor`.

## 0) Carpeta de producción (exacta)

Crea `C:\SilenceMonitor\` con **solo** esto:

```text
C:\SilenceMonitor\
  silence-monitor.exe
  config.json        (copia de config.example.json, aún con inputDeviceName: null)
  .env               (opcional al principio: la ventana lo completa)
  logs\              (la crea el programa solo)
```

No hace falta Python, `main.py` ni `.venv` en esa máquina.

## 1) Configuración inicial — una sola vez, antes de crear la tarea

1. Doble clic en `C:\SilenceMonitor\silence-monitor.exe` (**sin argumentos**).
   Se abre la ventana de configuración.
2. Elige tu línea de entrada en la lista y mira el medidor en vivo: con la
   radio al aire debe marcar «Con audio»; en horario sin transmisión,
   «Silencio» con bloques llegando.
3. Ajusta el umbral si hace falta y pulsa **«Usar esta fuente»** (guarda la
   elección en `config.json`).
4. Si el `.env` ya existe, vas a ver el token enmascarado con asteriscos y
   el chat id visible; si no, complétalos (varios chats separados por comas),
   guárdalos con **«Guardar datos de Telegram»** y usa **«Probar Telegram»**.
5. **Cierra la ventana** (la X). No pulses «Iniciar monitoreo»: desde ahora
   manda la tarea.

## 2) Crear la tarea programada

1. `Win+R` → escribe `taskschd.msc` → Enter.
2. A la derecha, **«Crear tarea...»** (no «Crear tarea básica»).
3. Completa exactamente así:

| Pestaña | Campo | Valor exacto |
|---|---|---|
| General | Nombre | `Monitor de silencio de audio` |
| General | Usuario | El usuario que queda con la sesión iniciada |
| General | Opción de sesión | **«Ejecutar solo cuando el usuario haya iniciado sesión»** |
| General | Privilegios | ☑ **«Ejecutar con los privilegios más altos»** |
| General | Configurar para | `Windows 10` |
| Desencadenadores → Nuevo | Comenzar la tarea | **«Al iniciar sesión»** |
| Desencadenadores → Nuevo | Retraso de la tarea | `30 segundos` |
| Desencadenadores → Nuevo | Habilitado | ☑ marcado |
| Acciones → Nueva | Acción | **«Iniciar un programa»** |
| Acciones → Nueva | Programa o script | `C:\SilenceMonitor\silence-monitor.exe` |
| Acciones → Nueva | Agregar argumentos | `--monitor` |
| Acciones → Nueva | Iniciar en | `C:\SilenceMonitor` |
| Condiciones | Alimentación por batería | ☐ desmarcar «Iniciar solo si está conectado a CA» y «Detener si cambia a batería» |
| Condiciones | Activar el equipo | ☐ desmarcado |
| Configuración | Reinicio si falla | ☑ «Si la tarea falla, reiniciar cada» `1 minuto`, hasta `999` intentos |
| Configuración | Duración máxima | ☐ **desmarcar** «Detener la tarea si se ejecuta durante más de 3 días» |
| Configuración | Si ya se está ejecutando | **«No iniciar una nueva instancia»** |

4. Aceptar todo. La tarea queda en la lista como **Monitor de silencio de audio**.

## 3) Arrancarla y verificar

1. Selecciona la tarea → a la derecha, **«Ejecutar»**.
2. Espera 10 segundos y abre `C:\SilenceMonitor\logs\silence-monitor.log`.
   Debe terminar así:

   ```text
   Monitor de silencio iniciado para Radio UAS.
   Escuchando la línea de audio...
   ```

   Sin líneas repetidas de «Fallo del dispositivo» cada 15 s. (Al iniciar
   **no** llega mensaje a Telegram: es normal; solo avisa ante silencios,
   recuperaciones y fallos.)
3. En el Administrador de tareas vas a ver **dos** procesos
   `silence-monitor.exe`: es normal en el exe empaquetado (padre + hijo),
   no son dos monitores.
4. En la lista de tareas, «Último resultado» puede mostrar `0x41301`:
   significa «está corriendo ahora», no un error.

## Reglas para que siga corriendo 24/7

- **No cerrar sesión** en esa máquina. Bloquear la pantalla (`Win+L`) sí
  está bien.
- **Nunca suspender**: Configuración → Sistema → Energía y suspensión →
  Suspender: **Nunca** (la pantalla puede apagarse).
- Si debe recuperarse tras un corte de luz, esa cuenta necesita **inicio
  de sesión automático**; sin sesión iniciada, la tarea no corre por
  diseño (el audio solo existe en una sesión interactiva).
- Después de cambiar fuente o umbral en la GUI, la tarea sigue con la
  configuración vieja en memoria. Reiníciala: selecciona la tarea →
  **«Terminar»**, luego **«Ejecutar»**.
- No uses el botón «Iniciar monitoreo» de la GUI si la tarea ya está
  corriendo: duplicarías el servicio compitiendo por el mismo dispositivo.
- Una tarea que lance el exe **sin argumentos** abrirá la ventana de
  configuración en vez del servicio: para monitoreo automático el
  argumento debe ser `--monitor`.

## Si no arranca

- **Sin archivo de log**: faltan `config.json` o `.env` en
  `C:\SilenceMonitor\` (con la tarea no se ve el error porque no hay
  consola). Abre el exe con doble clic: la GUI muestra el problema arriba
  de la lista.
- **«Fallo del dispositivo» cada 15 s en el log**: el nombre guardado no
  existe en esa PC. Reabre la GUI, elige la línea correcta, guárdala y
  reinicia la tarea (Terminar → Ejecutar).
- **La tarea figura deshabilitada o nunca corrió**: revisa que el
  desencadenador sea «Al iniciar sesión» y que la sesión esté iniciada
  con el usuario de la tarea.
