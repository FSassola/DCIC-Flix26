import { useRef } from 'react';
import { Link } from 'react-router-dom';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import MovieCard from './MovieCard';

export default function MovieRow({
  title,
  subtitle,
  movies = [],
  seeAllTo = null,
  seeAllLabel = '',
  emptyMessage = null,
}) {
  const scrollerRef = useRef(null);

  const scrollByAmount = (direction) => {
    const el = scrollerRef.current;
    if (!el) return;
    const distance = Math.max(el.clientWidth * 0.75, 320);
    el.scrollBy({
      left: direction === 'left' ? -distance : distance,
      behavior: 'smooth',
    });
  };

  return (
    <section className="relative">
      <div className="mb-1 flex items-end justify-between gap-4 px-4 sm:px-6 lg:px-10">
        <div>
          <h2 className="text-lg font-bold tracking-tight text-white sm:text-xl lg:text-2xl">
            {title}
          </h2>
          {subtitle && <p className="mt-0.5 text-xs text-zinc-400 sm:text-sm">{subtitle}</p>}
        </div>

        {seeAllTo && seeAllLabel && (
          <Link
            to={seeAllTo}
            className="flex-shrink-0 text-xs font-semibold text-zinc-400 transition-colors hover:text-[#e50914] sm:text-sm"
          >
            {seeAllLabel} →
          </Link>
        )}
      </div>

      {movies.length === 0 ? (
        emptyMessage ? (
          <div className="mx-4 my-4 rounded-xl border border-white/5 bg-[#14141a] px-5 py-6 text-sm text-zinc-400 sm:mx-6 lg:mx-10">
            {emptyMessage}
          </div>
        ) : null
      ) : (
        <div className="group/row relative">
          {/* Flecha izquierda */}
          <button
            type="button"
            onClick={() => scrollByAmount('left')}
            aria-label="Scroll left"
            className="absolute left-2 top-1/2 z-30 hidden h-11 w-11 -translate-y-1/2 items-center justify-center rounded-full border border-white/10 bg-black/75 text-white opacity-0 shadow-lg backdrop-blur-md transition-all hover:scale-105 hover:bg-[#e50914] group-hover/row:opacity-100 md:flex"
          >
            <ChevronLeft className="h-6 w-6" />
          </button>

          {/* Contenedor horizontal con padding vertical generoso (py-6) para evitar recorte en hover:scale-105 */}
          <div
            ref={scrollerRef}
            className="no-scrollbar flex gap-4 overflow-x-auto scroll-smooth px-4 py-6 sm:px-6 lg:px-10"
          >
            {movies.map((movie) => (
              <MovieCard
                key={movie.id}
                movie={movie}
                className="w-[155px] sm:w-[178px] md:w-[192px]"
              />
            ))}
          </div>

          {/* Flecha derecha */}
          <button
            type="button"
            onClick={() => scrollByAmount('right')}
            aria-label="Scroll right"
            className="absolute right-2 top-1/2 z-30 hidden h-11 w-11 -translate-y-1/2 items-center justify-center rounded-full border border-white/10 bg-black/75 text-white opacity-0 shadow-lg backdrop-blur-md transition-all hover:scale-105 hover:bg-[#e50914] group-hover/row:opacity-100 md:flex"
          >
            <ChevronRight className="h-6 w-6" />
          </button>
        </div>
      )}
    </section>
  );
}
