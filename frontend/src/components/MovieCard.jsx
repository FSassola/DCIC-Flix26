import { Link } from 'react-router-dom';
import { Star } from 'lucide-react';
import MoviePoster from './MoviePoster';

export default function MovieCard({ movie, className = '' }) {
  if (!movie) return null;

  const rating = movie.imdb?.rating;
  const visibleGenres = Array.isArray(movie.genres) ? movie.genres.slice(0, 2) : [];

  return (
    <Link
      to={`/movie/${movie.id}`}
      className={`group relative block flex-shrink-0 overflow-hidden rounded-xl bg-[#1c1c24] ring-1 ring-white/5 transition-transform duration-300 ease-out hover:z-20 hover:scale-105 hover:shadow-[0_18px_40px_rgba(0,0,0,0.75)] hover:ring-[#e50914]/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-[#e50914] ${className}`}
    >
      <div className="relative aspect-[2/3] w-full overflow-hidden bg-[#14141a]">
        <MoviePoster
          src={movie.poster}
          title={movie.title}
          year={movie.year}
          className="h-full w-full"
        />

        {/* Badge de rating IMDb siempre visible en esquina superior si existe */}
        {typeof rating === 'number' && (
          <div className="absolute right-2 top-2 z-10 flex items-center gap-1 rounded-md bg-black/75 px-2 py-0.5 text-xs font-semibold text-amber-400 backdrop-blur-sm ring-1 ring-white/10">
            <Star className="h-3 w-3 fill-amber-400 text-amber-400" />
            <span>{rating.toFixed(1)}</span>
          </div>
        )}

        {/* Overlay informativo al hacer hover */}
        <div className="absolute inset-0 flex flex-col justify-end bg-gradient-to-t from-black via-black/75 to-transparent p-3.5 opacity-0 transition-opacity duration-300 group-hover:opacity-100">
          <h3 className="line-clamp-2 text-sm font-bold leading-tight text-white">
            {movie.title}
          </h3>

          <div className="mt-1.5 flex items-center gap-2 text-xs text-zinc-300">
            {movie.year && <span className="font-medium">{movie.year}</span>}
            {typeof rating === 'number' && (
              <span className="inline-flex items-center gap-0.5 text-amber-400 font-semibold">
                <Star className="h-3 w-3 fill-amber-400" />
                {rating.toFixed(1)}
              </span>
            )}
          </div>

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
          <span>{movie.year || '—'}</span>
          {visibleGenres[0] && <span className="truncate max-w-[110px]">{visibleGenres[0]}</span>}
        </div>
      </div>
    </Link>
  );
}
