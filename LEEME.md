# Infraestructura térmica

Aplicación local para registrar temperaturas, consultar el inventario de racks con UiPath y preparar el expediente de una alerta. Cada instalación crea su propia base de datos y sus credenciales de lectura y escritura. El umbral es estrictamente superior a 30 °C.

Para ejecutar la recepción y el historial en Docker, abre el [manual de despliegue](README.md). Incluye los comandos del pipeline, la validación del manifiesto Compose y las evidencias de éxito y bloqueo.

## Instalación en Windows x64

1. Extrae todo el ZIP en una carpeta de tu usuario con permisos de escritura y una ruta corta, como `C:\InfraTermica`.
2. Instala Python x64 con la opción de añadirlo a PATH y Node.js 24 LTS con npm. La versión de Python probada es 3.14. Para la automatización del navegador hacen falta Chrome, UiPath Robot con licencia activa, sesión de escritorio iniciada y la extensión de UiPath habilitada en Chrome. El paquete de este proyecto usa actividades UiPath 26.10 y el destino Windows .NET 10. [Python](https://www.python.org/downloads/windows/) · [Node.js](https://nodejs.org/en/download) · [Extensión de UiPath para Chrome](https://docs.uipath.com/studio/standalone/latest/user-guide/extension-for-chrome)
3. Haz doble clic en **Preparar entorno.cmd**. Aprovecha las instalaciones que encuentra y descarga los componentes faltantes en la carpeta del proyecto. Comprueba el SHA-256 de InfluxDB 2.9.1 y Grafana OSS 13.2.3. Prepara el complemento de InfluxDB para Grafana, Node-RED 5.0.8 y las bibliotecas del asistente. Se necesita conexión para la primera instalación y para restaurar las actividades de UiPath. [Distribución oficial de Grafana](https://grafana.com/grafana/download/13.2.3?edition=oss&platform=windows)
4. Para activar el chat y el reconocimiento de voz, ejecuta **Configurar Groq.cmd**, escribe tu clave en el campo oculto de la consola y pulsa Enter. El archivo local `asistente/.env` queda fuera del ZIP. El catálogo, la base de datos y el robot funcionan independientemente de Groq.
5. Ejecuta **Iniciar laboratorio.cmd**. Cuando aparezca **Listo**, abre el catálogo o ejecuta **Abrir asistente de temperatura.cmd**. Deja abierta la consola del laboratorio durante el uso. La tecla Enter en esa consola detiene los tres servicios.

## Operación

| Servicio | Dirección local |
|---|---|
| Catálogo de activos | http://127.0.0.1:1881/catalogo |
| Consola de operaciones y conversación | http://127.0.0.1:8505 |
| Telemetría de temperatura | http://127.0.0.1:13000/d/temperatura-tic/temperatura-del-laboratorio |
| Editor y emisor de Node-RED | http://127.0.0.1:1881 |

En **Activos**, el inventario se carga desde `iot/catalogo/racks.json`. Abre un equipo para ver su ubicación y cola. Para ejecutar la consulta con el robot, abre **Ejecutar bot de racks.cmd** e introduce el identificador. El robot navega por Chrome, extrae la ficha y guarda un CSV y una bitácora en `rpa/salida/<ejecución>/`. Un identificador ausente queda en revisión. Los códigos de salida del lanzador son 0 para ficha válida, 2 para revisión y 1 para fallo técnico.

Una instalación nueva comienza con el historial vacío. Para cargar lecturas con el emisor incluido, abre el editor Node-RED, selecciona la pestaña **Laboratorio TIC** y pulsa los botones de entrada de 26,8 a 31,2 °C. También puedes conectar un sensor mediante `POST /api/lecturas` en el puerto 1881 con JSON. Ejemplo en PowerShell con hora real de emisión:

```powershell
$lectura = @{ dispositivo = "RACK-01"; temperatura = 31.2; ts_ms = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() }
Invoke-RestMethod -Uri 'http://127.0.0.1:1881/api/lecturas' -Method Post -ContentType 'application/json' -Body ($lectura | ConvertTo-Json)
```

En **Operaciones**, selecciona la alerta y pulsa **Consultar activo** si la ficha está pendiente. La consulta queda vinculada a esa lectura y a su incidente. En **Parte de voz**, graba o adjunta un audio. Tras transcribirlo, comprueba el contenido y pulsa **Vincular nota**. En **Expediente**, **Preparar borrador** ejecuta la extracción y la clasificación y guarda el resultado. **Auditoría del análisis** permite inspeccionar las dos variantes, registrar la elección y exportar el expediente. La ficha de RACK-01 corresponde a LAB-02 y a Soporte de infraestructura.

## Mesa de atención

1. En **Operaciones**, selecciona la lectura en alerta. Con la ficha consultada por UiPath y el borrador del expediente preparado, abre **Atención** y pulsa **Solicitar aprobación**. El agente de Node-RED usa Groq para invocar la herramienta `consultar_ficha`. La herramienta recupera la lectura por ID, contrasta la ficha y la versión del expediente, y verifica el audio y el JSON. La consola muestra el contenido que se somete a decisión.
2. El encargado revisa temperatura, ubicación, cola, resumen y acción propuesta. **Aprobar y registrar ticket** guarda la aprobación y habilita la herramienta `registrar_ticket`. El agente vuelve a comprobar las fuentes y genera el identificador `TK-…`. El ticket queda listo para derivar en la cola local. **Devolver expediente** requiere un motivo y conserva el borrador devuelto en el historial. Se puede presentar una versión corregida del expediente.
3. Abre **Registro de decisiones y ejecución** para ver la secuencia o descargar el comprobante JSON. **Abrir ticket** proporciona un enlace estable dentro de esa instalación. **Historial de atención** permite consultar las solicitudes y la cola de revisión. El ZIP exportado desde el expediente incorpora los registros de atención vinculados a esa versión.

Una lectura de hasta 30 °C queda en el historial. Si UiPath consulta un activo inexistente o una ficha incompleta, la consola envía el caso a revisión y conserva el motivo. Si la conexión se interrumpe después de aprobar, **Reintentar registro** recupera la misma orden. Cada lectura admite un único ticket, incluso con dos sesiones abiertas. Dos alertas sucesivas del mismo rack conservan ID de lectura, incidente y ticket distintos.

La plataforma low-code es Node-RED. En el editor, abre la pestaña **Agente de atención**. El flujo recibe el ID de una orden local, solicita al modelo una llamada tipada, comprueba la herramienta habilitada y ejecuta la consulta o el registro. El flujo trabaja con los adaptadores de la carpeta `asistente`. Las decisiones del encargado se toman en la consola. El archivo principal `iot/flujo_temperatura.json` incluye las tres pestañas. La copia independiente `iot/agente_atencion.json` del ZIP permite inspeccionar o importar el agente por separado en un editor nuevo.

La mesa guarda solicitudes, aprobaciones, excepciones, eventos y tickets en `.laboratorio/atencion.sqlite3`. La decisión web queda atribuida a la cuenta local que ejecuta la consola. La instalación está diseñada para una estación de operador Windows en loopback. El comprobante incorpora fechas UTC, ID del expediente y de la ficha, la huella del contenido aprobado y las llamadas del modelo. Las pantallas muestran la hora de Lima. Para reproducir el recorrido en otra computadora, prepara el entorno, configura su propia clave de Groq y genera una lectura y su expediente con los servicios locales.

La evidencia de la ejecución realizada está en `verificacion/atencion`. Incluye el comprobante de aprobación y registro, la excepción de RACK-99, el CSV extraído por UiPath, capturas y resultados de las comprobaciones. Son registros históricos de esa instalación. La medición formal del KPI se realiza con ejecuciones nuevas y comparables.

## Configuración y verificación

- La aplicación escucha en el equipo local. Los puertos 1881, 18086, 13000 y 8505 deben estar disponibles. El robot utiliza la misma dirección local del catálogo en cada instalación.
- Para instalaciones no estándar se admiten `TIC_INFLUXD`, `TIC_GRAFANA`, `TIC_NODE`, `TIC_NODE_RED_JS` y `TIC_UIROBOT` con la ruta completa del ejecutable o del archivo `red.js`.
- La fuente editable del robot está en `rpa/BotCatalogoRacks/project.json` y `Main.xaml`. Su paquete publicado está en `rpa/paquetes`. El flujo editable está en `iot/flujo_temperatura.json` y la provisión del tablero en `iot/grafana`.
- Desde la raíz, ejecuta `.\.venv\Scripts\python.exe -m unittest discover -s asistente -p "test_*.py" -v`. Las pruebas usan datos aislados, verifican los controles de la web, el umbral, las fuentes cruzadas, la devolución, la concurrencia y el reintento tras un fallo parcial. No consumen cuota. El audio sintético `nota_demostracion.wav` es un recurso de prueba para una lectura de 31,2 °C.
- Para verificar el proveedor real, con el laboratorio activo, una ficha de UiPath vinculada a la alerta y la clave configurada, ejecuta desde la raíz `.\.venv\Scripts\python.exe asistente\verificar_ia.py`. Envía el audio sintético a transcripción y usa la lectura, la ficha y la nota en las consultas de IA. También admite `--audio "mi-nota.wav" --lectura "ID-de-la-lectura"`. Consume cuota del proveedor y guarda el expediente, con la pregunta y la respuesta del chat, en `asistente/evidencias`. La selección de la variante corresponde al encargado.
- El análisis aplica zero-shot y few-shot sobre la misma lectura, ficha y transcripción. One-shot sería apropiado al estandarizar la redacción con un único expediente aprobado como referencia. Las versiones, entradas y respuestas originales se conservan en el expediente de cada ejecución.
- La muestra de verificación con Groq está en `verificacion/ia/Expediente-RACK-01.zip`. Incluye el audio sintético, la transcripción, las dos variantes validadas y la consulta de prueba. El archivo `verificacion/ia/consulta-web.json` conserva la respuesta obtenida al reabrir ese expediente en la consola. Para usar el servicio en otra instalación, configura una clave local con **Configurar Groq.cmd**.
- Para generar nuevamente el ZIP desde esta carpeta, ejecuta `python empaquetar.py`. Las claves, bases de datos del equipo y expedientes privados se conservan en la instalación local.
