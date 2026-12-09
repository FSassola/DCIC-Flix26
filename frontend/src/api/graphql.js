/**
 * Cliente GraphQL liviano con fetch nativo para DCIC-Flix.
 * Todas las queries y mutations están centralizadas aquí para facilitar
 * el mantenimiento y ajuste de campos según el esquema Strawberry del API Gateway.
 */

const GRAPHQL_URL = import.meta.env.VITE_API_URL;

class GraphQLRequestError extends Error {
  constructor(message, { errors = [], status = null } = {}) {
    super(message);
    this.name = 'GraphQLRequestError';
    this.errors = errors;
    this.status = status;
  }
}

/**
 * Ejecuta una operación GraphQL contra el API Gateway.
 * @param {string} query - Documento GraphQL (query o mutation).
 * @param {Record<string, unknown>} [variables] - Variables de la operación.
 * @param {{ signal?: AbortSignal, allowPartialData?: boolean }} [options]
 * @returns {Promise<any>}
 */
async function graphqlRequest(query, variables = {}, options = {}) {
  if (!GRAPHQL_URL) {
    throw new GraphQLRequestError('Missing VITE_API_URL environment variable');
  }
  const { signal, allowPartialData = false } = options;

  const response = await fetch(GRAPHQL_URL, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
    },
    body: JSON.stringify({ query, variables }),
    signal,
  });

  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new GraphQLRequestError(`HTTP ${response.status}: invalid JSON response`, {
      status: response.status,
    });
  }

  if (!response.ok) {
    const message =
      payload?.errors?.[0]?.message || `HTTP ${response.status} error from GraphQL gateway`;
    throw new GraphQLRequestError(message, {
      errors: payload?.errors || [],
      status: response.status,
    });
  }

  if (Array.isArray(payload?.errors) && payload.errors.length > 0) {
    if (allowPartialData && payload.data) {
      return payload.data;
    }
    throw new GraphQLRequestError(payload.errors[0].message || 'GraphQL error', {
      errors: payload.errors,
      status: response.status,
    });
  }

  return payload.data;
}

// ============================================================================
// QUERIES
// ============================================================================

/** Estado global del sistema (CLEANING -> INDEXING -> READY) */
const SYSTEM_STATUS_QUERY = /* GraphQL */ `
  query SystemStatus {
    systemStatus {
      state
      ready
      dataCleaned
      recommenderReady
    }
  }
`;

/** Lista alfabética de todos los géneros disponibles en el catálogo */
const GENRES_QUERY = /* GraphQL */ `
  query Genres {
    genres
  }
`;

/** Perfil básico (nombre) de un usuario activo */
const USER_PROFILE_QUERY = /* GraphQL */ `
  query UserProfile($userId: String!) {
    userProfile(userId: $userId) {
      userId
      userName
    }
  }
`;

/** Top películas globales */
const TOP_MOVIES_QUERY = /* GraphQL */ `
  query TopMovies($limit: Int = 10) {
    topMovies(limit: $limit) {
      id
      title
      year
      runtime
      genres
      plot
      poster
      imdb {
        rating
        votes
      }
    }
  }
`;

/** Recomendaciones personalizadas para un usuario */
const RECOMMENDATIONS_FOR_USER_QUERY = /* GraphQL */ `
  query RecommendationsForUser($userId: String!, $limit: Int = 10) {
    recommendationsForUser(userId: $userId, limit: $limit) {
      id
      title
      year
      runtime
      genres
      plot
      poster
      imdb {
        rating
        votes
      }
    }
  }
`;

/**
 * Consulta optimizada en un solo request con alias GraphQL
 * para todas las filas de géneros de la vista Home.
 */
const HOME_GENRE_ROWS_QUERY = /* GraphQL */ `
  query HomeGenreRows($limit: Int = 10) {
    drama: movies(genre: "Drama", limit: $limit) {
      items {
        id
        title
        year
        runtime
        genres
        plot
        poster
        imdb {
          rating
          votes
        }
      }
    }
    horror: movies(genre: "Horror", limit: $limit) {
      items {
        id
        title
        year
        runtime
        genres
        plot
        poster
        imdb {
          rating
          votes
        }
      }
    }
    fantasy: movies(genre: "Fantasy", limit: $limit) {
      items {
        id
        title
        year
        runtime
        genres
        plot
        poster
        imdb {
          rating
          votes
        }
      }
    }
    scifi: movies(genre: "Sci-Fi", limit: $limit) {
      items {
        id
        title
        year
        runtime
        genres
        plot
        poster
        imdb {
          rating
          votes
        }
      }
    }
    comedy: movies(genre: "Comedy", limit: $limit) {
      items {
        id
        title
        year
        runtime
        genres
        plot
        poster
        imdb {
          rating
          votes
        }
      }
    }
    action: movies(genre: "Action", limit: $limit) {
      items {
        id
        title
        year
        runtime
        genres
        plot
        poster
        imdb {
          rating
          votes
        }
      }
    }
  }
`;

/** Película aleatoria del catálogo completo o filtrada por género */
const RANDOM_MOVIE_QUERY = /* GraphQL */ `
  query RandomMovie($genre: String) {
    randomMovie(genre: $genre) {
      id
      title
      year
      genres
      poster
    }
  }
`;

/** Búsqueda y exploración paginada de películas */
const MOVIES_QUERY = /* GraphQL */ `
  query Movies($page: Int = 1, $limit: Int = 20, $search: String, $genre: String, $year: Int) {
    movies(page: $page, limit: $limit, search: $search, genre: $genre, year: $year) {
      items {
        id
        title
        year
        runtime
        genres
        plot
        poster
        imdb {
          rating
          votes
        }
      }
      total
      page
      limit
    }
  }
`;

/** Detalle completo de una película con reseñas y películas similares */
const MOVIE_DETAIL_QUERY = /* GraphQL */ `
  query MovieDetail($id: ID!, $reviewsPage: Int = 1, $reviewsLimit: Int = 20, $similarLimit: Int = 10) {
    movie(id: $id) {
      id
      title
      year
      runtime
      genres
      plot
      fullplot
      cast
      directors
      writers
      languages
      countries
      rated
      released
      poster
      imdb {
        rating
        votes
      }
      reviews(page: $reviewsPage, limit: $reviewsLimit) {
        items {
          id
          userId
          userName
          rating
          comment
          date
        }
        total
        page
        limit
      }
      similarMovies(limit: $similarLimit) {
        id
        title
        year
        genres
        poster
        imdb {
          rating
          votes
        }
      }
    }
  }
`;

/**
 * Detalle de película sin similarMovies (útil cuando el recomendador todavía
 * está inicializando para seguir permitiendo ver fichas y reseñas previas).
 */
const MOVIE_DETAIL_CATALOG_ONLY_QUERY = /* GraphQL */ `
  query MovieDetailCatalogOnly($id: ID!, $reviewsPage: Int = 1, $reviewsLimit: Int = 20) {
    movie(id: $id) {
      id
      title
      year
      runtime
      genres
      plot
      fullplot
      cast
      directors
      writers
      languages
      countries
      rated
      released
      poster
      imdb {
        rating
        votes
      }
      reviews(page: $reviewsPage, limit: $reviewsLimit) {
        items {
          id
          userId
          userName
          rating
          comment
          date
        }
        total
        page
        limit
      }
    }
  }
`;

/** Traducción on-demand de sinopsis y reseñas de una película */
const TRANSLATE_MOVIE_QUERY = /* GraphQL */ `
  query TranslateMovie($movieId: String!, $targetLang: String!, $reviewLimit: Int = 20) {
    translateMovie(movieId: $movieId, targetLang: $targetLang, reviewLimit: $reviewLimit) {
      movieId
      lang
      cached
      plot
      fullplot
      reviews {
        id
        comment
      }
    }
  }
`;

/** Resumen agregado de auditoría de limpieza de datos (/audit) */
const AUDIT_SUMMARY_QUERY = /* GraphQL */ `
  query AuditSummary {
    auditSummary {
      id
      startedAt
      finishedAt
      metrics {
        moviesDeduplicated
        yearsNormalized
        runtimesNormalized
        genresNormalized
        imdbRatingsFixed
        titlesTrimmed
        spamReviewsPurged
        outOfRangeRatingsFixed
        datesNormalized
        orphanReviewsDeleted
        duplicateVotesResolved
        ratingsImputedByLlm
      }
    }
  }
`;

/** Logs paginados y filtrables de auditoría (/audit) */
const AUDIT_LOGS_QUERY = /* GraphQL */ `
  query AuditLogs(
    $collection: String
    $action: String
    $page: Int = 1
    $limit: Int = 20
  ) {
    auditLogs(collection: $collection, action: $action, page: $page, limit: $limit) {
      items {
        id
        collection
        documentId
        action
        field
        before
        after
        reason
        source
        model
        timestamp
      }
      total
      page
      limit
    }
  }
`;

// ============================================================================
// MUTATIONS
// ============================================================================

/** Envía una nueva reseña (procesamiento asíncrono vía RabbitMQ) */
const CREATE_REVIEW_MUTATION = /* GraphQL */ `
  mutation CreateReview($movieId: ID!, $userId: String!, $rating: Int!, $comment: String) {
    createReview(movieId: $movieId, userId: $userId, rating: $rating, comment: $comment) {
      accepted
      message
    }
  }
`;

// ============================================================================
// FUNCIONES HELPER
// ============================================================================

export async function fetchSystemStatus(options) {
  const data = await graphqlRequest(SYSTEM_STATUS_QUERY, {}, options);
  return data.systemStatus;
}

export async function fetchGenres(options) {
  const data = await graphqlRequest(GENRES_QUERY, {}, options);
  return data.genres || [];
}

export async function fetchUserProfile(userId, options) {
  const data = await graphqlRequest(USER_PROFILE_QUERY, { userId }, options);
  return data?.userProfile || null;
}

export async function fetchTopMovies(limit = 10, options) {
  const data = await graphqlRequest(TOP_MOVIES_QUERY, { limit }, options);
  return data.topMovies || [];
}

export async function fetchRecommendationsForUser(userId, limit = 10, options) {
  const data = await graphqlRequest(RECOMMENDATIONS_FOR_USER_QUERY, { userId, limit }, options);
  return data.recommendationsForUser || [];
}

export async function fetchHomeGenreRows(limit = 10, options) {
  return graphqlRequest(HOME_GENRE_ROWS_QUERY, { limit }, options);
}

export async function fetchRandomMovie(genre = null, options) {
  const variables = genre ? { genre } : {};
  const data = await graphqlRequest(RANDOM_MOVIE_QUERY, variables, options);
  return data.randomMovie || null;
}

export async function fetchMovies({ page = 1, limit = 20, search, genre, year } = {}, options) {
  const variables = { page, limit };
  if (search && search.trim()) variables.search = search.trim();
  if (genre) variables.genre = genre;
  if (year !== null && year !== undefined && year !== '') {
    const parsedYear = Number(year);
    if (!Number.isNaN(parsedYear)) variables.year = parsedYear;
  }
  const data = await graphqlRequest(MOVIES_QUERY, variables, options);
  return data.movies;
}

export async function fetchMovieDetail(
  id,
  { reviewsPage = 1, reviewsLimit = 20, similarLimit = 10, includeSimilar = true } = {},
  options = {},
) {
  const query = includeSimilar ? MOVIE_DETAIL_QUERY : MOVIE_DETAIL_CATALOG_ONLY_QUERY;
  const variables = includeSimilar
    ? { id, reviewsPage, reviewsLimit, similarLimit }
    : { id, reviewsPage, reviewsLimit };
  const data = await graphqlRequest(query, variables, {
    ...options,
    allowPartialData: true,
  });
  return data?.movie || null;
}

export async function fetchMovieTranslation(movieId, targetLang, reviewLimit = 20, options = {}) {
  const data = await graphqlRequest(
    TRANSLATE_MOVIE_QUERY,
    { movieId, targetLang, reviewLimit },
    options,
  );
  return data?.translateMovie || null;
}

export async function fetchAuditSummary(options = {}) {
  const data = await graphqlRequest(AUDIT_SUMMARY_QUERY, {}, options);
  return data?.auditSummary || null;
}

export async function fetchAuditLogs(
  { collection = null, action = null, page = 1, limit = 20 } = {},
  options = {},
) {
  const variables = { page, limit };
  if (collection) variables.collection = collection;
  if (action) variables.action = action;
  const data = await graphqlRequest(AUDIT_LOGS_QUERY, variables, options);
  return data?.auditLogs || { items: [], total: 0, page, limit };
}

export async function createReview({ movieId, userId, rating, comment }) {
  const variables = {
    movieId,
    userId,
    rating: Number(rating),
    comment: comment && comment.trim() ? comment.trim() : null,
  };
  const data = await graphqlRequest(CREATE_REVIEW_MUTATION, variables);
  return data.createReview;
}
