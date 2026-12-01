<h1 align="center">🌡️ Infraestructura Térmica</h1>

<p align="center"><strong>Monitoreo de temperatura para racks con atención asistida de alertas.</strong><br>Node-RED · InfluxDB · Grafana · UiPath · Asistente con IA</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white" alt="Python 3.12 o superior">
  <img src="https://img.shields.io/badge/Node.js-24%20LTS-339933?logo=nodedotjs&logoColor=white" alt="Node.js 24 LTS">
  <img src="https://img.shields.io/badge/Node--RED-IoT-8F0000?logo=nodered&logoColor=white" alt="Node-RED">
  <img src="https://img.shields.io/badge/InfluxDB-Historial-22ADF6?logo=influxdb&logoColor=white" alt="InfluxDB">
  <img src="https://img.shields.io/badge/Grafana-Tablero-F46800?logo=grafana&logoColor=white" alt="Grafana">
  <img src="https://img.shields.io/badge/UiPath-26.10-FA4616?logo=uipath&logoColor=white" alt="UiPath 26.10">
  <img src="https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white" alt="Docker Compose">
  <img src="https://img.shields.io/badge/Windows-x64-0078D4?logo=windows&logoColor=white" alt="Windows x64">
</p>

<p align="center">
  <a href="#descripcion">Descripción</a> · <a href="#arquitectura">Arquitectura</a> · <a href="#instalacion">Instalación</a> · <a href="#operacion">Operación</a> · <a href="#pruebas">Pruebas y CI/CD</a> · <a href="#evidencia">Evidencia</a> · <a href="#estructura">Estructura</a>
</p>

<a id="descripcion"></a>

## 📌 Descripción

Plataforma para registrar y atender alertas de temperatura en racks. Cada medición se recibe por HTTP, se guarda en un historial y se visualiza en tiempo real. Cuando una lectura **supera los 30 °C**, el sistema consulta la ficha del activo, prepara un expediente a partir de la lectura y de un parte de voz, y habilita el registro del ticket para soporte **solo tras una aprobación humana**.

| Función | Descripción |
| :--- | :--- |
| 📡 **Recepción** | API HTTP en Node-RED que confirma con `201` tras persistir cada lectura |
| 🗄️ **Historial** | InfluxDB conserva las mediciones; Grafana las visualiza |
| 🤖 **Consulta de activos** | Robot UiPath que obtiene ubicación y responsable del rack |
| 🎙️ **Parte de voz** | Transcripción del audio y vinculación a la alerta |
| 🧠 **Expediente asistido** | Borrador generado con IA, con auditoría de prompts zero-shot y few-shot |
| ✅ **Aprobación humana** | Un único ticket por lectura, con registro de decisiones y reintento |

<a id="arquitectura"></a>

## 🧩 Arquitectura

```mermaid
flowchart LR
    A["Emisor HTTP"] -->|"POST /api/lecturas"| B["Node-RED"]
    B --> C[("InfluxDB")]
    C --> D["Grafana"]
    B -->|"lectura > 30 °C"| E["UiPath: ficha del activo"]
    E --> F["Asistente IA: expediente"]
    F --> G{"Aprobación humana"}
    G -->|"Aprobado"| H["Ticket de soporte"]
```

El estado de las alertas y las decisiones se guardan en **SQLite**. El umbral es **estricto**: hasta 30 °C inclusive la lectura es **NORMAL**; por encima es **ALERTA**, y cada incidente conserva la referencia a una lectura concreta.

<a id="instalacion"></a>

## 🚀 Instalación

**Requisitos:** Windows x64 · Python 3.12+ · Node.js 24 LTS con npm (ambos en `PATH`) · Chrome con la extensión de UiPath · UiPath Robot licenciado · Docker con contenedores Linux y Compose.

1. Clonar el repositorio o extraerlo completo en una carpeta con permisos de escritura.
2. Ejecutar **`Preparar entorno.cmd`**. Prepara Python, Node-RED, InfluxDB y Grafana, y valida el robot. La primera instalación requiere conexión.
3. Ejecutar **`Configurar Groq.cmd`** para habilitar transcripción, conversación y herramientas. La clave se guarda localmente según [las variables de ejemplo](asistente/.env.example).
4. Iniciar el entorno con una de estas modalidades:
   - **`Iniciar laboratorio con Docker.cmd`**: receptor y base en contenedores, según [`compose.yaml`](compose.yaml).
   - **`Iniciar laboratorio.cmd`**: arranque nativo en Windows.
5. Con el mensaje **Listo** visible, ejecutar **`Abrir asistente de temperatura.cmd`**.

> [!NOTE]
> Cada modalidad usa su propio historial y los mismos puertos. Pulsa **Enter** en la ventana del entorno para detenerlo antes de cambiar de modalidad. Una instalación nueva crea sus credenciales y comienza con el historial vacío.

### 🌐 Servicios locales

| Servicio | Dirección |
| :--- | :--- |
| Editor y emisor Node-RED | http://127.0.0.1:1881 |
| Catálogo de activos | http://127.0.0.1:1881/catalogo |
| Tablero Grafana | http://127.0.0.1:13000/d/temperatura-tic/temperatura-del-laboratorio |
| Consola de operaciones | http://127.0.0.1:8505 |
| Consola de medición | http://127.0.0.1:8506 |

InfluxDB usa el puerto `18086` y el receptor contenedorizado el `1882`. Todos los servicios escuchan solo en la interfaz local.

<a id="operacion"></a>

## 🎮 Operación

### 📡 Enviar lecturas

En la pestaña **Laboratorio TIC** del editor Node-RED, los botones del simulador publican **26,8 · 27,0 · 29,5 · 30,0 · 31,2 °C** para `RACK-01`. También puede usarse un emisor externo con temperatura en °C y marca Unix en milisegundos:

```powershell
$lectura = @{ dispositivo = "RACK-01"; temperatura = 31.2; ts_ms = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() }
Invoke-RestMethod -Uri 'http://127.0.0.1:1881/api/lecturas' -Method Post -ContentType 'application/json' -Body ($lectura | ConvertTo-Json)
```

### 🛎️ Atender una alerta

| Paso | Pestaña | Acción |
| :-: | :--- | :--- |
| 1️⃣ | **Consola de operaciones** | Actualizar la lista, seleccionar la alerta y pulsar **Consultar activo**. Para `RACK-01` el robot devuelve **LAB-02** y **Soporte de infraestructura** |
| 2️⃣ | **Monitoreo** | Grabar o adjuntar un parte de voz, **Transcribir** y **Vincular nota** |
| 3️⃣ | **Expediente** | **Preparar borrador**. La **Auditoría del análisis** muestra las variantes zero-shot y few-shot con sus entradas y salidas |
| 4️⃣ | **Atención** | **Solicitar aprobación** → **Aprobar y registrar ticket**. El **Registro de decisiones y ejecución** muestra llamadas, decisión e identificador del ticket |

- El CSV y la bitácora del robot quedan en `rpa/salida/`.
- Un activo ausente o una ficha incompleta pasan a **Revisión de datos**.
- **Reintentar registro** recupera la orden guardada; la mesa registra un único ticket por lectura.
- El audio de referencia [`asistente/nota_demostracion.wav`](asistente/nota_demostracion.wav) corresponde a una alerta de `RACK-01` a 31,2 °C.

<a id="pruebas"></a>

## 🧪 Pruebas y CI/CD

### 🔁 Pipeline de despliegue

Con Docker y Compose activos, estos comandos validan la infraestructura y ejecutan los dos escenarios en entornos temporales:

```powershell
docker compose --env-file devops/ejemplo.env config --quiet
python devops/pipeline.py --salida evidencia/exitosa.json
python devops/pipeline.py --regresion-umbral --salida evidencia/bloqueada.json
```

| Escenario | Qué hace | Resultado |
| :--- | :--- | :--- |
| ✅ **Válido** | Construye la imagen, valida permisos del contenedor, comprueba respuestas HTTP y registros de InfluxDB, reemplaza el receptor y confirma que el historial se conserva | Despliegue aprobado |
| 🛑 **Regresión de umbral** | Introduce `>= 30` en una copia temporal. El control detecta la alerta indebida a 30 °C y omite el despliegue | Termina con código `1` |

### ⚙️ GitHub Actions

El [workflow `recepcion.yml`](.github/workflows/recepcion.yml) se ejecuta en `push` a `main` y `evidencia`, en `pull_request` y de forma manual.

| Disparador | Ejecución |
| :--- | :--- |
| `main`, pull requests | **Validación y despliegue del receptor** |
| Rama `evidencia` o `workflow_dispatch` con `regresion` | **Prueba de bloqueo del umbral** (falla por diseño: demuestra que el despliegue se bloquea) |

🔗 [Despliegue aprobado](https://github.com/ErickUI/ProyectoFinal/actions/runs/46357206595) · [Despliegue bloqueado](https://github.com/ErickUI/ProyectoFinal/actions/runs/46324536782) · [Validación y resultados](verificacion/devops/github.json) · [Instalación comprobada desde el paquete](verificacion/devops/integracion.json)

### 🧷 Pruebas de la consola

No requieren credenciales:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s asistente -p "test_*.py" -v
```

Con el entorno activo y un ticket local de `RACK-01` a 31,2 °C, la matriz de aceptación se reproduce con su identificador:

```powershell
.\.venv\Scripts\python.exe pruebas\medicion.py --ticket TK-IDENTIFICADOR
```

**`Medir tiempos de atención.cmd`** inicia la consola de medición. Tras seis ensayos, `pruebas/medicion.py --exportar-kpi` exporta los registros. Por defecto se escribe en `.laboratorio/verificacion`.

<a id="evidencia"></a>

## 📊 Evidencia de operación

| Comprobación | Registros |
| :--- | :--- |
| 📡 Telemetría | [Cinco lecturas persistidas](verificacion/pruebas/matriz/telemetria.json) |
| 🟢 **P01** · Lectura normal | [Historial sin incidente](verificacion/pruebas/matriz/P01.json) |
| 🔴 **P02** · Alerta aprobada | [Expediente y ticket](verificacion/pruebas/matriz/P02.json) · [Ficha UiPath](verificacion/pruebas/matriz/P02-ficha.csv) |
| 🟡 **P03** · Activo sin ficha | [Derivación a revisión](verificacion/pruebas/matriz/P03.json) · [Consulta UiPath](verificacion/pruebas/matriz/P03-consulta.csv) |
| 🎙️ Audio y conversación | [Transcripción y comparación de prompts](verificacion/ia/Expediente-RACK-01.zip) · [Respuesta de la consola](verificacion/ia/consulta-web.json) |
| ⏱️ Tiempo de atención | [Seis ensayos](verificacion/pruebas/kpi/mediciones.csv) · [Cálculo](verificacion/pruebas/kpi/resultado.json) · [Captura](verificacion/pruebas/kpi/resultado-consola.png) |

La [matriz de aceptación](verificacion/pruebas/matriz/resultados.csv) documenta el resultado esperado y el obtenido por caso.

### ⏱️ Reducción del tiempo de atención

El indicador mide el tiempo desde la detección hasta que el ticket queda listo para derivar.

| Modalidad | Tiempo medio (3 ensayos) |
| :--- | :-: |
| Manual | 157,785 s |
| Asistida | 42,378 s |
| **Reducción observada** | **73,14 %** |

<a id="estructura"></a>

## 📁 Estructura del repositorio

| Ruta | Contenido |
| :--- | :--- |
| [`asistente/`](asistente) | Consola de operaciones, agente de atención y pruebas |
| [`iot/`](iot) | [Flujo completo de Node-RED](iot/flujo_temperatura.json), [exportación independiente del agente](iot/agente_atencion.json), catálogo de activos y tablero Grafana |
| [`rpa/`](rpa) | [Proyecto editable y paquete de UiPath](rpa) · [`BotCatalogoRacks.1.0.1.nupkg`](rpa/paquetes/BotCatalogoRacks.1.0.1.nupkg) |
| [`devops/`](devops) | [Pipeline](devops/pipeline.py), receptor y [variables de ejemplo](devops/ejemplo.env) |
| [`compose.yaml`](compose.yaml) | Receptor y base de datos en contenedores |
| [`pruebas/`](pruebas) | Consola de pruebas y herramienta de medición de tiempos |
| [`verificacion/`](verificacion) | Registros de CI/CD, IA, matriz de aceptación y mediciones |
| [`.github/workflows/`](.github/workflows) | Workflow de integración y despliegue |

