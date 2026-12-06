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
6. clean-agent.
7. api-gateway.
8. Frontend.
9. translate-agent.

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
- `movies`: escribe solo `clean-agent` (durante el saneamiento). Resto de los servicios: solo lectura.
- `reviews`: escriben `clean-agent` (saneamiento inicial) y `reviews-worker` (nuevos votos/reseñas). `reviews-service` y `recommendations-service`: solo lectura.
- `audit_summary` y `audit_logs`: escribe solo `clean-agent`.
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

- Base de datos (`catalog-service`, `reviews-service`, `recommendations-service`, `reviews-worker`, `clean-agent`):
  - `MONGO_URI`
  - `MONGO_DB`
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
  "imdb": { "rating": "float | null", "votes": "int | null", "id": "int | null" }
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
  "rating_imputed_by_llm": false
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