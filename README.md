# Infraestructura térmica

Registro y atención de alertas de temperatura para racks. Node-RED recibe las mediciones por HTTP, InfluxDB conserva el historial y Grafana lo visualiza. Cuando una lectura supera **30 °C**, UiPath consulta la ficha del activo y el asistente prepara el expediente a partir de la lectura y un parte de voz. Una aprobación humana habilita el registro del ticket para la cola de soporte.

## Instalación en Windows x64

1. Clonar el repositorio o extraerlo completo en una carpeta con permisos de escritura. Instalar **Python 3.12 o superior** y **Node.js 24 LTS** con npm, ambos en PATH.
2. Instalar Chrome, habilitar la extensión de UiPath para Chrome e iniciar una sesión de escritorio con UiPath Robot licenciado. El paquete se compiló para Windows con actividades UiPath 26.10 y .NET 10.
3. Ejecutar **Preparar entorno.cmd**. El instalador prepara el entorno Python, Node-RED, InfluxDB y Grafana, y valida que el ejecutable del robot esté disponible. La instalación inicial requiere conexión.
4. Ejecutar **Configurar Groq.cmd** para habilitar transcripción, conversación y llamadas de herramientas. Cada instalación usa su propia clave y la guarda localmente según [las variables de ejemplo](asistente/.env.example).
5. Iniciar Docker con contenedores Linux y Compose y ejecutar **Iniciar laboratorio con Docker.cmd**. La [definición Compose](compose.yaml) inicia el receptor y su base en contenedores. **Iniciar laboratorio.cmd** ofrece un arranque nativo de Windows. Cada modalidad usa su propio historial y ocupa los mismos puertos del operador. Pulsar **Enter** en la ventana del laboratorio para detenerla antes de cambiar de modalidad.
6. Con el mensaje **Listo** visible, ejecutar **Abrir asistente de temperatura.cmd**.

| Superficie | Dirección local |
|---|---|
| Editor y emisor Node-RED | http://127.0.0.1:1881 |
| Catálogo de activos | http://127.0.0.1:1881/catalogo |
| Tablero Grafana | http://127.0.0.1:13000/d/temperatura-tic/temperatura-del-laboratorio |
| Consola de operaciones | http://127.0.0.1:8505 |

InfluxDB usa el puerto 18086 y el receptor contenedorizado usa 1882. Los servicios escuchan en la interfaz local. Una instalación nueva crea sus credenciales de historial y comienza con el historial vacío.

## Operación

En la pestaña **Laboratorio TIC** del editor Node-RED, los botones del simulador publican 26,8, 27,0, 29,5, 30,0 y 31,2 °C para RACK-01. El receptor responde HTTP 201 después de persistir la lectura. Hasta 30 °C inclusive, el estado es **NORMAL**. Una lectura superior queda como **ALERTA** y cada incidente conserva la referencia a una lectura concreta.

Un emisor externo puede usar `POST /api/lecturas` con temperatura en grados Celsius y marca Unix en milisegundos.

```powershell
$lectura = @{ dispositivo = "RACK-01"; temperatura = 31.2; ts_ms = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() }
Invoke-RestMethod -Uri 'http://127.0.0.1:1881/api/lecturas' -Method Post -ContentType 'application/json' -Body ($lectura | ConvertTo-Json)
```

1. En la consola de operaciones, actualizar la lista, seleccionar la alerta y pulsar **Consultar activo**. Para RACK-01, el robot devuelve **LAB-02** y **Soporte de infraestructura**. El CSV y la bitácora quedan en `rpa/salida/`. Un activo ausente o una ficha incompleta pasan a **Revisión de datos**.
2. En **Monitoreo**, grabar o adjuntar un parte de voz, pulsar **Transcribir** y después **Vincular nota**. El audio de referencia `asistente/nota_demostracion.wav` corresponde a una alerta de RACK-01 a 31,2 °C.
3. En **Expediente**, pulsar **Preparar borrador**. **Auditoría del análisis** muestra las variantes zero-shot y few-shot, junto con sus entradas y salidas verificadas. En **Conversación** se puede consultar de dónde provienen los datos del expediente.
4. En **Atención**, pulsar **Solicitar aprobación**. El agente consulta las fuentes antes de presentar el caso. **Aprobar y registrar ticket** autoriza el registro local. **Registro de decisiones y ejecución** muestra las llamadas, la decisión y el identificador del ticket. **Reintentar registro** recupera la orden guardada. La mesa registra un único ticket por lectura.

La aplicación guarda estados y decisiones en SQLite. El repositorio incluye el [proyecto editable y paquete de UiPath](rpa), el [flujo completo de Node-RED](iot/flujo_temperatura.json) y la [exportación independiente del agente](iot/agente_atencion.json). El laboratorio carga el flujo completo al arrancar.

## Pruebas y despliegue

Con Docker y Compose activos, estos comandos validan la infraestructura y ejecutan los dos escenarios en entornos temporales.

```powershell
docker compose --env-file devops/ejemplo.env config --quiet
python devops/pipeline.py --salida evidencia/exitosa.json
python devops/pipeline.py --regresion-umbral --salida evidencia/bloqueada.json
```

El pipeline construye la imagen, valida los permisos del contenedor y comprueba las respuestas HTTP y los registros de InfluxDB. La ejecución válida reemplaza el receptor y confirma que el historial se conserva. El segundo escenario introduce `>= 30` en una copia temporal. El control detecta la alerta indebida a 30 °C y omite el despliegue. Esa ejecución termina con código 1.

- [Workflow](.github/workflows/recepcion.yml) · [despliegue aprobado](https://github.com/ErickUI/ProyectoFinal/actions/runs/46357206595) · [despliegue bloqueado](https://github.com/ErickUI/ProyectoFinal/actions/runs/46324536782) · [validación y resultados](verificacion/devops/github.json)
- [Instalación comprobada desde el paquete](verificacion/devops/integracion.json)

Las pruebas de la consola y la mesa se ejecutan sin credenciales.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s asistente -p "test_*.py" -v
```

Con el laboratorio activo y un ticket local de RACK-01 a 31,2 °C, la matriz se puede reproducir pasando su identificador.

```powershell
.\.venv\Scripts\python.exe pruebas\medicion.py --ticket TK-IDENTIFICADOR
```

**Medir tiempos de atención.cmd** inicia la consola de medición en el puerto 8506. Después de seis ensayos, `pruebas/medicion.py --exportar-kpi` exporta los registros. Estas verificaciones escriben por defecto en `.laboratorio/verificacion`.

## Evidencia de operación

| Comprobación | Registros |
|---|---|
| Telemetría | [Cinco lecturas persistidas](verificacion/pruebas/matriz/telemetria.json) |
| P01 · Lectura normal | [Historial sin incidente](verificacion/pruebas/matriz/P01.json) |
| P02 · Alerta aprobada | [Expediente y ticket](verificacion/pruebas/matriz/P02.json) · [ficha UiPath](verificacion/pruebas/matriz/P02-ficha.csv) |
| P03 · Activo sin ficha | [Derivación a revisión](verificacion/pruebas/matriz/P03.json) · [consulta UiPath](verificacion/pruebas/matriz/P03-consulta.csv) |
| Audio y conversación | [Transcripción y comparación de prompts](verificacion/ia/Expediente-RACK-01.zip) · [respuesta de la consola](verificacion/ia/consulta-web.json) |
| Tiempo de atención | [Seis ensayos](verificacion/pruebas/kpi/mediciones.csv) · [cálculo](verificacion/pruebas/kpi/resultado.json) · [captura](verificacion/pruebas/kpi/resultado-consola.png) |

La [matriz de aceptación](verificacion/pruebas/matriz/resultados.csv) documenta el resultado esperado y el obtenido por caso. El indicador mide el tiempo desde la detección hasta que el ticket queda listo para derivar. En la sesión de referencia, tres ensayos manuales promediaron **157,785 s** y tres asistidos **42,378 s**. La reducción observada fue del **73,14 %**.
