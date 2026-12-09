# Reglas del proyecto DCIC-Flix26

## Modo de trabajo
Este proyecto se construye de a un servicio por vez. Al recibir una tarea:
- Crear o modificar únicamente los archivos del servicio solicitado en el prompt actual.
- NO crear otros microservicios, ni generar Dockerfile, compose.yaml ni .dockerignore hasta que se pida explícitamente.
- No asumir que los demás servicios ya existen en el repositorio. Guiarse estrictamente por los contratos de este archivo.
- Orden de implementación planificado:
1. Integración de infraestructura y mensajería: rabbitmq + mongodb en compose.yaml.
2. catalog-service.
3. reviews-service.
4. recommendations-service.
5. reviews-worker.
6. MCP
7. clean-agent.
8. api-gateway.
9. Frontend.
10. translate-agent.

## Reglas técnicas y de calidad
- Cada microservicio vive en su propia carpeta y mantiene su propio requirements.txt (o package.json). No compartir código acoplado fuera de su directorio.
- No dejar código muerto, funciones sin usar, `TODO` genéricos ni dependencias innecesarias en requirements.txt o package.json.
- Evitar comentarios obvios línea por línea.
- Todos los microservicios en Python deben seguir la misma estructura interna, manejo de configuración mediante variables de entorno (.env) y clientes estándar (pymongo, pika, httpx).
- En todos los microservicios REST internos, los ObjectId se serializan a str manteniendo el nombre original de la clave ("_id", "movie_id"). Cualquier mapeo a "id" ocurre únicamente en la capa GraphQL de api-gateway.
- ISODate/datetime se serializan en formato ISO 8601 (str); valores NaN o Infinity se convierten a null.
- Los endpoints paginados devuelven { "items": [...], "total": int, "page": int, "limit": int }. Los endpoints sin paginación (/genres, /users, recomendaciones) devuelven un array JSON directo [...].
- Ordenamiento siempre determinístico (ej. date descendente con _id descendente como desempate para reseñas/logs, user_id ascendente para usuarios, alfabético para géneros).

## Reglas de seguridad
- Frontend NUNCA se conecta a backend_net, ni conoce o resuelve mongodb ni rabbitmq.
- Frontend únicamente se comunica con api-gateway vía GraphQL.
- Api-gateway es el único intermediario entre frontend y el resto de los servicios.
- Nunca escribir API keys, URIs ni contraseñas en el código fuente. Leer todo desde variables de entorno y documentar las claves nuevas en .env.example.

## Protocolos y comunicación entre servicios
- Protocolos:
  - Frontend ↔ api-gateway: GraphQL.
  - Api-gateway ↔ microservicios internos (catalog-service, reviews-service, recommendations-service, clean-agent, translate-agent): REST (HTTP/JSON).
  - Ingesta de votos/reseñas y eventos de sistema: RabbitMQ.
- Topología de RabbitMQ:
  - **Eventos de sistema (difusión):** se publican en el exchange `topic` durable `system.events` con estas routing keys:
    - `data.cleaned`: publicado por `clean-agent`; consumido por `recommendations-service` y `api-gateway` en colas independientes.
    - `recommender.ready`: publicado por `recommendations-service`; consumido por `api-gateway`.
    - `review.persisted`: publicado por `reviews-worker` tras guardar una reseña válida; consumido por `recommendations-service`.
  - **Cola de ingesta de reseñas:** `user.reviews` (durable), publicada por `api-gateway` y consumida exclusivamente por `reviews-worker` con `ack` manual.
  - **Manejo de errores en `reviews-worker`:** si llega un mensaje roto o con datos inválidos, registrar un log sobre el error y descartarlo sin reencolar (`requeue=False`) para evitar bucles infinitos. Si un usuario vota una película que ya había votado, actualizar su voto en vez de duplicarlo.
- `reviews-service` solo lee de MongoDB.

## Propiedad de datos en MongoDB
Aunque los servicios comparten la misma base de MongoDB, cada colección tiene dueños claros de escritura para evitar acoplamiento accidental:
- `movies`: escriben `clean-agent` (durante el saneamiento, directamente o vía tools curadas de `MCP/`) y `translate-agent` únicamente sobre el caché `translations.<lang>` vía `MCP/` (`save_movie_translations`). Resto de los servicios: solo lectura.
- `reviews`: escriben `clean-agent` (saneamiento inicial), `reviews-worker` (nuevos votos/reseñas) y `translate-agent` únicamente sobre el caché `translations.<lang>` vía `MCP/` (`save_movie_translations`). `reviews-service` y `recommendations-service`: solo lectura.
- `audit_summary` y `audit_logs`: escribe solo `clean-agent` (directamente o vía tools de auditoría de `MCP/`).
- `system_status`: `clean-agent` actualiza `CLEANING → INDEXING` y `cleaned`; `recommendations-service` actualiza `INDEXING → READY` y `recommender_ready`.

## Ciclo de vida
- El sistema maneja tres estados globales en `system_status`: `CLEANING → INDEXING → READY`.
- `api-gateway` mantiene el estado en memoria:
  - Al iniciar, hace una única consulta a `clean-agent` (`GET /status`) para sincronizarse con el estado actual y no quedar trabado si arrancó tarde o se reinició.
  - A partir de ahí, actualiza su estado escuchando `data.cleaned` y `recommender.ready` en `system.events` (no consulta a `clean-agent` en cada request).
- Cuando los datos ya se encuentren limpios en el volumen de Mongo (`system_status.cleaned == true`), `clean-agent` no debe volver a ejecutar la limpieza ni llamar al LLM.
- Todo debe inicializarse de forma automática sin pasos manuales.

## Restricciones del negocio
- `recommendations-service` debe precomputar matrices en RAM al recibir `data.cleaned` (o al iniciar si detecta `system_status.cleaned == true`).
- Está prohibido entrenar modelos o calcular similitudes completas contra todo el catálogo durante una petición HTTP.
- Al recibir `review.persisted`, `recommendations-service` debe actualizar en memoria el historial del usuario afectado para reflejar el nuevo voto sin reentrenar todo el catálogo.
- Mientras el estado no sea `READY`, el frontend debe permitir explorar el catálogo y leer reseñas previas, pero debe mostrar un aviso visual y deshabilitar recomendaciones y el envío de nuevos votos.
- Como el envío de reseñas pasa por RabbitMQ de forma asíncrona, el frontend debe mostrar confirmación visual inmediata al enviar un voto.
- La ruta oculta `/audit` debe existir en el frontend accesible por URL directa, sin enlace visible en la barra de navegación pública.

## Estructura del repositorio y stack

dcic-flix26/
├── compose.yaml
├── .env.example
├── AGENTS.md
├── README.md
├── dataset/
│   ├── mongo-init.sh
│   ├── movies.json.gz
│   └── reviews.json.gz
├── frontend/                 # React + Vite + Tailwind (puerto 5173 / 80)
├── api-gateway/              # Python + FastAPI + Strawberry GraphQL (puerto 8000)
├── catalog-service/          # Python + FastAPI (puerto 8001)
├── reviews-service/          # Python + FastAPI (puerto 8002)
├── recommendations-service/  # Python + FastAPI + scikit-learn/scipy (puerto 8003)
├── clean-agent/              # Python + FastAPI + LLM SDK (puerto 8004)
├── translate-agent/          # Python + FastAPI + LLM SDK (puerto 8005)
├── MCP/                      # Python + FastMCP (servidor MCP compartido, puerto 8006 / stdio)
└── reviews-worker/           # Python + pika + pymongo (sin puerto HTTP)

## Estructura estándar de microservicios Python

Todos los servicios Python deben mantener una estructura uniforme dentro de `<servicio>/app/` con `requirements.txt` en la raíz del servicio:

- `app/__init__.py`
- `app/config.py`: Carga estricta de variables de entorno con `load_dotenv(find_dotenv())` (`os.environ[...]`, sin credenciales ni URLs hardcodeadas como fallback).
- `app/database.py`: Conexión y acceso a MongoDB (solo en servicios que acceden a la base de datos).
- `app/serializers.py`: Transformación de documentos MongoDB a dicts JSON (`_id` como str) (solo en servicios que exponen documentos).
- `app/routes.py`: Definición de endpoints FastAPI mediante `APIRouter` (solo en servicios HTTP REST).
- `app/main.py`: Instancia de la app, registro de routers, ciclo de vida y punto de entrada.

### Módulos adicionales permitidos según responsabilidad
- `app/messaging.py`: Conexión, consumidores y publicadores de RabbitMQ.
- `app/recommender.py`, `app/cleaner.py`, `app/llm.py`: Lógica de dominio o integración con IA.
- No crear archivos vacíos ni duplicar lógica en `main.py` cuando corresponde separarla en `routes.py` o `database.py`.

## Variables de entorno estándar
Todos los servicios leen su configuración desde estas variables, los valores reales viven únicamente en `.env`, ignorado por Git, y se documentan con valores de ejemplo en `.env.example`:

- Base de datos (`catalog-service`, `reviews-service`, `recommendations-service`, `reviews-worker`, `clean-agent`, `MCP`):
  - `MONGO_URI`
  - `MONGO_DB`
- Servidor MCP (`MCP`):
  - `MCP_TRANSPORT` (`streamable-http` | `sse` | `stdio`, por defecto `streamable-http`)
  - `MCP_HOST` (por defecto `0.0.0.0`)
  - `MCP_PORT` (por defecto `8006`)
  - `MCP_DEFAULT_LIMIT` (por defecto `20`)
  - `MCP_MAX_LIMIT` (por defecto `50`)
  - `MCP_MAX_TEXT_CHARS` (por defecto `600`)
- Mensajería (`api-gateway`, `recommendations-service`, `reviews-worker`, `clean-agent`):
  - `RABBITMQ_URL`
- LLM (`clean-agent`, `translate-agent`):
  - `LLM_PROVIDER`
  - `LLM_API_KEY`
  - `LLM_MODEL`
- Api-gateway:
  - `CATALOG_SERVICE_URL`
  - `REVIEWS_SERVICE_URL`
  - `RECOMMENDATIONS_SERVICE_URL`
  - `CLEAN_AGENT_URL`
  - `TRANSLATE_AGENT_URL`
- Frontend:
  - `VITE_API_URL`

## Esquema de MongoDB para 'movies' luego de saneamiento de los datos
{
  "_id": "ObjectId",
  "title": "string (sin espacios espurios)",
  "year": "int | null (extraído con regex o rescatado de released si es null)",
  "runtime": "int | null (en minutos, siempre > 0 si no es null)",
  "genres": ["Action", "Drama"],
  "plot": "string",
  "fullplot": "string",
  "cast": ["string"],
  "directors": ["string"],
  "writers": ["string"],
  "languages": ["string"],
  "countries": ["string"],
  "rated": "string | null",
  "released": "ISODate | null",
  "poster": "string | null (URL)",
  "imdb": { "rating": "float | null", "votes": "int | null", "id": "int | null" },
  "translations": { "<lang>": { "plot": "string", "fullplot": "string" } }
}

## Esquema de MongoDB para 'reviews' luego de saneamiento de los datos
{
  "_id": "ObjectId",
  "movie_id": "ObjectId (referencia válida a movies._id)",
  "user_id": "string (usr_0001 .. usr_2000; usr_0000 es Anonymous)",
  "user_name": "string",
  "user_email": "string",
  "rating": "int (estricto entre 1 y 5)",
  "comment": "string",
  "date": "ISODate",
  "rating_imputed_by_llm": false,
  "translations": { "<lang>": "string" }
}

## Esquemas de resumen y logs de auditoría para /audit
### audit_summary
{
  "_id": "latest",
  "started_at": "ISODate",
  "finished_at": "ISODate",
  "metrics": {
    "movies_deduplicated": 0,
    "years_normalized": 0,
    "runtimes_normalized": 0,
    "genres_normalized": 0,
    "imdb_ratings_fixed": 0,
    "titles_trimmed": 0,
    "spam_reviews_purged": 0,
    "out_of_range_ratings_fixed": 0,
    "dates_normalized": 0,
    "orphan_reviews_deleted": 0,
    "duplicate_votes_resolved": 0,
    "ratings_imputed_by_llm": 0
  }
}

### audit_logs
{
  "_id": "ObjectId",
  "collection": "movies | reviews",
  "document_id": "string",
  "action": "deduplicated | normalized | purged | orphan_deleted | llm_imputed",
  "field": "rating | year | genres | ...",
  "before": "any",
  "after": "any",
  "reason": "string (justificación determinística o del LLM)",
  "source": "string (opcional, ej. clean-agent)",
  "model": "string | null (opcional, modelo LLM utilizado si aplica)",
  "timestamp": "ISODate"
}

## Estado global del sistema (system_status)
{
  "_id": "global",
  "state": "CLEANING | INDEXING | READY",
  "cleaned": false,
  "recommender_ready": false,
  "updated_at": "ISODate"
}

## Servidor MCP compartido (MCP/)

### Propósito
`MCP/` implementa el servidor Model Context Protocol (`FastMCP`) compartido para agentes LLM y procesos de curación/traducción (`clean-agent`, `translate-agent`). Actúa como interfaz tipada, acotada en tokens e idempotente sobre las colecciones `movies`, `reviews`, `audit_summary`, `audit_logs` y `system_status` de MongoDB.

### Estructura interna
- `MCP/requirements.txt`: dependencias propias (`mcp`, `pydantic`, `pymongo`, `python-dotenv`).
- `MCP/app/config.py`: carga estricta de `MONGO_URI` y `MONGO_DB` desde variables de entorno y parámetros de transporte/límites MCP (`MCP_TRANSPORT`, `MCP_HOST`, `MCP_PORT`, `MCP_DEFAULT_LIMIT`, `MCP_MAX_LIMIT`, `MCP_MAX_TEXT_CHARS`).
- `MCP/app/database.py`: conexión singleton a MongoDB y validación de `ObjectId`.
- `MCP/app/serializers.py`: serialización de `ObjectId`, `ISODate`, `NaN`/`Infinity` -> `null`, y truncado acotado de textos largos.
- `MCP/app/tools.py`: registro de tools MCP tipadas con validación Pydantic e idempotencia.
- `MCP/app/main.py`: instancia de `FastMCP` y punto de entrada (`python -m app.main`).
- `MCP/tests/`: pruebas unitarias de configuración, serializadores, idempotencia y resguardos.

### Tools expuestas
- **Consulta acotada (películas, reseñas y estado):**
  - `get_movie_context`: devuelve contexto mínimo de una película (`_id`, `title`, `year`, `runtime`, `genres`, `languages`, `rated`, `plot` truncado y `fullplot` opcional).
  - `search_movies_compact`: búsqueda paginada determinística (`title` asc, `_id` asc) con filtro opcional por texto, género, año o campos faltantes.
  - `get_movie_reviews_compact`: reseñas compactas de una película (`date` desc, `_id` desc), sin exponer `user_email`.
  - `get_reviews_for_rating_imputation`: obtiene reseñas con `rating: null` y comentario útil en inglés (opcional `english_only`), acompañadas del contexto mínimo de la película (`title`, `genres`, `plot`).
  - `get_duplicate_vote_candidates`: detecta votos duplicados `(movie_id, user_id)` excluyendo explícitamente `usr_0000`.
  - `get_system_status`: lectura de `system_status` (`_id: "global"`).
- **Actualización segura e idempotente:**
  - `update_movie_curated_fields`: actualiza únicamente campos curados permitidos en `movies` (con merge seguro de `imdb`), evitando escrituras y logs si los valores no cambiaron.
  - `update_review_curated_fields`: actualiza únicamente `rating` (entero estricto `1..5`), `comment`, `date` y `rating_imputed_by_llm`, sin permitir modificar `user_id` ni `movie_id`, registrando auditoría automáticamente cuando hay cambios reales.
- **Auditoría (`/audit`):**
  - `record_audit_event`: registra eventos en `audit_logs` con `before`, `after`, `reason`, `source`, `model` e `idempotency_key` opcional.
  - `query_audit_logs`: consulta paginada y determinística (`timestamp` desc, `_id` desc) con filtros por colección, acción, campo, documento, fuente o modelo.
  - `get_audit_summary` / `update_audit_summary`: consulta y actualización/incremento atómico de las métricas agregadas en `audit_summary` (`_id: "latest"`).
- **Traducción y caché (`translate-agent`):**
  - `get_movie_translation_bundle`: obtiene sinopsis completas (`plot`, `fullplot`, sin truncar) y hasta `review_limit` reseñas con comentario no vacío (`date` desc, `_id` desc) junto con las traducciones cacheadas en `translations.<lang>`.
  - `save_movie_translations`: persiste traducciones cacheadas en `movies` (`translations.<lang>.plot` y/o `translations.<lang>.fullplot`) y en `reviews` (`translations.<lang>`), validando formato de idioma ISO corto (`^[a-z]{2}(-[a-z]{2})?$`) y pertenencia de cada reseña a `movie_id`.

### Cómo levantarlo y consumirlo
- **Ejecución local (Streamable HTTP para microservicios):**
  ```bash
  cd MCP
  pip install -r requirements.txt
  python -m app.main
  ```
  Con `MCP_TRANSPORT=streamable-http`, el servidor expone el endpoint MCP en `http://<MCP_HOST>:<MCP_PORT>/mcp` (por defecto puerto `8006`).
- **Ejecución por `stdio` (clientes locales / CLI / IDE):**
  Definir `MCP_TRANSPORT=stdio` y ejecutar `python -m app.main` desde `MCP/`.
- **Consumo desde microservicios Python:**
  Usar el cliente oficial `mcp.client.streamable_http.streamablehttp_client` junto con `mcp.ClientSession` apuntando a la URL del servidor MCP configurada por variable de entorno (ej. `MCP_SERVER_URL`).

### Convenciones para otros microservicios y agentes
- **Contexto acotado:** los agentes deben consumir las proyecciones compactas y respetar los límites de página (`MCP_MAX_LIMIT`) y texto (`MCP_MAX_TEXT_CHARS`); nunca solicitar documentos completos innecesarios al LLM.
- **Protección de visitantes anónimos (`usr_0000`):** las reseñas con `user_id == "usr_0000"` (`anonymous`) representan visitantes anónimos válidos independientes. Ningún agente ni tool puede eliminarlas por ser anónimas ni fusionarlas como duplicados de un único usuario.
- **Idempotencia y trazabilidad:** toda corrección aplicada por agentes debe ser idempotente y registrar `reason`, `source` y `model` (cuando intervenga un LLM) en `audit_logs`.
- **Propiedad de escritura:** `clean-agent` invoca las tools de mutación curada y auditoría; `translate-agent` invoca tools de consulta y únicamente `save_movie_translations` para escribir en el caché `translations.<lang>`, sin alterar campos curados ni registros de auditoría.