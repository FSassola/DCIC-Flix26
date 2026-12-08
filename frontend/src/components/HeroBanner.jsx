import { Link } from 'react-router-dom';
import { Clock, Info } from 'lucide-react';
import { useApp } from '../context/AppContext';
import MoviePoster from './MoviePoster';

export default function HeroBanner({ movie, isPersonalized = false, loading = false }) {
  const { t } = useApp();

  if (loading) {
    return (
      <section className="relative mx-4 mt-4 overflow-hidden rounded-2xl border border-white/5 bg-[#14141a] sm:mx-6 lg:mx-10">
        <div className="flex min-h-[380px] flex-col justify-end p-6 sm:min-h-[430px] sm:p-10">
          <div className="max-w-2xl space-y-4">
            <div className="h-5 w-40 animate-pulse rounded-full bg-white/10" />
            <div className="h-10 w-3/4 animate-pulse rounded-lg bg-white/10" />
            <div className="h-4 w-full animate-pulse rounded bg-white/10" />
            <div className="h-4 w-5/6 animate-pulse rounded bg-white/10" />
            <div className="h-11 w-40 animate-pulse rounded-lg bg-white/15" />
          </div>
        </div>
      </section>
    );
  }

  if (!movie) return null;

  const rawRating = movie.imdb?.rating;
  const hasImdbRating = typeof rawRating === 'number' && Number.isFinite(rawRating);
  const hasYear = typeof movie.year === 'number' && Number.isFinite(movie.year);
  const hasRuntime =
    typeof movie.runtime === 'number' && Number.isFinite(movie.runtime) && movie.runtime > 0;
  const validGenres = Array.isArray(movie.genres)
    ? movie.genres.filter((g) => typeof g === 'string' && g.trim()).slice(0, 3)
    : [];

  return (
    <section className="relative mx-4 mt-4 overflow-hidden rounded-2xl border border-white/10 bg-[#14141a] shadow-2xl sm:mx-6 lg:mx-10">
      {/* Fondo difuminado */}
      {movie.poster && (
        <div
          className="pointer-events-none absolute inset-0 scale-110 bg-cover bg-center opacity-30 blur-2xl"
          style={{ backgroundImage: `url(${movie.poster})` }}
          aria-hidden="true"
        />
      )}
      <div
        className="pointer-events-none absolute inset-0 bg-gradient-to-r from-[#0b0b0f] via-[#0b0b0f]/85 to-[#0b0b0f]/40"
        aria-hidden="true"
      />
      <div
        className="pointer-events-none absolute inset-0 bg-gradient-to-t from-[#0b0b0f] via-transparent to-transparent"
        aria-hidden="true"
      />

      <div className="relative z-10 grid min-h-[380px] items-center gap-8 p-6 sm:min-h-[430px] sm:p-10 lg:grid-cols-[1fr_220px]">
        <div className="max-w-2xl">
          <span className="inline-flex items-center gap-2 rounded-full border border-[#e50914]/40 bg-[#e50914]/15 px-3 py-1 text-xs font-semibold uppercase tracking-wider text-red-300">
            <span className="h-1.5 w-1.5 rounded-full bg-[#e50914]" />
            {isPersonalized ? t('hero.featured') : t('hero.featuredTop')}
          </span>

          <h1 className="mt-4 text-3xl font-extrabold tracking-tight text-white sm:text-4xl lg:text-5xl">
            {movie.title}
          </h1>

          <div className="mt-4 flex flex-wrap items-center gap-3 text-sm text-zinc-300">
            {hasImdbRating && (
              <span className="inline-flex items-center gap-1.5 rounded-md bg-amber-500/15 px-2.5 py-1 font-bold text-amber-400 ring-1 ring-amber-400/30">
                <span>IMDb {rawRating.toFixed(1)}/10</span>
              </span>
            )}
            {hasYear && <span className="font-medium text-zinc-200">{movie.year}</span>}
            {hasRuntime && (
              <span className="inline-flex items-center gap-1 text-zinc-300">
                <Clock className="h-3.5 w-3.5 text-zinc-400" />
                {movie.runtime} {t('hero.minutes')}
              </span>
            )}
            {validGenres.map((genre) => (
              <span
                key={genre}
                className="rounded-full border border-white/10 bg-white/5 px-2.5 py-0.5 text-xs text-zinc-300"
              >
                {genre}
              </span>
            ))}
          </div>

          {movie.plot && (
            <p className="mt-4 line-clamp-3 text-sm leading-relaxed text-zinc-300 sm:text-base">
              {movie.plot}
            </p>
          )}

          <div className="mt-6 flex flex-wrap items-center gap-3">
            <Link
              to={`/movie/${movie.id}`}
              className="inline-flex items-center gap-2 rounded-lg bg-[#e50914] px-5 py-3 text-sm font-semibold text-white shadow-lg shadow-[#e50914]/25 transition-all hover:bg-[#f6121d] active:scale-[0.98]"
            >
              <Info className="h-4 w-4" />
              {t('hero.viewDetails')}
            </Link>
          </div>
        </div>

        {/* Póster destacado en pantallas grandes */}
        <div className="hidden lg:block">
          <Link
            to={`/movie/${movie.id}`}
            className="block aspect-[2/3] w-[220px] overflow-hidden rounded-xl border border-white/10 bg-[#1c1c24] shadow-2xl transition-transform duration-300 hover:scale-105"
          >
            <MoviePoster
              src={movie.poster}
              title={movie.title}
              year={hasYear ? movie.year : null}
              className="h-full w-full"
            />
          </Link>
        </div>
      </div>
    </section>
  );
}
