import { useEffect, useState } from 'react';
import { Film } from 'lucide-react';

/**
 * Renderiza el póster de una película con fallback elegante ante URLs vacías o rotas (404).
 */
export default function MoviePoster({
  src,
  title,
  year,
  className = '',
  imgClassName = '',
  compact = false,
}) {
  const [failed, setFailed] = useState(!src);

  useEffect(() => {
    setFailed(!src);
  }, [src]);

  if (!src || failed) {
    return (
      <div
        className={`relative flex flex-col items-center justify-center overflow-hidden bg-gradient-to-br from-[#23232f] via-[#171720] to-[#0e0e14] p-4 text-center select-none ${className}`}
        role="img"
        aria-label={title || 'Movie poster'}
      >
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_top_right,rgba(229,9,20,0.22),transparent_55%)]" />
        <div className="relative z-10 flex flex-col items-center gap-2.5">
          <div className="flex h-12 w-12 items-center justify-center rounded-full border border-white/10 bg-white/5 text-[#e50914] shadow-inner">
            <Film className={compact ? 'h-5 w-5' : 'h-6 w-6'} />
          </div>
          <p
            className={`font-semibold leading-snug text-zinc-100 line-clamp-3 ${
              compact ? 'text-xs' : 'text-sm'
            }`}
          >
            {title || 'DCIC-Flix'}
          </p>
          {year && (
            <span className="rounded-full border border-white/10 bg-black/40 px-2.5 py-0.5 text-[11px] font-medium text-zinc-400">
              {year}
            </span>
          )}
        </div>
      </div>
    );
  }

  return (
    <img
      src={src}
      alt={title || 'Movie poster'}
      loading="lazy"
      onError={() => setFailed(true)}
      className={`h-full w-full object-cover ${imgClassName} ${className}`}
    />
  );
}
