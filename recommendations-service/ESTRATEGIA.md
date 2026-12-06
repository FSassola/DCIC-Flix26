# Estrategia del Motor de Recomendaciones (`recommendations-service`)

Este documento detalla el diseño algorítmico, las decisiones de arquitectura y las optimizaciones de memoria y latencia implementadas en `recommendations-service`.

## 1. Objetivos y restricciones clave

- **Cobertura de todos los perfiles de usuario**: desde usuarios sin historial (*cold start*) hasta usuarios con historial extenso, contemplando tanto valoraciones positivas como negativas.
- **Respuesta inmediata en consultas HTTP (< 100 ms)**: queda prohibido entrenar modelos o calcular similitudes contra todo el catálogo durante un request HTTP. Todo el cómputo pesado se realiza en una fase de precomputación en RAM.
- **Uso acotado de memoria**: se evita construir la matriz densa $N \times N$ de similitud entre películas.
- **Actualización incremental en vivo**: los nuevos votos recibidos vía `review.persisted` se reflejan inmediatamente en las recomendaciones del usuario sin reentrenar todo el catálogo.
- **Lectura defensiva desde MongoDB**: antes de indexar se normalizan en memoria `genres`, `cast` y `directors` (soportando `string`, `list` o `null`), se tratan `imdb.rating` e `imdb.votes` inválidos/nulos como `0`, y se descartan reseñas sin rating numérico válido en $[1, 5]$ o con `movie_id` inexistente.

---

## 2. Arquitectura en tres componentes precomputados en RAM

Al recibir el evento `data.cleaned` (o al arrancar si `system_status.cleaned == true`), el servicio construye un snapshot inmutable en RAM (`_IndexState`) compuesto por tres capas complementarias:

### A. Recomendador simple por popularidad ponderada (*Cold Start*)
Para usuarios sin reseñas válidas registradas ($n_u = 0$), el motor devuelve películas ordenadas mediante el **Weighted Rating de IMDb** (promedio bayesiano):

$$WR_i = \frac{v_i}{v_i + m} \cdot R_i + \frac{m}{v_i + m} \cdot C$$

Donde:
- $R_i$ es `imdb.rating` de la película $i$.
- $v_i$ es `imdb.votes` de la película $i$.
- $C$ es el promedio global de `imdb.rating` entre las películas con votos y puntaje válidos.
- $m$ es el percentil 70 de `imdb.votes` (umbral mínimo de votos para que el puntaje de una película domine sobre la media global).
- Las películas con $v_i = 0$ reciben $WR_i = 0$ para evitar que títulos sin votos superen a películas votadas con puntaje levemente inferior a $C$.

El ranking (`popular_indices`) y los puntajes normalizados en $[0, 1]$ (`popularity_scores`) quedan preordenados en RAM con desempate determinístico por votos descendentes y `_id` ascendente.

### B. Similitud basada en contenido (TF-IDF + `NearestNeighbors` en lotes)
Para cada película se construye un documento textual ponderado combinando sus metadatos:
- **Géneros** (normalizados a tokens compuestos tipo `sci_fi`, repetidos 3x).
- **Directores** (tokens normalizados tipo `christopher_nolan` para evitar falsas coincidencias por nombre de pila, repetidos 2x).
- **Elenco principal** (top 5 actores normalizados, 1x).
- **Título y sinopsis** (`plot`, con fallback a `fullplot`).

Sobre este corpus se ajusta un `TfidfVectorizer` disperso (`max_features=15000`, `sublinear_tf=True`, `float32`). Luego se entrena `NearestNeighbors(metric="cosine", algorithm="brute")` y se consulta en **lotes de 512 películas** (`NEIGHBOR_BATCH_SIZE = 512`), descartando la propia película y almacenando únicamente el **Top 20** de vecinos más similares por película en dos arreglos compactos de NumPy:
- `top_k_indices` (`int32`, forma $N \times 20$)
- `top_k_sims` (`float32`, forma $N \times 20$)

Para un catálogo de 25.000 películas esto consume apenas ~4 MB de RAM en lugar de varios gigabytes de una matriz densa $N \times N$, y permite responder `GET /recommendations/movie/{movie_id}` en $O(1)$ (< 1 ms).

### C. Filtrado colaborativo (`TruncatedSVD` + *Online Fold-In*)
A partir de las reseñas válidas se construye una matriz dispersa usuario-película `csr_matrix` con ratings centrados en 3.0 ($r_{u,m} - 3.0$):
- Ratings 4 y 5 aportan señal positiva ($+1, +2$).
- Rating 3 es neutro ($0$).
- Ratings 1 y 2 aportan señal negativa ($-2, -1$).

Se factoriza dicha matriz mediante `TruncatedSVD` (hasta 32 factores latentes) y se guarda únicamente la matriz de factores latentes de ítems $V \in \mathbb{R}^{N \times k}$ (`float32`).

Durante una consulta de usuario, no se consulta una matriz precalculada estática de usuarios sino que se realiza **proyección en línea (*fold-in*)**:

$$u_{\text{latent}} = \sum_{m \in \text{historial}(u)} (r_{u,m} - 3.0) \cdot V_m$$

$$\text{collab\_scores} = V \cdot u_{\text{latent}}$$

Esta técnica tiene dos ventajas decisivas:
1. Un producto matriz-vector de $25.000 \times 32$ en `float32` tarda menos de 1 ms.
2. Cuando llega un evento `review.persisted` por RabbitMQ, basta actualizar el diccionario en memoria `user_ratings[user_id][movie_idx] = rating` para que el siguiente request refleje el nuevo voto inmediatamente, sin reentrenar `TruncatedSVD` ni el índice de contenido.

---

## 3. Combinación híbrida adaptativa para usuarios

En `GET /recommendations/user/{user_id}`:

1. **Sin historial ($n_u = 0$)**: devuelve directamente el Top-`limit` de `popular_indices` (recomendador simple).
2. **Con historial ($n_u \ge 1$)**:
   - **Score de contenido**: agrega en $O(n_u \cdot 20)$ los vecinos precomputados (`top_k_indices`, `top_k_sims`) de cada película reseñada por el usuario, ponderados por $(r - 3.0)$ (y $+0.15$ para reseñas neutras de 3 estrellas para conservar afinidad temática). Las reseñas negativas ($1$ o $2$) penalizan películas similares a las que no le gustaron.
   - **Score colaborativo**: se calcula mediante *fold-in* sobre $V$.
   - **Peso adaptativo según cantidad de reseñas ($n_u$)**:

     $$w_{\text{collab}}(n_u) = 0.65 \cdot \frac{n_u - 1}{(n_u - 1) + 5}, \qquad w_{\text{content}}(n_u) = 1 - w_{\text{collab}}(n_u)$$

     | Cantidad de reseñas ($n_u$) | Peso Contenido ($w_{\text{content}}$) | Peso Colaborativo ($w_{\text{collab}}$) |
     | :--- | :---: | :---: |
     | 1 reseña | 100% | 0% (contenido puro) |
     | 2 reseñas | 89% | 11% |
     | 5 reseñas | 71% | 29% |
     | 10 reseñas | 58% | 42% |
     | 20 reseñas | 49% | 51% |
     | 50 reseñas | 41% | 59% |

   - Ambos vectores se normalizan dividiendo por su máximo valor absoluto antes de combinarse, y se suma un desempate suave de popularidad (`0.05 * popularity_scores`) que garantiza recomendaciones de calidad incluso si el usuario solo dejó reseñas negativas.
   - Se excluyen todas las películas ya reseñadas por el usuario (`-inf`) y se extrae el Top-`limit` en $O(N)$ con `np.argpartition`, ordenando únicamente los candidatos seleccionados de forma determinística.

---

## 4. Ciclo de vida y sincronización

- **Arranque**: inicia el consumidor de RabbitMQ (`system.events`, cola durable `recommendations.events` suscripta a `data.cleaned` y `review.persisted`) y verifica en un hilo en segundo plano si `system_status.cleaned == true`.
- **Indexación**: al construir el índice completo, actualiza `system_status` a `state = "READY"` y `recommender_ready = true`, y publica `recommender.ready` en `system.events`.
- **Disponibilidad**: mientras el índice no esté construido, `/health` responde `{"status": "ok", "ready": false}` y los endpoints de recomendación devuelven HTTP `503`. Una vez listo, las actualizaciones por `data.cleaned` construyen el nuevo estado completo antes de reemplazar la referencia en memoria de forma atómica, evitando bloqueos o lecturas inconsistentes.
