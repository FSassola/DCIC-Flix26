# DCIC-Flix26

Plataforma de catálogo, reseñas y recomendaciones de películas basada en microservicios (FastAPI, MongoDB, RabbitMQ, GraphQL y React).

> **Importante:** Toda la arquitectura, reglas de trabajo, esquemas de MongoDB y convenciones de API están documentadas en 'AGENTS.md', leerlo antes de tocar o generar cualquier servicio.

---

## Estado actual del proyecto

### Listo y probado
- **Infraestructura base (`compose.yaml`):** MongoDB (con carga automática del dataset en `./dataset`), RabbitMQ y redes aisladas (`frontend_net` y `backend_net`).
- **Configuración:** `.env.example` con las variables estándar del proyecto y `AGENTS.md` como guía de contratos.
- **`api-gateway` (puerto `8000`):** Puente único entre frontend y microservicios backend. Cuenta con interfaz GraphiQL para realizar queries a los microservicios de lectura. (`GET /graphql`, `GET /health`).
- **`catalog-service` (puerto `8001`):** Lectura de películas (`GET /movies`, `GET /movies/{movie_id}`, `GET /genres`, `GET /health`).
- **`reviews-service` (puerto `8002`):** Lectura de reseñas y usuarios (`GET /reviews/movie/{movie_id}`, `GET /users`, `GET /health`).
- **`recommendations-service` (puerto `8003`):** Motor de recomendaciones con enfoque simple para usuarios nuevos e hibrido para usuarios con historial de vistas o reseñas (`GET /recommendations/movie/{movie_id}`, `GET /users/{user_id}`, `GET /health`).


### Próximos pasos (en orden)
3. `reviews-worker` — consumidor de votos/reseñas desde RabbitMQ hacia MongoDB.
4. `clean-agent` (puerto `8004`) — saneamiento del dataset y logs de auditoría (`/audit`).
5. `frontend` — interfaz en React + Vite + Tailwind.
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
