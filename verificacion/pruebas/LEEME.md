# Pruebas de aceptación

La [matriz](matriz/resultados.csv) vincula cada caso con el registro obtenido. P01 y P03 usan lecturas nuevas enviadas al receptor. P02 comprueba en la instalación la lectura, ficha, borrador, aprobación humana y ticket registrados previamente. Repetir la orden de registro de P02 debe devolver el mismo ticket.

| Caso | Captura de la consola |
|---|---|
| P01 · 27 °C | [Lectura en el historial](matriz/P01-historial.png) |
| P02 · 31,2 °C | [Ticket aprobado](matriz/P02-ticket.png) |
| P03 · RACK-99 | [Derivación a revisión](matriz/P03-revision.png) |

Para repetir las tres pruebas, inicia el laboratorio y registra un ticket de RACK-01 a 31,2 °C con la consola de atención. Ejecuta `python pruebas/medicion.py --ticket ID-DEL-TICKET` con el Python que tenga instaladas las dependencias del proyecto. La ejecución guarda la matriz, los comprobantes JSON y las consultas de UiPath.

## Indicador de tiempo

La [planilla de mediciones](kpi/mediciones.csv) vincula cada intervalo con los identificadores de la lectura, el incidente y el ticket. El [resultado](kpi/resultado.json) calcula la diferencia y la reducción únicamente con tres ensayos completos de cada modalidad.

El ensayo concluido registró 157,785 s de media manual y 42,378 s de media asistida. La diferencia fue de 115,407 s y la reducción fue del 73,14 %. La [captura de la consola](kpi/resultado-consola.png) muestra los seis registros. La [muestra de telemetría](matriz/telemetria.json) conserva las cinco temperaturas de referencia y sus identificadores recuperados de InfluxDB.

1. Usa la misma estación, el mismo operador, el mismo catálogo y el audio de referencia. Abre **Medir tiempos de atención.cmd** con el laboratorio iniciado. Deja preparada una sesión de Chrome y el robot.
2. Pulsa **Iniciar ensayo** cuando estés listo. Cada ensayo publica una lectura nueva de RACK-01 a 31,2 °C. Sigue la secuencia manual, asistida, asistida, manual, manual y asistida.
3. En la modalidad manual, escucha el parte, busca el rack en el catálogo y escribe el contenido del ticket. En la asistida, UiPath consulta el catálogo, Groq transcribe y prepara el borrador y Node-RED organiza el registro. El mismo operador revisa el borrador y confirma el ticket.
4. El inicio es la fecha UTC de la detección persistida en InfluxDB. El fin es la fecha UTC de registro del ticket listo para derivar. Incluye la espera de UiPath, Groq y del operador. Entre ensayos se puede hacer una pausa. Si un ensayo se interrumpe, registra el motivo antes de repetirlo.
5. Exporta los registros con `python pruebas/medicion.py --exportar-kpi`. La medición local se conserva en `.laboratorio/medicion`.

La reducción es `(promedio manual - promedio asistido) / promedio manual × 100`. Un resultado negativo indica que la modalidad asistida tomó más tiempo en estas condiciones. El alcance es la puesta en cola local. Los tiempos dependen de la conexión, del arranque de UiPath y de la familiaridad del operador con el catálogo. Tres repeticiones por modalidad describen el ensayo del prototipo.
