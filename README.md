# Infraestructura térmica

Monitoreo y atención de alertas de temperatura para racks. El receptor guarda cada lectura en InfluxDB y el tablero de Grafana muestra el historial. Cuando la temperatura supera 30 °C, el operador puede recuperar la ficha con UiPath, preparar el expediente con Groq y autorizar un ticket en la mesa local.

## Ejecutar en Windows

1. Extrae la carpeta completa o clona este repositorio. Instala Python y Node.js con npm. El bot requiere Chrome, la extensión de UiPath y un robot con licencia activa.
2. Ejecuta **Preparar entorno.cmd**. Para la transcripción, el chat y el agente, configura tu clave con **Configurar Groq.cmd**.
3. Para la modalidad contenedorizada, inicia Docker con contenedores Linux y Compose. Ejecuta **Iniciar laboratorio con Docker.cmd** y espera **Listo**. En el equipo de desarrollo también se admite el motor Docker de la distribución WSL `TIC-DevOps`. Puedes elegir **Iniciar laboratorio.cmd** para la modalidad nativa. Cada modalidad conserva su propio historial y utiliza los mismos puertos del operador. Para cambiar entre ellas, cierra la ventana del laboratorio con Enter antes de abrir la otra.
4. Abre el [simulador](http://127.0.0.1:1881), pestaña **Laboratorio TIC**, y pulsa **30,0 °C** y **31,2 °C**. En el [tablero de temperatura](http://127.0.0.1:13000/d/temperatura-tic/temperatura-del-laboratorio) aparecerán como **NORMAL** y **ALERTA**. Ejecuta **Abrir asistente de temperatura.cmd** para consultar el activo, adjuntar el parte de voz y tramitar el ticket.

El [manual de operación](LEEME.md) detalla las versiones probadas, la instalación y el recorrido hasta el comprobante. Los servicios de datos y la consola escuchan en la interfaz local. En la modalidad Docker, la ruta del sensor conserva `POST /api/lecturas` en el puerto 1881 y delega la recepción en el contenedor del puerto 1882. Grafana, la consola y el agente leen el mismo historial. Compose mantiene el volumen al cerrar la ventana. El acceso de escritura del receptor se concede exclusivamente al bucket del laboratorio.

## Reproducir el pipeline

Con Docker y Compose activos, abre una terminal en la raíz y ejecuta los dos comandos.

```powershell
python devops/pipeline.py --salida evidencia/exitosa.json
python devops/pipeline.py --regresion-umbral --salida evidencia/bloqueada.json
```

Cada ejecución crea una red, una base y unos contenedores temporales. El primer comando valida la infraestructura, construye la imagen, comprueba los privilegios, envía las cinco lecturas y coteja las respuestas HTTP con los datos guardados. También comprueba el rechazo de una entrada fuera del rango del sensor. Al pasar estos controles, reemplaza el receptor por otro contenedor de la misma imagen y envía una lectura adicional. El historial debe conservarse. El segundo comando cambia únicamente una copia temporal del comparador a `>= 30`. La lectura de 30 °C hace fallar la prueba, el comando termina con código 1 y el despliegue queda omitido. Las pruebas de CI funcionan sin Groq ni UiPath.

La definición de infraestructura es [compose.yaml](compose.yaml). Declara los servicios, el volumen, la espera por salud, las restricciones del receptor y los puertos. Para validar su sintaxis en una terminal con Docker disponible, ejecuta `docker compose --env-file devops/ejemplo.env config --quiet`. El pipeline también valida las propiedades del manifiesto y del usuario configurado en la imagen. Las imágenes base se fijan por digest.

El [workflow de GitHub Actions](.github/workflows/recepcion.yml) ejecuta el mismo programa en Linux. Un push a `main` o un pull request ejecuta la ruta normal. La rama `codex/evidencia-umbral` y la opción manual **Comprobar que la regresión del umbral bloquea el despliegue** reproducen el bloqueo de prueba. El artefacto de cada ejecución conserva el resultado y la etapa alcanzada. [Abrir GitHub Actions](https://github.com/ErickUI/ProyectoFinal/actions/workflows/recepcion.yml).

## Evidencias

- GitHub Actions registró el [despliegue aprobado](https://github.com/ErickUI/ProyectoFinal/actions/runs/46324535702) y el [bloqueo por la lectura de 30 °C](https://github.com/ErickUI/ProyectoFinal/actions/runs/46324536782). Los [resultados descargados de ambos artefactos](verificacion/devops/github.json) se pueden consultar fuera de línea.
- [Ejecución exitosa con Docker](verificacion/devops/exitosa.json) y [ejecución bloqueada](verificacion/devops/bloqueada.json).
- [Prueba de instalación desde el ZIP](verificacion/devops/integracion.json) con los identificadores de 30 °C y 31,2 °C recuperados desde Grafana y la consola.
- [Registro del ticket aprobado](verificacion/atencion/ticket-aprobado.json) y [excepción del rack sin ficha](verificacion/atencion/revision-sin-ficha.json).
- [Expediente con transcripción y comparación de prompts](verificacion/ia/Expediente-RACK-01.zip).
- [Matriz formal y ejecución del indicador](verificacion/pruebas/LEEME.md).

El proyecto adapta la secuencia de construcción, pruebas y despliegue de la TA1 al receptor térmico real. El flujo fuente de Node-RED es común a la modalidad nativa y a la imagen. Los componentes de la estación Windows conservan las interfaces del robot y del operador.
