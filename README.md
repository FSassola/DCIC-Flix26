# DCIC-Flix26
## Integrantes de la comisión: Franco Sassola - Micaela Cano

Plataforma de catálogo, reseñas y recomendaciones de películas basada en una arquitectura de microservicios con agentes LLM y un servidor MCP compartido.

El sistema combina React + Tailwind en el frontend, un `api-gateway` GraphQL como único punto de entrada, microservicios REST en Python (FastAPI), MongoDB para persistencia, RabbitMQ para mensajería asíncrona y agentes de IA para saneamiento del dataset y traducción bajo demanda.

---

## Arquitectura y servicios

La red está dividida en `frontend_net` (solo `frontend` y `api-gateway`) y `backend_net` (servicios internos, agentes, MongoDB y RabbitMQ). El frontend se comunica exclusivamente con `api-gateway` vía GraphQL y nunca accede directamente a la base de datos ni al broker.

| Servicio | Responsabilidad | Puerto |
| --- | --- | --- |
| `frontend` | Interfaz web (React + Vite + Tailwind). Catálogo, reseñas, recomendaciones, traducción y vista oculta `/audit`. | `5173` → `80` (expuesto) |
| `api-gateway` | Único punto de entrada GraphQL (FastAPI + Strawberry). Enruta consultas a los microservicios y publica votos en RabbitMQ. | `8000` (expuesto) |
| `catalog-service` | Consulta del catálogo de películas y géneros desde MongoDB. | `8001` (interno) |
| `reviews-service` | Consulta de reseñas y usuarios desde MongoDB. | `8002` (interno) |
| `reviews-worker` | Consumidor asíncrono de la cola `user.reviews` en RabbitMQ; persiste nuevas reseñas y votos en MongoDB. | N/A (worker interno) |
| `recommendations-service` | Motor de recomendaciones en memoria (similitud de catálogo e historial de usuario). | `8003` (interno) |
| `clean-agent` | Agente LLM de saneamiento inicial del dataset, imputación de calificaciones y auditoría (`/audit`). | `8004` (interno) |
| `translate-agent` | Agente LLM de traducción on-demand de sinopsis y reseñas con caché en MongoDB vía MCP. | `8005` (interno) |
| `mcp` | Servidor FastMCP (`streamable-http`) con tools tipadas e idempotentes sobre MongoDB para los agentes. | `8006` (interno) |
| `mongo` | Base de datos MongoDB (`movies`, `reviews`, `audit_summary`, `audit_logs`, `system_status`). | `27017` (interno) |
| `rabbitmq` | Broker de mensajes para eventos del sistema (`system.events`) y cola de reseñas (`user.reviews`). | `5672` (interno) / `15672` (expuesto) |

---

## Guía de desarrollo (`AGENTS.md`)

El repositorio incluye un archivo `AGENTS.md` con las convenciones de arquitectura, límites entre microservicios, contratos de datos y reglas de desarrollo del proyecto.

---

## Flujo de arranque (`CLEANING → INDEXING → READY`)

El ciclo de vida global del sistema se inicializa de forma automática sin pasos manuales:

1. **Importación inicial:** Al levantar el stack con el volumen de MongoDB vacío, `mongo` ejecuta `./dataset` automáticamente para cargar el dataset crudo.
2. **`CLEANING`:** `clean-agent` sanea películas y reseñas (normalización, deduplicación, limpieza de spam/huérfanas e imputación de calificaciones faltantes con LLM), registrando las métricas y el detalle en la auditoría (consultable en `/audit`). Al finalizar, actualiza el estado a `INDEXING` y publica el evento `data.cleaned`.
3. **`INDEXING`:** Al recibir `data.cleaned`, `recommendations-service` precomputa las matrices de recomendación en memoria. Al terminar, pasa el estado a `READY` y publica `recommender.ready`.
4. **`READY`:** El sistema queda operativo en su totalidad.

**Disponibilidad progresiva en el frontend:**
- Mientras el sistema no está en `READY`, se puede explorar el catálogo y leer reseñas previas.
- La **traducción on-demand** (`es`, `pt`, `fr`, `de`, con caché persistido en MongoDB vía `mcp`) se habilita apenas finaliza la limpieza (`data_cleaned`).
- Las **recomendaciones** y la **creación de nuevas reseñas/votos** se habilitan al alcanzar el estado `READY`.
- Si los datos ya fueron limpiados previamente en el volumen `mongo_data` (`system_status.cleaned == true`), en reinicios posteriores `clean-agent` omite la limpieza y las llamadas al LLM.

---

## Estrategia Algorítmica del Sistema de Recomendación

El servicio `recommendations-service` utiliza un **sistema de recomendación híbrido** que combina tres enfoques complementarios para adaptarse a la cantidad de información disponible de cada usuario.

### 1. Filtrado Basado en Contenido (TF-IDF + Vecinos más Cercanos)
Para detectar películas similares entre sí, el motor construye un perfil textual de cada título combinando **géneros** (mayor peso), **directores**, los **5 actores principales**, **título** y **sinopsis**.

Con ese texto se calcula una matriz TF-IDF y se precalculan las **20 películas más cercanas** por similitud coseno para cada título. Esto permite resolver la sección de películas similares de forma instantánea y recomendar por afinidad temática incluso a películas sin reseñas.

### 2. Filtrado Colaborativo (TruncatedSVD)
A partir de las reseñas válidas (descartando el usuario anónimo y puntajes fuera de `1..5`), se arma una matriz usuario-película centrada en `3.0`: puntajes mayores a 3 suman afinidad positiva y menores a 3 restan.

Sobre esa matriz se aplica **TruncatedSVD** para capturar patrones de gusto compartidos entre usuarios. Cuando llega una reseña nueva por RabbitMQ, el perfil del usuario se actualiza en memoria en tiempo real sin necesidad de reentrenar todo el modelo.

### 3. Recomendador Simple
Para usuarios sin historial y para el ranking general (`topMovies`), se usa el **rating ponderado de IMDb**. En lugar de ordenar solo por promedio, pondera el puntaje contra la cantidad de votos del catálogo (usando el percentil 70 como umbral), evitando que películas con muy pocos votos desplacen a títulos con respaldo sólido.

### 4. Combinación Dinámica según el Historial
El motor ajusta automáticamente cuánto pesa cada señal según cuántas reseñas tiene el usuario:

* **0 reseñas:** recomienda 100% por recomendación simple.
* **1 reseña:** recomienda 100% por contenido, evitando ruido colaborativo por falta de datos.
* **2 o más reseñas:** el peso colaborativo crece de forma progresiva hasta un máximo del **65%**, manteniendo siempre al menos un **35%** de contenido para no perder coherencia temática.
* **Desempate y filtrado:** se suma un **5%** de popularidad normalizada para desempatar candidatos equivalentes y se excluyen las películas que el usuario ya calificó.

### 5. Por qué se eligió este enfoque
* **Manejo de usuarios nuevos y antiguos:** funciona tanto para usuarios nuevos de los cuales no se tiene información como para usuarios con reseñas, sin importar la cantidad de estas.
* **Baja latencia:** el índice se construye una vez en memoria al arrancar, logrando respuestas muy rápidas.
* **Actualización en vivo:** cada reseña nueva que llega por RabbitMQ impacta de inmediato en las recomendaciones del usuario sin bloquear el servicio.

---

## Requisitos previos

- **Docker** y **Docker Compose** (Docker Desktop en Windows/macOS o Docker Engine + Compose plugin en Linux).
- Una **API Key** válida del proveedor LLM configurado (por ejemplo, Google AI Studio para Gemini).

---

## Configuración (`.env`)

1. Copiá el archivo de ejemplo en la raíz del proyecto:

   ```bash
   # Linux / macOS
   cp .env.example .env
   ```

   ```powershell
   # Windows (PowerShell)
   Copy-Item .env.example .env
   ```

2. Editá `.env` y completá las variables obligatorias:

   | Grupo | Variables obligatorias | Descripción |
   | --- | --- | --- |
   | **MongoDB** | `MONGO_USER`, `MONGO_PASS`, `MONGO_DB` | Credenciales de administrador y nombre de la base de datos. |
   | **RabbitMQ** | `RABBITMQ_USER`, `RABBITMQ_PASS` | Credenciales del broker y del panel de administración. |
   | **LLM** | `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY` | Proveedor (ej. `gemini`, `openai`), modelo y clave de API para `clean-agent` y `translate-agent`. |

   > Si se configura `LLM_PROVIDER=openai` o `LLM_PROVIDER=openai-compatible`, definir también `LLM_BASE_URL` (ver `.env.example`). El resto de las variables ya cuenta con valores por defecto listos para Docker Compose. Incluye valores conservadores para el plan gratuito (LLM_MAX_ITEMS, LLM_CONCURRENCY, LLM_MAX_RETRIES) que pueden ajustarse según la cuota disponible.

---

## Cómo levantar el proyecto

Un único comando:

```bash
docker compose up --build
```

### URLs de acceso

- **Frontend:** http://localhost:5173
- **Panel de auditoría (ruta oculta directa):** http://localhost:5173/audit
- **API Gateway (GraphQL):** http://localhost:8000/graphql
- **RabbitMQ Management:** http://localhost:15672 (ingresar con `RABBITMQ_USER` y `RABBITMQ_PASS`)
