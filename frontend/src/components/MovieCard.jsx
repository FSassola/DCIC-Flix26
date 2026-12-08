import { Link } from 'react-router-dom';
import MoviePoster from './MoviePoster';

export default function MovieCard({ movie, className = '' }) {
  if (!movie) return null;

  const rawRating = movie.imdb?.rating;
  const hasImdbRating = typeof rawRating === 'number' && Number.isFinite(rawRating);
  const hasYear = typeof movie.year === 'number' && Number.isFinite(movie.year);
  const visibleGenres = Array.isArray(movie.genres)
    ? movie.genres.filter((g) => typeof g === 'string' && g.trim()).slice(0, 2)
    : [];

  return (
    <Link
      to={`/movie/${movie.id}`}
      className={`group relative block flex-shrink-0 overflow-hidden rounded-xl bg-[#1c1c24] ring-1 ring-white/5 transition-transform duration-300 ease-out hover:z-20 hover:scale-105 hover:shadow-[0_18px_40px_rgba(0,0,0,0.75)] hover:ring-[#e50914]/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-[#e50914] ${className}`}
    >
      <div className="relative aspect-[2/3] w-full overflow-hidden bg-[#14141a]">
        <MoviePoster
          src={movie.poster}
          title={movie.title}
          year={hasYear ? movie.year : null}
          className="h-full w-full"
        />

        {/* Badge IMDb en esquina superior solo si existe rating válido */}
        {hasImdbRating && (
          <div className="absolute right-2 top-2 z-10 flex items-center gap-1 rounded-md bg-black/80 px-2 py-0.5 text-[11px] font-bold text-amber-400 backdrop-blur-sm ring-1 ring-amber-400/30">
            <span className="tracking-tight text-amber-300">IMDb</span>
            <span>{rawRating.toFixed(1)}</span>
          </div>
        )}

        {/* Overlay informativo al hacer hover */}
        <div className="absolute inset-0 flex flex-col justify-end bg-gradient-to-t from-black via-black/75 to-transparent p-3.5 opacity-0 transition-opacity duration-300 group-hover:opacity-100">
          <h3 className="line-clamp-2 text-sm font-bold leading-tight text-white">
            {movie.title}
          </h3>

          {(hasYear || hasImdbRating) && (
            <div className="mt-1.5 flex items-center gap-2 text-xs text-zinc-300">
              {hasYear && <span className="font-medium">{movie.year}</span>}
              {hasImdbRating && (
                <span className="font-semibold text-amber-400">
                  IMDb {rawRating.toFixed(1)}/10
                </span>
              )}
            </div>
          )}

          {visibleGenres.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1">
              {visibleGenres.map((genre) => (
                <span
                  key={genre}
                  className="rounded bg-white/15 px-1.5 py-0.5 text-[10px] font-medium text-zinc-200 backdrop-blur-sm"
                >
                  {genre}
                </span>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Pie compacto fuera del overlay para lectura rápida */}
      <div className="px-3 py-2.5">
        <p className="truncate text-sm font-semibold text-zinc-100 group-hover:text-white">
          {movie.title}
        </p>
        <div className="mt-0.5 flex items-center justify-between text-xs text-zinc-400">
          <span>{hasYear ? movie.year : '—'}</span>
          {visibleGenres[0] && <span className="max-w-[110px] truncate">{visibleGenres[0]}</span>}
        </div>
      </div>
    </Link>
  );
}
