export default function SkeletonRow({ count = 7, showTitle = true }) {
  return (
    <section className="px-4 sm:px-6 lg:px-10">
      {showTitle && (
        <div className="mb-2 h-6 w-56 animate-pulse rounded-md bg-white/10" />
      )}
      <div className="flex gap-4 overflow-hidden py-6">
        {Array.from({ length: count }).map((_, idx) => (
          <div
            key={idx}
            className="w-[155px] flex-shrink-0 overflow-hidden rounded-xl bg-[#1c1c24] ring-1 ring-white/5 sm:w-[178px] md:w-[192px]"
          >
            <div className="aspect-[2/3] w-full animate-pulse bg-white/10" />
            <div className="space-y-2 p-3">
              <div className="h-4 w-4/5 animate-pulse rounded bg-white/10" />
              <div className="h-3 w-1/2 animate-pulse rounded bg-white/5" />
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

export function SkeletonGrid({ count = 10 }) {
  return (
    <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
      {Array.from({ length: count }).map((_, idx) => (
        <div
          key={idx}
          className="overflow-hidden rounded-xl bg-[#1c1c24] ring-1 ring-white/5"
        >
          <div className="aspect-[2/3] w-full animate-pulse bg-white/10" />
          <div className="space-y-2 p-3">
            <div className="h-4 w-4/5 animate-pulse rounded bg-white/10" />
            <div className="h-3 w-1/2 animate-pulse rounded bg-white/5" />
          </div>
        </div>
      ))}
    </div>
  );
}
