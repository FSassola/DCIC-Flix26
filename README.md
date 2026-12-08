# DCIC-Flix26

Plataforma de catálogo, reseñas y recomendaciones de películas basada en microservicios (FastAPI, MongoDB, RabbitMQ, GraphQL y React).

> **Importante:** Toda la arquitectura, reglas de trabajo, esquemas de MongoDB y convenciones de API están documentadas en 'AGENTS.md', leerlo antes de tocar o generar cualquier servicio.

---

## Estado actual del proyecto

### Listo y probado
- **Infraestructura base (`compose.yaml`):** MongoDB (con carga automática del dataset en `./dataset`), RabbitMQ y redes aisladas (`frontend_net` y `backend_net`).
- **Configuración:** `.env.example` con las variables estándar del proyecto y `AGENTS.md` como guía de contratos.
- **`api-gateway` (puerto `8000`):** Puente único entre frontend y microservicios backend. Cuenta con interfaz GraphiQL para realizar queries a los microservicios de lectura. (`GET /graphql` `GET /health`).
- **`catalog-service` (puerto `8001`):** Lectura de películas (`GET /movies`, `GET /movies/{movie_id}`, `GET /genres`, `GET /health`).
- **`reviews-service` (puerto `8002`):** Lectura de reseñas y usuarios (`GET /reviews/movie/{movie_id}`, `GET /users`, `GET /health`).
- **`recommendations-service` (puerto `8003`):** Motor de recomendaciones con enfoque simple para usuarios nuevos e hibrido para usuarios con historial de vistas o reseñas (`GET /recommendations/movie/{movie_id}`, `GET /users/{user_id}`, `GET /health`).
- **`reviews-worker` (worker en segundo plano, sin puerto HTTP):** Consumidor asíncrono de la cola durable `user.reviews` en RabbitMQ (`pika` + `pymongo`). Valida `movie_id` (`ObjectId` válido), `user_id`, `rating` entero de `1` a `5` y `comment` opcional; realiza upsert idempotente en `reviews` por `(movie_id, user_id)` con `rating_imputed_by_llm: false` y fecha UTC; confirma con `basic_ack` tras persistir y publicar `review.persisted` en `system.events`, o descarta payloads inválidos con `requeue=False`.
- **`frontend` (puerto `5173`):** Interfaz web desarrollada en React + Vite + Tailwind CSS conectada al `api-gateway` vía GraphQL para explorar el catálogo de películas, visualizar recomendaciones, consultar reseñas y enviar nuevas calificaciones.


### Próximos pasos (en orden)
4. `clean-agent` (puerto `8004`) — saneamiento del dataset y logs de auditoría (`/audit`).
6. `translate-agent` (`8005`).

---

## Cómo levantar lo que está hecho (en local)

### 1. Variables de entorno
Copiar `.env.example` como `.env` en la raíz del proyecto.
- Ingresar una clave propia tanto para MONGO_PASS como para RABBITMQ_PASS.


### 2. Levantar MongoDB y RabbitMQ
docker compose up -d

> **IMPORTANTE** Detener el servicio de Mongo en windows services.

### 3. Correr Microservicios actuales
#### Api Gateway (http://localhost:8000/docs)
python -m uvicorn app.main:app --app-dir api-gateway --host 0.0.0.0 --port 8000 --reload

#### Catalog Service (http://localhost:8001/docs)
python -m uvicorn app.main:app --app-dir catalog-service --host 0.0.0.0 --port 8001 --reload

#### Reviews Service (http://localhost:8002/docs)
python -m uvicorn app.main:app --app-dir reviews-service --host 0.0.0.0 --port 8002 --reload

#### Recommendations Service (http://localhost:8003/docs)
python -m uvicorn app.main:app --app-dir recommendations-service --host 0.0.0.0 --port 8003 --reload

#### Reviews Worker (consumidor RabbitMQ en segundo plano)
python -m app.main

*(OPCIONAL -> Ejecutar desde la carpeta `reviews-worker` con el entorno virtual `.venv` activo y las variables `MONGO_URI`, `MONGO_DB` y `RABBITMQ_URL` apuntando a `localhost`.)*

#### Frontend (http://localhost:5173)
npm --prefix frontend install
npm --prefix frontend run dev