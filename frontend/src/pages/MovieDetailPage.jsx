import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  Calendar,
  ChevronLeft,
  ChevronRight,
  Clock,
  Globe,
  Languages,
  Loader2,
  MessageSquare,
  Star,
  User,
} from 'lucide-react';
import { fetchMovieDetail, fetchMovieTranslation } from '../api/graphql';
import MoviePoster from '../components/MoviePoster';
import MovieRow from '../components/MovieRow';
import ReviewForm from '../components/ReviewForm';
import { useApp } from '../context/AppContext';

const REVIEWS_LIMIT = 20;

const TRANSLATION_LANGUAGES = [
  { code: 'original', label: 'Original (EN)' },
  { code: 'es', label: 'Español (ES)' },
  { code: 'pt', label: 'Português (PT)' },
  { code: 'fr', label: 'Français (FR)' },
  { code: 'de', label: 'Deutsch (DE)' },
];

const LOCALE_MAP = {
  es: 'es-AR',
  en: 'en-US',
  pt: 'pt-BR',
  fr: 'fr-FR',
  de: 'de-DE',
};

function formatDate(isoDate, language) {
  if (!isoDate) return '';
  const date = new Date(isoDate);
  if (Number.isNaN(date.getTime())) return isoDate;
  return new Intl.DateTimeFormat(LOCALE_MAP[language] || 'es-AR', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  }).format(date);
}

export default function MovieDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { language, systemStatus, t } = useApp();

  const [movie, setMovie] = useState(null);
  const [reviewsPage, setReviewsPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);

  const [selectedLang, setSelectedLang] = useState('original');
  const [translationsByLang, setTranslationsByLang] = useState({});
  const [translating, setTranslating] = useState(false);
  const [translationError, setTranslationError] = useState(null);

  const refreshTimerRef = useRef(null);
  const translationAbortRef = useRef(null);

  const loadMovie = useCallback(
    async ({ silent = false, signal } = {}) => {
      if (!silent) {
        setLoading(true);
        setError(false);
      }
      try {
        const data = await fetchMovieDetail(
          id,
          {
            reviewsPage,
            reviewsLimit: REVIEWS_LIMIT,
            similarLimit: 10,
            includeSimilar: systemStatus.ready,
          },
          { signal },
        );
        if (!signal?.aborted) {
          setMovie(data);
          setError(!data);
        }
      } catch (err) {
        if (err.name === 'AbortError') return;
        if (!silent) {
          setError(true);
          setMovie(null);
        }
      } finally {
        if (!signal?.aborted && !silent) {
          setLoading(false);
        }
      }
    },
    [id, reviewsPage, systemStatus.ready],
  );

  // Reiniciar página de reseñas, traducción local y scroll al cambiar de película
  useEffect(() => {
    setReviewsPage(1);
    if (translationAbortRef.current) {
      translationAbortRef.current.abort();
      translationAbortRef.current = null;
    }
    setSelectedLang('original');
    setTranslationsByLang({});
    setTranslating(false);
    setTranslationError(null);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }, [id]);

  useEffect(() => {
    const controller = new AbortController();
    loadMovie({ signal: controller.signal });
    return () => controller.abort();
  }, [loadMovie]);

  useEffect(() => {
    return () => {
      if (refreshTimerRef.current) clearTimeout(refreshTimerRef.current);
      if (translationAbortRef.current) translationAbortRef.current.abort();
    };
  }, []);

  const handleLanguageChange = async (event) => {
    if (!systemStatus?.dataCleaned) return;

    const nextLang = event.target.value;
    if (translationAbortRef.current) {
      translationAbortRef.current.abort();
      translationAbortRef.current = null;
    }

    setSelectedLang(nextLang);
    setTranslationError(null);

    if (nextLang === 'original') {
      setTranslating(false);
      return;
    }

    if (translationsByLang[nextLang]) {
      setTranslating(false);
      return;
    }

    if (!movie?.id) return;

    const controller = new AbortController();
    translationAbortRef.current = controller;
    setTranslating(true);

    try {
      const result = await fetchMovieTranslation(
        movie.id,
        nextLang,
        REVIEWS_LIMIT,
        { signal: controller.signal },
      );
      if (controller.signal.aborted) return;

      if (!result) {
        setTranslationError(t('detail.translationUnavailable'));
        return;
      }

      const reviewsById = {};
      if (Array.isArray(result.reviews)) {
        for (const item of result.reviews) {
          if (item?.id && item?.comment) {
            reviewsById[item.id] = item.comment;
          }
        }
      }

      setTranslationsByLang((prev) => ({
        ...prev,
        [nextLang]: {
          plot: result.plot ?? null,
          fullplot: result.fullplot ?? null,
          reviewsById,
          cached: Boolean(result.cached),
        },
      }));
    } catch (err) {
      if (err?.name === 'AbortError') return;
      setTranslationError(t('detail.translationError'));
    } finally {
      if (!controller.signal.aborted) {
        setTranslating(false);
        translationAbortRef.current = null;
      }
    }
  };

  const handleReviewAccepted = () => {
    if (refreshTimerRef.current) clearTimeout(refreshTimerRef.current);
    refreshTimerRef.current = setTimeout(() => {
      setReviewsPage(1);
      loadMovie({ silent: true });
    }, 1500);
  };

  if (loading) {
    return (
      <main className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-10">
        <div className="h-8 w-28 animate-pulse rounded-lg bg-white/10" />
        <div className="mt-6 grid gap-8 lg:grid-cols-[280px_1fr]">
          <div className="aspect-[2/3] w-full max-w-[280px] animate-pulse rounded-2xl bg-white/10" />
          <div className="space-y-4">
            <div className="h-10 w-2/3 animate-pulse rounded-lg bg-white/10" />
            <div className="h-5 w-1/2 animate-pulse rounded bg-white/10" />
            <div className="h-28 w-full animate-pulse rounded-xl bg-white/10" />
            <div className="grid grid-cols-2 gap-4">
              <div className="h-20 animate-pulse rounded-xl bg-white/10" />
              <div className="h-20 animate-pulse rounded-xl bg-white/10" />
            </div>
          </div>
        </div>
      </main>
    );
  }

  if (error || !movie) {
    return (
      <main className="mx-auto max-w-3xl px-4 py-16 text-center sm:px-6">
        <div className="rounded-2xl border border-white/10 bg-[#14141a] p-10">
          <p className="text-lg font-bold text-white">{t('detail.notFound')}</p>
          <button
            type="button"
            onClick={() => navigate(-1)}
            className="mt-5 inline-flex items-center gap-2 rounded-lg bg-[#e50914] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#f6121d]"
          >
            <ArrowLeft className="h-4 w-4" />
            {t('detail.back')}
          </button>
        </div>
      </main>
    );
  }

  const translationDisabled = !systemStatus?.dataCleaned;
  const activeTranslation =
    selectedLang !== 'original' ? translationsByLang[selectedLang] || null : null;
  const displayPlot = activeTranslation?.plot ?? movie.plot;
  const displayFullplot = activeTranslation?.fullplot ?? movie.fullplot;
  const synopsis = displayFullplot || displayPlot || t('detail.noPlot');
  const reviews = movie.reviews?.items || [];
  const totalReviews = movie.reviews?.total || 0;
  const totalReviewPages = Math.max(1, Math.ceil(totalReviews / REVIEWS_LIMIT));
  const similarMovies = movie.similarMovies || [];

  const rawImdbRating = movie.imdb?.rating;
  const hasImdbRating = typeof rawImdbRating === 'number' && Number.isFinite(rawImdbRating);
  const rawImdbVotes = movie.imdb?.votes;
  const hasImdbVotes =
    typeof rawImdbVotes === 'number' && Number.isFinite(rawImdbVotes) && rawImdbVotes > 0;
  const hasYear = typeof movie.year === 'number' && Number.isFinite(movie.year);
  const hasRuntime =
    typeof movie.runtime === 'number' && Number.isFinite(movie.runtime) && movie.runtime > 0;
  const cleanRated =
    typeof movie.rated === 'string' && movie.rated.trim().length > 0
      ? movie.rated.trim()
      : null;

  const validCommunityReviews = reviews.filter(
    (r) => typeof r?.rating === 'number' && Number.isFinite(r.rating) && r.rating >= 1 && r.rating <= 5,
  );
  const communityAverage =
    validCommunityReviews.length > 0
      ? validCommunityReviews.reduce((acc, r) => acc + r.rating, 0) /
        validCommunityReviews.length
      : null;

  return (
    <main className="pb-16">
      {/* Cabecera con fondo difuminado */}
      <section className="relative overflow-hidden border-b border-white/10 bg-[#14141a]">
        {movie.poster && (
          <div
            className="pointer-events-none absolute inset-0 scale-110 bg-cover bg-center opacity-25 blur-2xl"
            style={{ backgroundImage: `url(${movie.poster})` }}
            aria-hidden="true"
          />
        )}
        <div
          className="pointer-events-none absolute inset-0 bg-gradient-to-t from-[#0b0b0f] via-[#0b0b0f]/80 to-[#0b0b0f]/60"
          aria-hidden="true"
        />

        <div className="relative z-10 mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-10">
          <button
            type="button"
            onClick={() => navigate(-1)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-black/40 px-3 py-1.5 text-xs font-medium text-zinc-200 backdrop-blur-sm transition-colors hover:border-white/25 hover:text-white sm:text-sm"
          >
            <ArrowLeft className="h-4 w-4" />
            {t('detail.back')}
          </button>

          <div className="mt-6 grid gap-8 lg:grid-cols-[280px_1fr]">
            {/* Póster */}
            <div className="mx-auto w-full max-w-[260px] lg:mx-0 lg:max-w-none">
              <div className="aspect-[2/3] overflow-hidden rounded-2xl border border-white/15 bg-[#1c1c24] shadow-2xl">
                <MoviePoster
                  src={movie.poster}
                  title={movie.title}
                  year={hasYear ? movie.year : null}
                  className="h-full w-full"
                />
              </div>
            </div>

            {/* Metadata principal */}
            <div className="flex flex-col justify-center">
              <h1 className="text-3xl font-extrabold tracking-tight text-white sm:text-4xl lg:text-5xl">
                {movie.title}
              </h1>

              {/* Badges principales */}
              <div className="mt-4 flex flex-wrap items-center gap-3 text-sm text-zinc-300">
                {hasImdbRating && (
                  <span className="inline-flex items-center gap-1.5 rounded-lg bg-amber-500/15 px-3 py-1 font-bold text-amber-400 ring-1 ring-amber-400/30">
                    <span>IMDb {rawImdbRating.toFixed(1)}/10</span>
                    {hasImdbVotes && (
                      <span className="text-xs font-normal text-amber-200/80">
                        ({rawImdbVotes.toLocaleString()} {t('hero.votes')})
                      </span>
                    )}
                  </span>
                )}

                {communityAverage !== null ? (
                  <span className="inline-flex items-center gap-1.5 rounded-lg bg-[#e50914]/15 px-3 py-1 font-bold text-zinc-100 ring-1 ring-[#e50914]/40">
                    <Star className="h-4 w-4 fill-amber-400 text-amber-400" />
                    <span>
                      {communityAverage.toFixed(1)}/5 ({validCommunityReviews.length})
                    </span>
                  </span>
                ) : (
                  <span className="rounded-lg border border-white/10 bg-white/5 px-2.5 py-1 text-xs text-zinc-400">
                    {t('detail.noReviewsYet')}
                  </span>
                )}

                {hasYear && (
                  <span className="inline-flex items-center gap-1.5 font-medium">
                    <Calendar className="h-4 w-4 text-zinc-400" />
                    {movie.year}
                  </span>
                )}

                {hasRuntime && (
                  <span className="inline-flex items-center gap-1.5">
                    <Clock className="h-4 w-4 text-zinc-400" />
                    {movie.runtime} {t('hero.minutes')}
                  </span>
                )}

                {cleanRated && (
                  <span className="rounded border border-white/20 bg-white/5 px-2 py-0.5 text-xs font-semibold text-zinc-200">
                    {cleanRated}
                  </span>
                )}
              </div>

              {/* Géneros */}
              {Array.isArray(movie.genres) && movie.genres.length > 0 && (
                <div className="mt-4 flex flex-wrap gap-2">
                  {movie.genres.map((genre) => (
                    <Link
                      key={genre}
                      to={`/explore?genre=${encodeURIComponent(genre)}`}
                      className="rounded-full border border-white/10 bg-white/5 px-3 py-1 text-xs font-medium text-zinc-200 transition-colors hover:border-[#e50914]/60 hover:bg-[#e50914]/15 hover:text-white"
                    >
                      {genre}
                    </Link>
                  ))}
                </div>
              )}

              {/* Sinopsis */}
              <div className="mt-6">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-xs font-semibold uppercase tracking-wider text-zinc-400">
                    {t('detail.synopsis')}
                  </h2>

                  <div className="flex items-center gap-2">
                    {translating && (
                      <span className="inline-flex items-center gap-1.5 text-xs text-zinc-400">
                        <Loader2 className="h-3.5 w-3.5 animate-spin text-[#e50914]" />
                        {t('detail.translating')}
                      </span>
                    )}
                    <label
                      title={
                        translationDisabled
                          ? t('detail.translationDisabledCleaning')
                          : undefined
                      }
                      className={`inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-black/40 px-2.5 py-1 text-xs text-zinc-300 transition-colors ${
                        translationDisabled
                          ? 'cursor-not-allowed opacity-50'
                          : 'hover:border-white/25'
                      }`}
                    >
                      <Languages className="h-3.5 w-3.5 text-zinc-400" aria-hidden="true" />
                      <select
                        aria-label={t('detail.contentLanguageAria')}
                        value={selectedLang}
                        onChange={handleLanguageChange}
                        disabled={translationDisabled}
                        className="cursor-pointer bg-transparent text-xs font-medium text-zinc-200 focus:outline-none disabled:cursor-not-allowed"
                      >
                        {TRANSLATION_LANGUAGES.map((opt) => (
                          <option
                            key={opt.code}
                            value={opt.code}
                            className="bg-[#14141a] text-zinc-200"
                          >
                            {opt.label}
                          </option>
                        ))}
                      </select>
                    </label>
                  </div>
                </div>

                {translationDisabled && (
                  <p className="mt-2 text-xs text-amber-200/80">
                    {t('detail.translationDisabledCleaning')}
                  </p>
                )}

                {translationError && (
                  <p className="mt-2 inline-flex items-center gap-1.5 rounded-lg border border-amber-500/25 bg-amber-500/10 px-2.5 py-1 text-xs text-amber-300">
                    <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                    {translationError}
                  </p>
                )}

                <p className="mt-2 max-w-3xl text-sm leading-relaxed text-zinc-200 sm:text-base">
                  {synopsis}
                </p>
              </div>

              {/* Créditos y datos adicionales */}
              <div className="mt-6 grid grid-cols-1 gap-4 border-t border-white/10 pt-5 text-sm sm:grid-cols-2 lg:grid-cols-3">
                {Array.isArray(movie.directors) && movie.directors.length > 0 && (
                  <div>
                    <span className="block text-xs font-semibold uppercase tracking-wider text-zinc-400">
                      {t('detail.directors')}
                    </span>
                    <p className="mt-1 text-zinc-200">{movie.directors.join(', ')}</p>
                  </div>
                )}

                {Array.isArray(movie.cast) && movie.cast.length > 0 && (
                  <div className="sm:col-span-2">
                    <span className="block text-xs font-semibold uppercase tracking-wider text-zinc-400">
                      {t('detail.cast')}
                    </span>
                    <p className="mt-1 text-zinc-200">{movie.cast.join(', ')}</p>
                  </div>
                )}

                {Array.isArray(movie.writers) && movie.writers.length > 0 && (
                  <div>
                    <span className="block text-xs font-semibold uppercase tracking-wider text-zinc-400">
                      {t('detail.writers')}
                    </span>
                    <p className="mt-1 text-zinc-300">{movie.writers.slice(0, 4).join(', ')}</p>
                  </div>
                )}

                {Array.isArray(movie.languages) && movie.languages.length > 0 && (
                  <div>
                    <span className="inline-flex items-center gap-1 text-xs font-semibold uppercase tracking-wider text-zinc-400">
                      <Globe className="h-3.5 w-3.5" />
                      {t('detail.languages')}
                    </span>
                    <p className="mt-1 text-zinc-300">{movie.languages.join(', ')}</p>
                  </div>
                )}

                {Array.isArray(movie.countries) && movie.countries.length > 0 && (
                  <div>
                    <span className="block text-xs font-semibold uppercase tracking-wider text-zinc-400">
                      {t('detail.countries')}
                    </span>
                    <p className="mt-1 text-zinc-300">{movie.countries.join(', ')}</p>
                  </div>
                )}

                {movie.released && (
                  <div>
                    <span className="block text-xs font-semibold uppercase tracking-wider text-zinc-400">
                      {t('detail.released')}
                    </span>
                    <p className="mt-1 text-zinc-300">{formatDate(movie.released, language)}</p>
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Películas similares */}
      <div className="mt-10">
        {!systemStatus.ready ? (
          <MovieRow
            title={t('detail.similarTitle')}
            movies={[]}
            emptyMessage={t('detail.similarUnavailable')}
          />
        ) : (
          similarMovies.length > 0 && (
            <MovieRow
              title={t('detail.similarTitle')}
              movies={similarMovies}
            />
          )
        )}
      </div>

      {/* Reseñas + Formulario */}
      <section className="mx-auto mt-10 max-w-7xl px-4 sm:px-6 lg:px-10">
        <div className="grid gap-8 lg:grid-cols-[1fr_1.35fr]">
          {/* Formulario de reseña */}
          <div>
            <ReviewForm movieId={movie.id} onReviewAccepted={handleReviewAccepted} />
          </div>

          {/* Lista de reseñas */}
          <div>
            <div className="mb-4 flex items-center justify-between">
              <h2 className="inline-flex items-center gap-2 text-lg font-bold text-white sm:text-xl">
                <MessageSquare className="h-5 w-5 text-[#e50914]" />
                {t('detail.reviewsTitle')}
              </h2>
              <span className="rounded-full border border-white/10 bg-[#14141a] px-3 py-1 text-xs font-medium text-zinc-300">
                {t('detail.reviewsCount', { total: totalReviews })}
              </span>
            </div>

            {reviews.length === 0 ? (
              <div className="rounded-2xl border border-white/10 bg-[#14141a] p-8 text-center text-sm text-zinc-400">
                {t('detail.noReviews')}
              </div>
            ) : (
              <div className="space-y-3">
                {reviews.map((review) => {
                  const author =
                    review.userName || review.userId || t('detail.anonymous');
                  return (
                    <article
                      key={review.id}
                      className="rounded-2xl border border-white/10 bg-[#14141a] p-4 sm:p-5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2.5">
                          <span className="flex h-8 w-8 items-center justify-center rounded-full bg-white/5 text-zinc-300 ring-1 ring-white/10">
                            <User className="h-4 w-4" />
                          </span>
                          <div>
                            <p className="text-sm font-semibold text-white">{author}</p>
                            {review.userName && review.userId && (
                              <p className="text-[11px] text-zinc-500">{review.userId}</p>
                            )}
                          </div>
                        </div>

                        <div className="flex items-center gap-3">
                          <div
                            className="flex items-center gap-0.5"
                            aria-label={`${review.rating} / 5`}
                          >
                            {[1, 2, 3, 4, 5].map((star) => (
                              <Star
                                key={star}
                                className={`h-4 w-4 ${
                                  star <= review.rating
                                    ? 'fill-amber-400 text-amber-400'
                                    : 'text-zinc-700'
                                }`}
                              />
                            ))}
                          </div>
                          {review.date && (
                            <span className="text-xs text-zinc-500">
                              {formatDate(review.date, language)}
                            </span>
                          )}
                        </div>
                      </div>

                      {review.comment && (
                        <p className="mt-3 text-sm leading-relaxed text-zinc-300">
                          {activeTranslation?.reviewsById?.[review.id] ?? review.comment}
                        </p>
                      )}
                    </article>
                  );
                })}

                {totalReviewPages > 1 && (
                  <div className="flex items-center justify-between pt-3">
                    <button
                      type="button"
                      onClick={() => setReviewsPage((p) => Math.max(1, p - 1))}
                      disabled={reviewsPage <= 1}
                      className="inline-flex items-center gap-1 rounded-lg border border-white/10 bg-[#14141a] px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-[#1c1c24] disabled:opacity-40"
                    >
                      <ChevronLeft className="h-4 w-4" />
                      {t('detail.previousReviews')}
                    </button>
                    <span className="text-xs text-zinc-400">
                      {t('explore.pageInfo', {
                        page: reviewsPage,
                        totalPages: totalReviewPages,
                      })}
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        setReviewsPage((p) => Math.min(totalReviewPages, p + 1))
                      }
                      disabled={reviewsPage >= totalReviewPages}
                      className="inline-flex items-center gap-1 rounded-lg border border-white/10 bg-[#14141a] px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-[#1c1c24] disabled:opacity-40"
                    >
                      {t('detail.nextReviews')}
                      <ChevronRight className="h-4 w-4" />
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </section>
    </main>
  );
}
