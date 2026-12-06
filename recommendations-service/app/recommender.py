from dataclasses import dataclass
import logging
import math
import re
import threading
from typing import Any

import numpy as np
from scipy.sparse import csr_matrix
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.neighbors import NearestNeighbors

from app.serializers import normalize_string_list, safe_float, safe_int, serialize_movie

logger = logging.getLogger(__name__)

TOP_K_NEIGHBORS = 20
NEIGHBOR_BATCH_SIZE = 512
MAX_TFIDF_FEATURES = 15000
SVD_MAX_COMPONENTS = 32
COLLAB_MAX_WEIGHT = 0.65
COLLAB_RAMP_TAU = 5.0
POPULARITY_TIEBREAK_WEIGHT = 0.05

_TOKEN_CLEAN_RE = re.compile(r"[^a-z0-9]+")


def _slug_tokens(values: list[str], max_items: int | None = None) -> list[str]:
    items = values[:max_items] if max_items is not None else values
    tokens: list[str] = []
    for item in items:
        slug = _TOKEN_CLEAN_RE.sub("_", item.lower()).strip("_")
        if slug:
            tokens.append(slug)
    return tokens


def _parse_valid_rating(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(parsed) or math.isinf(parsed):
        return None
    if parsed < 1.0 or parsed > 5.0:
        return None
    return parsed


@dataclass
class _IndexState:
    movies: list[dict[str, Any]]
    movie_id_to_idx: dict[str, int]
    popular_indices: np.ndarray
    popularity_scores: np.ndarray
    top_k_indices: np.ndarray
    top_k_sims: np.ndarray
    item_factors: np.ndarray | None
    user_ratings: dict[str, dict[int, float]]


class RecommendationEngine:
    def __init__(self) -> None:
        self._state: _IndexState | None = None
        self._build_lock = threading.Lock()
        self._reviews_lock = threading.RLock()

    @property
    def is_ready(self) -> bool:
        return self._state is not None

    def build_index(
        self,
        raw_movies: list[dict[str, Any]],
        raw_reviews: list[dict[str, Any]],
    ) -> None:
        with self._build_lock:
            state = self._compute_index_state(raw_movies, raw_reviews)
            self._state = state
            logger.info(
                "Recommendation index ready: %d movies, %d users with valid reviews, svd=%s",
                len(state.movies),
                len(state.user_ratings),
                state.item_factors is not None,
            )

    def _compute_index_state(
        self,
        raw_movies: list[dict[str, Any]],
        raw_reviews: list[dict[str, Any]],
    ) -> _IndexState:
        serialized_movies: list[dict[str, Any]] = []
        movie_id_to_idx: dict[str, int] = {}
        corpus: list[str] = []
        imdb_ratings: list[float] = []
        imdb_votes: list[int] = []

        for doc in raw_movies:
            raw_id = doc.get("_id")
            if raw_id is None:
                continue
            movie_id = str(raw_id)
            if movie_id in movie_id_to_idx:
                continue

            movie_idx = len(serialized_movies)
            movie_id_to_idx[movie_id] = movie_idx

            serialized = serialize_movie(doc)
            serialized_movies.append(serialized)

            genres = normalize_string_list(doc.get("genres"))
            cast = normalize_string_list(doc.get("cast"))
            directors = normalize_string_list(doc.get("directors"))

            imdb = doc.get("imdb") if isinstance(doc.get("imdb"), dict) else {}
            rating = max(0.0, safe_float(imdb.get("rating"), 0.0))
            votes = max(0, safe_int(imdb.get("votes"), 0))
            imdb_ratings.append(rating)
            imdb_votes.append(votes)

            corpus.append(self._build_content_document(doc, genres, directors, cast))

        n_movies = len(serialized_movies)
        popular_indices, popularity_scores = self._compute_popularity(
            serialized_movies, imdb_ratings, imdb_votes
        )
        top_k_indices, top_k_sims = self._compute_content_neighbors(corpus, n_movies)
        user_ratings = self._collect_valid_reviews(raw_reviews, movie_id_to_idx)
        item_factors = self._compute_collaborative_factors(user_ratings, n_movies)

        return _IndexState(
            movies=serialized_movies,
            movie_id_to_idx=movie_id_to_idx,
            popular_indices=popular_indices,
            popularity_scores=popularity_scores,
            top_k_indices=top_k_indices,
            top_k_sims=top_k_sims,
            item_factors=item_factors,
            user_ratings=user_ratings,
        )

    @staticmethod
    def _build_content_document(
        doc: dict[str, Any],
        genres: list[str],
        directors: list[str],
        cast: list[str],
    ) -> str:
        genre_tokens = _slug_tokens(genres)
        director_tokens = _slug_tokens(directors)
        cast_tokens = _slug_tokens(cast, max_items=5)

        title = str(doc.get("title") or "").strip()
        plot = str(doc.get("plot") or doc.get("fullplot") or "").strip()

        parts = (
            genre_tokens * 3
            + director_tokens * 2
            + cast_tokens
            + ([title] if title else [])
            + ([plot] if plot else [])
        )
        return " ".join(parts)

    @staticmethod
    def _compute_popularity(
        movies: list[dict[str, Any]],
        imdb_ratings: list[float],
        imdb_votes: list[int],
    ) -> tuple[np.ndarray, np.ndarray]:
        n_movies = len(movies)
        if n_movies == 0:
            return np.empty(0, dtype=np.int32), np.empty(0, dtype=np.float32)

        ratings_arr = np.asarray(imdb_ratings, dtype=np.float64)
        votes_arr = np.asarray(imdb_votes, dtype=np.float64)

        valid_mask = (votes_arr > 0) & (ratings_arr > 0)
        if np.any(valid_mask):
            c_mean = float(np.mean(ratings_arr[valid_mask]))
            m_threshold = max(1.0, float(np.percentile(votes_arr[valid_mask], 70)))
            wr = np.where(
                votes_arr > 0,
                (votes_arr / (votes_arr + m_threshold)) * ratings_arr
                + (m_threshold / (votes_arr + m_threshold)) * c_mean,
                0.0,
            )
        else:
            wr = np.zeros(n_movies, dtype=np.float64)

        order = sorted(
            range(n_movies),
            key=lambda i: (-wr[i], -votes_arr[i], movies[i]["_id"]),
        )
        popular_indices = np.asarray(order, dtype=np.int32)

        max_wr = float(np.max(wr))
        if max_wr > 0.0:
            popularity_scores = (wr / max_wr).astype(np.float32)
        else:
            popularity_scores = np.zeros(n_movies, dtype=np.float32)

        return popular_indices, popularity_scores

    @staticmethod
    def _compute_content_neighbors(
        corpus: list[str],
        n_movies: int,
    ) -> tuple[np.ndarray, np.ndarray]:
        if n_movies <= 1:
            return (
                np.empty((n_movies, 0), dtype=np.int32),
                np.empty((n_movies, 0), dtype=np.float32),
            )

        k = min(TOP_K_NEIGHBORS, n_movies - 1)
        top_k_indices = np.full((n_movies, k), -1, dtype=np.int32)
        top_k_sims = np.zeros((n_movies, k), dtype=np.float32)

        try:
            vectorizer = TfidfVectorizer(
                max_features=MAX_TFIDF_FEATURES,
                stop_words="english",
                sublinear_tf=True,
                dtype=np.float32,
            )
            tfidf_matrix = vectorizer.fit_transform(corpus)
        except ValueError:
            try:
                vectorizer = TfidfVectorizer(
                    max_features=MAX_TFIDF_FEATURES,
                    sublinear_tf=True,
                    dtype=np.float32,
                )
                tfidf_matrix = vectorizer.fit_transform(corpus)
            except ValueError:
                return top_k_indices, top_k_sims

        if tfidf_matrix.shape[1] == 0:
            return top_k_indices, top_k_sims

        nn = NearestNeighbors(
            n_neighbors=min(k + 1, n_movies),
            metric="cosine",
            algorithm="brute",
            n_jobs=-1,
        )
        nn.fit(tfidf_matrix)

        for start in range(0, n_movies, NEIGHBOR_BATCH_SIZE):
            end = min(start + NEIGHBOR_BATCH_SIZE, n_movies)
            distances, indices = nn.kneighbors(tfidf_matrix[start:end])

            for offset in range(end - start):
                movie_idx = start + offset
                row_indices = indices[offset]
                row_distances = distances[offset]

                pos = 0
                for nbr_idx, dist in zip(row_indices, row_distances):
                    if nbr_idx == movie_idx:
                        continue
                    sim = 1.0 - float(dist)
                    if math.isnan(sim) or math.isinf(sim):
                        sim = 0.0
                    top_k_indices[movie_idx, pos] = int(nbr_idx)
                    top_k_sims[movie_idx, pos] = max(0.0, min(1.0, sim))
                    pos += 1
                    if pos == k:
                        break

        return top_k_indices, top_k_sims

    @staticmethod
    def _collect_valid_reviews(
        raw_reviews: list[dict[str, Any]],
        movie_id_to_idx: dict[str, int],
    ) -> dict[str, dict[int, float]]:
        user_ratings: dict[str, dict[int, float]] = {}

        for rev in raw_reviews:
            raw_user = rev.get("user_id")
            if raw_user is None:
                continue
            user_id = str(raw_user).strip()
            if not user_id:
                continue

            raw_movie = rev.get("movie_id")
            if raw_movie is None:
                continue
            movie_idx = movie_id_to_idx.get(str(raw_movie))
            if movie_idx is None:
                continue

            rating = _parse_valid_rating(rev.get("rating"))
            if rating is None:
                continue

            user_map = user_ratings.setdefault(user_id, {})
            user_map[movie_idx] = rating

        return user_ratings

    @staticmethod
    def _compute_collaborative_factors(
        user_ratings: dict[str, dict[int, float]],
        n_movies: int,
    ) -> np.ndarray | None:
        n_users = len(user_ratings)
        if n_users < 2 or n_movies < 2:
            return None

        rows: list[int] = []
        cols: list[int] = []
        data: list[float] = []

        for user_idx, ratings in enumerate(user_ratings.values()):
            for movie_idx, rating in ratings.items():
                centered = rating - 3.0
                if centered != 0.0:
                    rows.append(user_idx)
                    cols.append(movie_idx)
                    data.append(centered)

        if not data:
            return None

        interaction_matrix = csr_matrix(
            (
                np.asarray(data, dtype=np.float32),
                (np.asarray(rows, dtype=np.int32), np.asarray(cols, dtype=np.int32)),
            ),
            shape=(n_users, n_movies),
            dtype=np.float32,
        )

        n_components = min(SVD_MAX_COMPONENTS, n_users - 1, n_movies - 1)
        if n_components < 1:
            return None

        svd = TruncatedSVD(n_components=n_components, random_state=42)
        svd.fit(interaction_matrix)
        return svd.components_.T.astype(np.float32, copy=False)

    def update_user_review(self, user_id: str, movie_id: str, rating: Any) -> bool:
        state = self._state
        if state is None:
            return False

        clean_user = str(user_id).strip() if user_id is not None else ""
        if not clean_user:
            return False

        movie_idx = state.movie_id_to_idx.get(str(movie_id))
        if movie_idx is None:
            return False

        parsed_rating = _parse_valid_rating(rating)
        if parsed_rating is None:
            return False

        with self._reviews_lock:
            user_map = state.user_ratings.setdefault(clean_user, {})
            user_map[movie_idx] = parsed_rating

        return True

    def recommend_for_movie(
        self,
        movie_id: str,
        limit: int = 10,
    ) -> list[dict[str, Any]] | None:
        state = self._state
        if state is None:
            raise RuntimeError("Index not ready")

        movie_idx = state.movie_id_to_idx.get(movie_id)
        if movie_idx is None:
            return None

        if state.top_k_indices.shape[1] == 0:
            return []

        neighbors = state.top_k_indices[movie_idx][:limit]
        return [state.movies[int(idx)] for idx in neighbors if idx >= 0]

    def recommend_for_user(
        self,
        user_id: str,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        state = self._state
        if state is None:
            raise RuntimeError("Index not ready")

        n_movies = len(state.movies)
        if n_movies == 0:
            return []

        with self._reviews_lock:
            raw_history = state.user_ratings.get(user_id)
            history = dict(raw_history) if raw_history else {}

        n_rated = len(history)
        if n_rated == 0:
            top_indices = state.popular_indices[:limit]
            return [state.movies[int(idx)] for idx in top_indices]

        content_scores = np.zeros(n_movies, dtype=np.float32)
        has_neighbors = state.top_k_indices.shape[1] > 0

        if has_neighbors:
            for movie_idx, rating in history.items():
                weight = (rating - 3.0) if rating != 3.0 else 0.15
                nbrs = state.top_k_indices[movie_idx]
                sims = state.top_k_sims[movie_idx]
                valid = nbrs >= 0
                np.add.at(content_scores, nbrs[valid], weight * sims[valid])

        max_content = float(np.max(np.abs(content_scores)))
        if max_content > 0.0:
            content_scores /= max_content

        collab_weight = 0.0
        if state.item_factors is not None and n_rated > 1:
            collab_weight = COLLAB_MAX_WEIGHT * (
                (n_rated - 1.0) / ((n_rated - 1.0) + COLLAB_RAMP_TAU)
            )

        content_weight = 1.0 - collab_weight
        final_scores = (
            content_weight * content_scores
            + POPULARITY_TIEBREAK_WEIGHT * state.popularity_scores
        )

        if collab_weight > 0.0 and state.item_factors is not None:
            rated_indices = np.fromiter(history.keys(), dtype=np.int32, count=n_rated)
            centered_weights = np.fromiter(
                (r - 3.0 for r in history.values()), dtype=np.float32, count=n_rated
            )
            if np.any(centered_weights != 0.0):
                user_latent = centered_weights @ state.item_factors[rated_indices]
                collab_scores = state.item_factors @ user_latent
                max_collab = float(np.max(np.abs(collab_scores)))
                if max_collab > 0.0:
                    collab_scores /= max_collab
                final_scores += collab_weight * collab_scores

        seen_indices = np.fromiter(history.keys(), dtype=np.int32, count=n_rated)
        final_scores[seen_indices] = -np.inf

        available = n_movies - n_rated
        if available <= 0:
            return []

        k = min(limit, available)
        if k < n_movies:
            candidate_idx = np.argpartition(final_scores, -k)[-k:]
        else:
            candidate_idx = np.arange(n_movies, dtype=np.int32)

        ordered = sorted(
            (int(i) for i in candidate_idx if np.isfinite(final_scores[i])),
            key=lambda i: (-float(final_scores[i]), i),
        )
        return [state.movies[i] for i in ordered[:k]]


engine = RecommendationEngine()
