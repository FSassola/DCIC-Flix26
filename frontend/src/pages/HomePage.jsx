import { useCallback, useEffect, useMemo, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import {
  fetchHomeGenreRows,
  fetchRecommendationsForUser,
  fetchTopMovies,
} from '../api/graphql';
import HeroBanner from '../components/HeroBanner';
import MovieRow from '../components/MovieRow';
import SkeletonRow from '../components/SkeletonRow';
import {
  GENRE_ROWS_CONFIG,
  getGenreRowTitle,
  getSessionGenreTitleIndices,
} from '../config/genreRows';
import { useApp } from '../context/AppContext';

export default function HomePage() {
  const { userId, userDisplayName, language, systemStatus, t } = useApp();

  // Índices pseudo-aleatorios estables durante toda la sesión del navegador
  const titleIndices = useMemo(() => getSessionGenreTitleIndices(), []);

  const [recommended, setRecommended] = useState([]);
  const [loadingRecs, setLoadingRecs] = useState(false);

  const [topMovies, setTopMovies] = useState([]);
  const [loadingTop, setLoadingTop] = useState(false);

  const [genreRows, setGenreRows] = useState({});
  const [loadingGenres, setLoadingGenres] = useState(true);
  const [genresError, setGenresError] = useState(false);

  const loadGenreRows = useCallback(async (signal) => {
    setLoadingGenres(true);
    setGenresError(false);
    try {
      const data = await fetchHomeGenreRows(10, { signal });
      const mapped = {};
      for (const row of GENRE_ROWS_CONFIG) {
        mapped[row.alias] = data?.[row.alias]?.items || [];
      }
      setGenreRows(mapped);
    } catch (err) {
      if (err.name === 'AbortError') return;
      setGenresError(true);
    } finally {
      if (!signal?.aborted) {
        setLoadingGenres(false);
      }
    }
  }, []);

  // Carga única optimizada de todas las filas de género
  useEffect(() => {
    const controller = new AbortController();
    loadGenreRows(controller.signal);
    return () => controller.abort();
  }, [loadGenreRows]);

  // Carga de Top 10 cuando el recomendador está listo
  useEffect(() => {
    if (!systemStatus.ready) {
      setTopMovies([]);
      setLoadingTop(false);
      return;
    }

    const controller = new AbortController();
    setLoadingTop(true);

    fetchTopMovies(10, { signal: controller.signal })
      .then((items) => {
        setTopMovies(items);
      })
      .catch((err) => {
        if (err.name !== 'AbortError') {
          setTopMovies([]);
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoadingTop(false);
        }
      });

    return () => controller.abort();
  }, [systemStatus.ready]);

  // Carga de recomendaciones personalizadas (se recarga automáticamente al cambiar userId)
  useEffect(() => {
    if (!systemStatus.ready) {
      setRecommended([]);
      setLoadingRecs(false);
      return;
    }

    const controller = new AbortController();
    setLoadingRecs(true);

    fetchRecommendationsForUser(userId, 10, { signal: controller.signal })
      .then((items) => {
        setRecommended(items);
      })
      .catch((err) => {
        if (err.name !== 'AbortError') {
          setRecommended([]);
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoadingRecs(false);
        }
      });

    return () => controller.abort();
  }, [userId, systemStatus.ready]);

  // Película destacada para el Hero Banner
  const { heroMovie, isHeroPersonalized } = useMemo(() => {
    if (recommended.length > 0) {
      return { heroMovie: recommended[0], isHeroPersonalized: true };
    }
    if (topMovies.length > 0) {
      return { heroMovie: topMovies[0], isHeroPersonalized: false };
    }
    for (const row of GENRE_ROWS_CONFIG) {
      const items = genreRows[row.alias];
      if (items && items.length > 0) {
        return { heroMovie: items[0], isHeroPersonalized: false };
      }
    }
    return { heroMovie: null, isHeroPersonalized: false };
  }, [recommended, topMovies, genreRows]);

  const heroLoading =
    !heroMovie && (loadingRecs || loadingTop || loadingGenres);

  return (
    <main className="pb-16">
      <HeroBanner
        movie={heroMovie}
        isPersonalized={isHeroPersonalized}
        loading={heroLoading}
      />

      <div className="mt-8 space-y-6">
        {/* Fila 1: Recomendaciones personalizadas */}
        {!systemStatus.ready ? (
          <MovieRow
            title={t('home.recommendedTitle', { userId: userDisplayName })}
            movies={[]}
            emptyMessage={t('system.recommendationsDisabled')}
          />
        ) : loadingRecs ? (
          <SkeletonRow />
        ) : (
          <MovieRow
            title={t('home.recommendedTitle', { userId: userDisplayName })}
            movies={recommended}
            emptyMessage={t('home.noRecommendations')}
          />
        )}

        {/* Fila 2: Top 10 grandes éxitos */}
        {systemStatus.ready &&
          (loadingTop ? (
            <SkeletonRow />
          ) : (
            topMovies.length > 0 && (
              <MovieRow
                title={t('home.topMoviesTitle')}
                movies={topMovies}
              />
            )
          ))}

        {/* Filas por género (consulta GraphQL combinada con alias) */}
        {loadingGenres ? (
          <>
            <SkeletonRow />
            <SkeletonRow />
            <SkeletonRow />
          </>
        ) : genresError ? (
          <section className="mx-4 rounded-2xl border border-white/10 bg-[#14141a] p-6 text-center sm:mx-6 lg:mx-10">
            <p className="text-sm text-zinc-300">{t('home.loadError')}</p>
            <button
              type="button"
              onClick={() => loadGenreRows()}
              className="mt-4 inline-flex items-center gap-2 rounded-lg bg-[#e50914] px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#f6121d]"
            >
              <RefreshCw className="h-4 w-4" />
              {t('home.retry')}
            </button>
          </section>
        ) : (
          GENRE_ROWS_CONFIG.map((rowConfig) => {
            const items = genreRows[rowConfig.alias] || [];
            if (items.length === 0) return null;
            const title = getGenreRowTitle(rowConfig, language, titleIndices);
            return (
              <MovieRow
                key={rowConfig.alias}
                title={title}
                subtitle={rowConfig.genre}
                movies={items}
                seeAllTo={`/explore?genre=${encodeURIComponent(rowConfig.genre)}`}
                seeAllLabel={t('home.seeAll')}
              />
            );
          })
        )}
      </div>
    </main>
  );
}
