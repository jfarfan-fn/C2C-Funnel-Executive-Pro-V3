# C2C Funnel Executive Pro V3

Aplicación nativa de Streamlit en un proyecto independiente. La portada abre directamente el menú de seis módulos. El acceso de usuarios se gestiona con la privacidad nativa de Streamlit Community Cloud.

## Origen y alcance

| Vista | Implementación vigente reutilizada | Lecturas |
| --- | --- | --- |
| Retenciones | Agregados LTS y llamadas de Executive Pro, embudo de siete niveles, distribuciones y evolutivos | LTS, Interacciones, derivados publicados |
| Total de contactados | Clasificaciones y denominadores vigentes, desglose y ampliación diaria | LTS y mapeo vigente de tipificaciones |
| Total Leads | Origen, primera llamada, horario de gestión, evolución y ampliación diaria | LTS e Interacciones |
| Efectividad | Intenciones, retenidos, ajuste neto y efectividad, evolutivos y desgloses | Efectividad o Parquet publicado |
| Cumplimiento de horas | Motor oficial, KPI, evolución, distribución y detalle diario | Tiempos, programación, dotación y Parquet |
| Análisis por asesor | Versión personal aprobada con 25 columnas, gráfico de doble eje, matriz diaria y Excel | Mismo motor y caché de Horas |

Los módulos de Operaciones provienen de C2C-Funnel en `2c11edceb0b69dfce6da1bceaadc500025c27b46`. La lectura y los indicadores de Horas coinciden con Control de Horas en `b05d51ac38141805cf051e8469eb96923f22b4cc`; el componente de asesor proviene de ese mismo commit. PAUSA DIA y DISPO DIA conservan sus encabezados con el cálculo pendiente. Las fórmulas de Family quedan fuera del proyecto.

Los meses sellados requieren derivados publicados. Los cruces de llamadas de Operaciones en meses sellados requieren el derivado correspondiente. Si el motor vigente carece de ese derivado, se indica cobertura incompleta sin reconstruir el mes. Los registros ausentes se mantienen como tales.

## Despliegue privado

1. Crear una app nueva en Streamlit Community Cloud desde el repositorio privado de V3. Seleccionar la rama `main`, `streamlit_app.py` y Python 3.12.
2. En **Settings → Sharing**, comprobar **Only specific people can view this app**. Mantener la privacidad mientras la app acceda a datos de la operación.
3. Abrir **Settings → Secrets**, pegar `streamlit-secrets.example.toml` y reemplazar el marcador por el JSON completo original de la cuenta de servicio autorizada. Conservar las comillas simples triples y los escapes del JSON.
4. Cambiar `FUNNEL_ENABLE_DATA = true` y guardar. Mantener el mapeo vigente `FUNNEL_WRAPUPS` si existe en QA. Para consultar históricos de Horas, trasladar las referencias vigentes de `FUNNEL_HORAS_ARCHIVE_DRIVE`, con sus IDs y SHA-256. Los demás identificadores se configuran únicamente si la fuente correspondiente los requiere.

La cuenta de servicio se valida por correo y el cliente solicita exclusivamente `drive.readonly`. La publicación de derivados sigue en el servicio existente. Esta aplicación consume esos archivos y verifica los checksums que prevé el motor oficial.

## Ejecución y prueba local

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
node tests/test_renderers.cjs
streamlit run streamlit_app.py
```

Las pruebas incluidas usan datos de prueba aislados. La equivalencia con QA requiere ejecutar los seis módulos con el mismo corte, campaña y filtros. La validación operativa incluye lectura privada de Drive, históricos, exportaciones, navegación, tiempos fríos y calientes y uso de memoria bajo carga.
