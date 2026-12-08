import { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  ChevronLeft,
  ChevronRight,
  Film,
  Loader2,
  RotateCcw,
  Search,
  Sparkles,
} from 'lucide-react';
import { fetchGenres, fetchMovies, fetchRandomMovie } from '../api/graphql';
import MovieCard from '../components/MovieCard';
import { SkeletonGrid } from '../components/SkeletonRow';
import { useApp } from '../context/AppContext';

const PAGE_LIMIT = 20;

export default function ExplorePage() {
  const { addToast, t } = useApp();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  const [searchInput, setSearchInput] = useState(() => searchParams.get('search') || '');
  const [debouncedSearch, setDebouncedSearch] = useState(() => searchParams.get('search') || '');
  const [selectedGenre, setSelectedGenre] = useState(() => searchParams.get('genre') || '');
  const [yearInput, setYearInput] = useState(() => searchParams.get('year') || '');
  const [page, setPage] = useState(() => {
    const raw = Number(searchParams.get('page'));
    return Number.isInteger(raw) && raw > 0 ? raw : 1;
  });

  const [genres, setGenres] = useState([]);
  const [moviesData, setMoviesData] = useState({
    items: [],
    total: 0,
    page: 1,
    limit: PAGE_LIMIT,
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [surprising, setSurprising] = useState(false);

  // Debounce de 350ms para la barra de búsqueda
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
    }, 350);
    return () => clearTimeout(timer);
  }, [searchInput]);

  // Reiniciar a página 1 al cambiar filtros
  useEffect(() => {
    setPage(1);
  }, [debouncedSearch, selectedGenre, yearInput]);

  // Sincronizar filtros con la URL
  useEffect(() => {
    const next = new URLSearchParams();
    if (debouncedSearch) next.set('search', debouncedSearch);
    if (selectedGenre) next.set('genre', selectedGenre);
    if (yearInput.trim()) next.set('year', yearInput.trim());
    if (page > 1) next.set('page', String(page));
    setSearchParams(next, { replace: true });
  }, [debouncedSearch, selectedGenre, yearInput, page, setSearchParams]);

  // Cargar lista dinámica de géneros
  useEffect(() => {
    const controller = new AbortController();
    fetchGenres({ signal: controller.signal })
      .then((list) => setGenres(list))
      .catch(() => {
        // Silencioso si falla temporalmente
      });
    return () => controller.abort();
  }, []);

  // Cargar películas paginadas
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(false);

    const parsedYear =
      /^\d{4}$/.test(yearInput.trim()) ? Number(yearInput.trim()) : undefined;

    fetchMovies(
      {
        page,
        limit: PAGE_LIMIT,
        search: debouncedSearch || undefined,
        genre: selectedGenre || undefined,
        year: parsedYear,
      },
      { signal: controller.signal },
    )
      .then((res) => {
        setMoviesData({
          items: res?.items || [],
          total: res?.total || 0,
          page: res?.page || page,
          limit: res?.limit || PAGE_LIMIT,
        });
      })
      .catch((err) => {
        if (err.name === 'AbortError') return;
        setError(true);
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      });

    return () => controller.abort();
  }, [page, debouncedSearch, selectedGenre, yearInput]);

  const handleClearFilters = () => {
    setSearchInput('');
    setDebouncedSearch('');
    setSelectedGenre('');
    setYearInput('');
    setPage(1);
  };

  const handleSurpriseWithGenre = async () => {
    if (surprising) return;
    setSurprising(true);
    try {
      const movie = await fetchRandomMovie(selectedGenre || null);
      if (movie?.id) {
        navigate(`/movie/${movie.id}`);
      } else {
        addToast(t('toasts.surpriseNotFound'), 'info');
      }
    } catch {
      addToast(t('toasts.surpriseError'), 'error');
    } finally {
      setSurprising(false);
    }
  };

  const totalPages = Math.max(1, Math.ceil(moviesData.total / PAGE_LIMIT));
  const hasActiveFilters = Boolean(searchInput || selectedGenre || yearInput);

  return (
    <main className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-10">
      {/* Encabezado */}
      <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
        <div>
          <h1 className="text-2xl font-extrabold tracking-tight text-white sm:text-3xl">
            {t('explore.title')}
          </h1>
          <p className="mt-1 text-sm text-zinc-400">{t('explore.subtitle')}</p>
        </div>

        <button
          type="button"
          onClick={handleSurpriseWithGenre}
          disabled={surprising}
          className="inline-flex items-center justify-center gap-2 rounded-lg border border-[#e50914]/50 bg-[#e50914]/15 px-4 py-2.5 text-sm font-semibold text-red-200 transition-colors hover:bg-[#e50914] hover:text-white disabled:opacity-60"
        >
          {surprising ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Sparkles className="h-4 w-4" />
          )}
          {selectedGenre ? t('explore.surpriseGenre') : t('explore.surpriseAny')}
        </button>
      </div>

      {/* Barra de búsqueda y filtros */}
      <section className="mt-6 rounded-2xl border border-white/10 bg-[#14141a] p-4 shadow-xl">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-12">
          {/* Búsqueda por texto */}
          <div className="relative md:col-span-5">
            <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-400" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder={t('explore.searchPlaceholder')}
              className="w-full rounded-xl border border-white/10 bg-[#0b0b0f] py-2.5 pl-10 pr-4 text-sm text-white placeholder-zinc-500 focus:border-[#e50914] focus:outline-none focus:ring-1 focus:ring-[#e50914]"
            />
          </div>

          {/* Filtro por género */}
          <div className="md:col-span-3">
            <select
              value={selectedGenre}
              onChange={(e) => setSelectedGenre(e.target.value)}
              aria-label={t('explore.allGenres')}
              className="w-full rounded-xl border border-white/10 bg-[#0b0b0f] px-3.5 py-2.5 text-sm text-white focus:border-[#e50914] focus:outline-none focus:ring-1 focus:ring-[#e50914]"
            >
              <option value="">{t('explore.allGenres')}</option>
              {genres.map((genre) => (
                <option key={genre} value={genre}>
                  {genre}
                </option>
              ))}
            </select>
          </div>

          {/* Filtro por año */}
          <div className="md:col-span-2">
            <input
              type="number"
              min="1888"
              max="2030"
              value={yearInput}
              onChange={(e) => setYearInput(e.target.value)}
              placeholder={t('explore.yearPlaceholder')}
              className="w-full rounded-xl border border-white/10 bg-[#0b0b0f] px-3.5 py-2.5 text-sm text-white placeholder-zinc-500 focus:border-[#e50914] focus:outline-none focus:ring-1 focus:ring-[#e50914]"
            />
          </div>

          {/* Botón limpiar filtros */}
          <div className="md:col-span-2">
            <button
              type="button"
              onClick={handleClearFilters}
              disabled={!hasActiveFilters}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl border border-white/10 bg-[#1c1c24] px-3 py-2.5 text-sm font-medium text-zinc-200 transition-colors hover:border-white/25 hover:text-white disabled:cursor-not-allowed disabled:opacity-40"
            >
              <RotateCcw className="h-4 w-4" />
              <span>{t('explore.clearFilters')}</span>
            </button>
          </div>
        </div>
      </section>

      {/* Contador de resultados */}
      {!loading && !error && (
        <div className="mt-5 flex items-center justify-between text-xs text-zinc-400 sm:text-sm">
          <span>{t('explore.resultsCount', { total: moviesData.total })}</span>
          <span>{t('explore.pageInfo', { page, totalPages })}</span>
        </div>
      )}

      {/* Grilla de películas */}
      <section className="mt-5">
        {loading ? (
          <SkeletonGrid count={10} />
        ) : error ? (
          <div className="rounded-2xl border border-red-500/20 bg-[#14141a] p-10 text-center">
            <p className="text-sm text-red-300">{t('explore.errorLoading')}</p>
          </div>
        ) : moviesData.items.length === 0 ? (
          <div className="flex flex-col items-center justify-center rounded-2xl border border-white/10 bg-[#14141a] px-6 py-16 text-center">
            <div className="flex h-14 w-14 items-center justify-center rounded-full bg-white/5 text-zinc-400">
              <Film className="h-7 w-7" />
            </div>
            <h2 className="mt-4 text-lg font-bold text-white">{t('explore.emptyTitle')}</h2>
            <p className="mt-1 max-w-md text-sm text-zinc-400">{t('explore.emptySubtitle')}</p>
            {hasActiveFilters && (
              <button
                type="button"
                onClick={handleClearFilters}
                className="mt-5 rounded-lg bg-[#e50914] px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-[#f6121d]"
              >
                {t('explore.clearFilters')}
              </button>
            )}
          </div>
        ) : (
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
            {moviesData.items.map((movie) => (
              <MovieCard key={movie.id} movie={movie} className="w-full" />
            ))}
          </div>
        )}
      </section>

      {/* Paginación */}
      {!loading && !error && moviesData.total > PAGE_LIMIT && (
        <nav
          aria-label="Pagination"
          className="mt-10 flex items-center justify-center gap-3"
        >
          <button
            type="button"
            onClick={() => {
              setPage((p) => Math.max(1, p - 1));
              window.scrollTo({ top: 0, behavior: 'smooth' });
            }}
            disabled={page <= 1}
            className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-[#14141a] px-4 py-2 text-sm font-medium text-zinc-200 transition-colors hover:border-white/25 hover:bg-[#1c1c24] disabled:cursor-not-allowed disabled:opacity-40"
          >
            <ChevronLeft className="h-4 w-4" />
            {t('explore.previous')}
          </button>

          <span className="rounded-lg bg-[#14141a] px-4 py-2 text-sm font-semibold text-zinc-200 ring-1 ring-white/10">
            {t('explore.pageInfo', { page, totalPages })}
          </span>

          <button
            type="button"
            onClick={() => {
              setPage((p) => Math.min(totalPages, p + 1));
              window.scrollTo({ top: 0, behavior: 'smooth' });
            }}
            disabled={page >= totalPages}
            className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-[#14141a] px-4 py-2 text-sm font-medium text-zinc-200 transition-colors hover:border-white/25 hover:bg-[#1c1c24] disabled:cursor-not-allowed disabled:opacity-40"
          >
            {t('explore.next')}
            <ChevronRight className="h-4 w-4" />
          </button>
        </nav>
      )}
    </main>
  );
}
