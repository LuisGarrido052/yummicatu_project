# Anexo IA: Uso de herramientas de Inteligencia Artificial (Evaluación 4)

Durante el desarrollo de la **Evaluación Sumativa N°4: API RESTful con Soporte de Sincronización Offline** del proyecto **Yummi Catu**, se utilizó asistencia de Inteligencia Artificial para auditar el proyecto, diseñar la arquitectura RESTful con autenticación JWT, aplicar recomendaciones de seguridad en el procesamiento masivo de archivos JSON y optimizar la inserción masiva en base de datos.

> Todos los prompts utilizados en esta evaluación están transcritos a continuación junto con los cambios verificables aplicados en el código fuente, dando cumplimiento a los criterios **3.1.2 (Indicador 5)** y **3.1.4 (Indicador 11)** de la Escala de Apreciación N° 04.

## Resumen de Prompts (Evaluación 4)

| N° | Fecha | Enfoque | Resultado aplicado en el proyecto |
| --- | --- | --- | --- |
| 1 | 01-12-2026 | Auditoría integral, adecuación e implementación de Yummi Catu – Evaluación 4 | Configuración de DRF + SimpleJWT, serializadores, `ModelViewSet` CRUD, `/api/sync/`, comando `sync_offline` y suite de pruebas en `reposteria/tests_api.py` |
| 2 | 01-12-2026 | Recomendaciones de seguridad al procesar archivos JSON masivos en Django y JWT | Límites de tamaño/registros, validación estricta previa, `UTF-8` / `json.loads`, `JWTAuthentication` e `IsAuthenticated` |
| 3 | 01-12-2026 | Optimización y refactorización de la inserción masiva offline en Django ORM | Eliminación de consultas N+1 con `in_bulk()`, `bulk_create()`, `bulk_update()` y `transaction.atomic()` en `reposteria/api/sync_service.py` |

---

## Prompts exactos y aplicación técnica

### Prompt 1 · 01-12-2026 · Auditoría e implementación de API RESTful, JWT y Sincronización Offline

> Actúa como un ingeniero de software senior, arquitecto de sistemas y analista QA. Analiza, audita, corrige y completa el proyecto Yummi Catu (`D:\yummicatu_project`) tomando como referencia la Evaluación Sumativa N°4 y la Escala de Apreciación N°04, sin reconstruir la aplicación ni eliminar funcionalidades existentes: configura Django REST Framework y SimpleJWT, crea los `ModelSerializer`, implementa los `ModelViewSet` CRUD, configura las rutas REST, implementa el endpoint `/api/sync/` para carga masiva desde archivo JSON offline, ejecuta las pruebas automatizadas y documenta el cumplimiento.

**Uso de la respuesta:**
- Se instalaron e integraron `djangorestframework` y `djangorestframework-simplejwt` en `requirements.txt` y `yummicatu_project/settings.py`.
- Se estructuró el paquete `reposteria/api/` con separación lógica (`serializers.py`, `views.py`, `urls.py`, `sync_service.py`).
- Se implementaron las operaciones CRUD (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`) para `Producto`, `Cliente` y `Solicitud`, protegiendo la integridad referencial (`ProtectedError` -> HTTP `409 Conflict`).
- Se crearon 8 pruebas automatizadas en `reposteria/tests_api.py` y el archivo de prueba `data/datos_offline_ejemplo.json`.

---

### Prompt 2 · 01-12-2026 · Recomendaciones de seguridad al procesar archivos JSON masivos y JWT (Indicador 5)

> Recomendaciones de seguridad al procesar archivos JSON masivos en Django y proteger una API RESTful con JWT (SimpleJWT), evitando inserción de datos corruptos, ataques de denegación de servicio o exposición de credenciales.

**Recomendaciones de seguridad aplicadas en el código:**
1. **Límite de tamaño de archivo (`SYNC_OFFLINE_MAX_BYTES`) y límite de registros (`SYNC_OFFLINE_MAX_RECORDS`):** En `yummicatu_project/settings.py` y `reposteria/api/views.py` (`SyncOfflineAPIView`) se limita cada carga a **5 MB** y **1.000 registros** por lote para prevenir agotamiento de memoria (OOM) y denegación de servicio (DoS).
2. **Validación de extensión, codificación y parseo seguro:** Se exige extensión `.json`, decodificación estricta `UTF-8` (`UnicodeDecodeError` -> HTTP `400`) y parseo con `json.loads` (`JSONDecodeError` -> HTTP `400`).
3. **Validación estricta de esquema y tipos antes de escribir en BD:** Todos los registros se validan previamente con serializadores DRF (`SyncProductoItemSerializer`, `SyncClienteItemSerializer`, `SyncSolicitudItemSerializer`), incluyendo la validación del dígito verificador del RUN chileno (`validar_run`), precios positivos y cantidades `>= 1`. Si algún registro está corrupto, se rechaza el lote completo con HTTP `400` sin insertar datos parciales.
4. **Atomicidad transaccional (`transaction.atomic()`):** Toda la sincronización se ejecuta dentro de una transacción única para evitar estados inconsistentes ante fallos intermedios.
5. **Autenticación JWT obligatoria y protección de endpoints:** `JWTAuthentication` e `IsAuthenticated` configurados como métodos por defecto en `REST_FRAMEWORK` (`settings.py`) y explícitamente en `ProductoViewSet`, `ClienteViewSet`, `SolicitudViewSet` y `SyncOfflineAPIView`. La clave `SECRET_KEY` permanece aislada en `.env` y los tokens `Bearer` tienen expiración acotada (`ACCESS_TOKEN_LIFETIME = 60 min`, `REFRESH_TOKEN_LIFETIME = 1 day`).

---

### Prompt 3 · 01-12-2026 · Optimización y refactorización de inserción masiva offline (Indicador 11)

> Optimiza y refactoriza la lógica de inserción masiva de registros desde un archivo JSON offline en Django ORM para evitar consultas N+1, mantener la integridad referencial y garantizar atomicidad.

**Refactorización y optimización aplicada (`reposteria/api/sync_service.py`):**
- **Problema del enfoque ingenuo (N+1 queries):** Iterar registro por registro ejecutando `Producto.objects.get(...)`, `Cliente.objects.update_or_create(...)` y `Solicitud.objects.create(...)` genera múltiples consultas SQL por cada fila ($O(N)$ viajes a MySQL/SQLite) y puede dejar la base de datos parcialmente modificada si falla un registro intermedio.
- **Solución refactorizada:**
  1. **Separación en capa de servicio:** Se extrajo la lógica a `reposteria/api/sync_service.py` (`ejecutar_sincronizacion_offline`), reutilizada tanto por el endpoint `/api/sync/` (`SyncOfflineAPIView`) como por el comando CLI `python manage.py sync_offline`.
  2. **Precarga en memoria (`in_bulk`):** Antes de construir los objetos, se consultan en lote las claves existentes con `.in_bulk(...)` obteniendo diccionarios en memoria para resolución $O(1)$ sin consultas N+1.
  3. **Operaciones por lote (`bulk_create` y `bulk_update`):** Los registros nuevos se insertan en una sola sentencia SQL por entidad mediante `bulk_create`, y los existentes se actualizan mediante `bulk_update`.
  4. **Preservación de reglas de negocio:** Dado que `bulk_create` no invoca `Model.save()`, `_sincronizar_solicitudes` congela explícitamente `precio_unitario` desde el producto asociado antes de insertar.
  5. **Integridad referencial al eliminar:** En `ProductoViewSet.destroy()` se captura `ProtectedError` y se responde HTTP `409 Conflict` en JSON cuando un producto tiene solicitudes asociadas.

---

## Referencias (APA 7.ª edición)

Anthropic. (2026). *Claude* [Modelo de lenguaje de gran tamaño]. https://claude.ai

Django REST Framework. (2025). *Serializers, ViewSets and Permissions*. https://www.django-rest-framework.org/

Django Software Foundation. (2025). *Database transactions & QuerySet API reference (`bulk_create`, `in_bulk`)*. Django documentation. https://docs.djangoproject.com/en/5.2/ref/models/querysets/

Jazzband. (2025). *Simple JWT: A JSON Web Token authentication plugin for Django REST Framework*. https://django-rest-framework-simplejwt.readthedocs.io/
