# DCIC-Flix26

Plataforma de catálogo, reseñas y recomendaciones de películas basada en microservicios (FastAPI, MongoDB, RabbitMQ, GraphQL y React).

> **Importante:** Toda la arquitectura, reglas de trabajo, esquemas de MongoDB y convenciones de API están documentadas en 'AGENTS.md', leerlo antes de tocar o generar cualquier servicio.

---

## Estado actual del proyecto

### Listo y probado
- **Infraestructura base (`docker-compose.yml`):** MongoDB (con carga automática del dataset en `./dataset`), RabbitMQ y redes aisladas (`frontend_net` y `backend_net`).
- **Configuración:** `.env.example` con las variables estándar del proyecto y `AGENTS.md` como guía de contratos.
- **`catalog-service` (puerto `8001`):** Lectura de películas (`GET /movies`, `GET /movies/{movie_id}`, `GET /genres`, `GET /health`).
- **`reviews-service` (puerto `8002`):** Lectura de reseñas y usuarios (`GET /reviews/movie/{movie_id}`, `GET /users`, `GET /health`).

### Próximos pasos (en orden)
1. `recommendations-service` (puerto `8003`) — motor de recomendaciones precomputado en RAM + eventos RabbitMQ.
2. `reviews-worker` — consumidor de votos/reseñas desde RabbitMQ hacia MongoDB.
3. `clean-agent` (puerto `8004`) — saneamiento del dataset y logs de auditoría (`/audit`).
4. `api-gateway` (puerto `8000`) — capa GraphQL y orquestación.
5. `frontend` — interfaz en React + Vite + Tailwind.
6. *(Opcionales / bonus)* `translate-agent` (`8005`) y `chat-agent` (`8006`).
El motor de recomendaciones aun sigue en desarrollo y no se eligio una estrategia definitiva.

---

## Cómo levantar lo que está hecho (en local)

### 1. Variables de entorno
Copiar `.env.example` como `.env` en la raíz del proyecto.  
Para correr los microservicios Python localmente (fuera de Docker), cambiar los hosts de Docker por `localhost` en el `.env`:
- `MONGO_URI=mongodb://localhost:27017`
- `RABBITMQ_URL=amqp://guest:guest@localhost:5672/`


### 2. Levantar MongoDB y RabbitMQ
docker compose up -d

> **IMPORTANTE** Detener el servicio de Mongo en windows services.

### 3. Correr Microservicios actuales
#### Catalog Service (http://localhost:8001/docs)
python -m uvicorn app.main:app --app-dir catalog-service --host 0.0.0.0 --port 8001 --reload

#### Reviews Service (http://localhost:8002/docs)
python -m uvicorn app.main:app --app-dir reviews-service --host 0.0.0.0 --port 8002 --reload