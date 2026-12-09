import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Loader2,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react';
import { fetchAuditLogs, fetchAuditSummary } from '../api/graphql';
import { useApp } from '../context/AppContext';

const LOGS_LIMIT = 20;

const METRIC_FIELDS = [
  ['moviesDeduplicated', 'movies_deduplicated'],
  ['yearsNormalized', 'years_normalized'],
  ['runtimesNormalized', 'runtimes_normalized'],
  ['genresNormalized', 'genres_normalized'],
  ['imdbRatingsFixed', 'imdb_ratings_fixed'],
  ['titlesTrimmed', 'titles_trimmed'],
  ['spamReviewsPurged', 'spam_reviews_purged'],
  ['outOfRangeRatingsFixed', 'out_of_range_ratings_fixed'],
  ['datesNormalized', 'dates_normalized'],
  ['orphanReviewsDeleted', 'orphan_reviews_deleted'],
  ['duplicateVotesResolved', 'duplicate_votes_resolved'],
  ['ratingsImputedByLlm', 'ratings_imputed_by_llm'],
];

const AUDIT_ACTIONS = [
  'deduplicated',
  'normalized',
  'purged',
  'orphan_deleted',
  'llm_imputed',
];

function formatValue(val) {
  if (val === null || val === undefined) return 'null';
  if (typeof val === 'string') return val.length > 80 ? `${val.slice(0, 80)}…` : val;
  try {
    const serialized = JSON.stringify(val);
    return serialized.length > 80 ? `${serialized.slice(0, 80)}…` : serialized;
  } catch {
    return String(val);
  }
}

function formatTimestamp(iso) {
  if (!iso) return '—';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString();
}

export default function AuditPage() {
  const { systemStatus, t } = useApp();

  const [summary, setSummary] = useState(null);
  const [logsPageData, setLogsPageData] = useState({
    items: [],
    total: 0,
    page: 1,
    limit: LOGS_LIMIT,
  });
  const [collectionFilter, setCollectionFilter] = useState('');
  const [actionFilter, setActionFilter] = useState('');
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const loadAuditData = useCallback(
    async (signal) => {
      setLoading(true);
      setError(null);
      try {
        const [summaryResult, logsResult] = await Promise.all([
          fetchAuditSummary({ signal }),
          fetchAuditLogs(
            {
              collection: collectionFilter || null,
              action: actionFilter || null,
              page,
              limit: LOGS_LIMIT,
            },
            { signal },
          ),
        ]);
        if (signal?.aborted) return;
        setSummary(summaryResult);
        setLogsPageData(logsResult);
      } catch (err) {
        if (err?.name === 'AbortError') return;
        setError(t('audit.loadError'));
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [collectionFilter, actionFilter, page, t],
  );

  useEffect(() => {
    const controller = new AbortController();
    loadAuditData(controller.signal);
    return () => controller.abort();
  }, [loadAuditData]);

  const totalPages = Math.max(1, Math.ceil((logsPageData.total || 0) / LOGS_LIMIT));

  return (
    <main className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-10">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link
          to="/"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-zinc-400 transition-colors hover:text-white sm:text-sm"
        >
          <ArrowLeft className="h-4 w-4" />
          {t('audit.backHome')}
        </Link>

        <button
          type="button"
          onClick={() => loadAuditData()}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-[#14141a] px-3 py-1.5 text-xs font-medium text-zinc-200 transition-colors hover:border-white/25 hover:text-white disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          {t('audit.refresh')}
        </button>
      </div>

      <div className="mt-5 flex items-center gap-3">
        <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-[#e50914]/15 text-[#e50914]">
          <ShieldCheck className="h-6 w-6" />
        </div>
        <div>
          <h1 className="text-2xl font-extrabold text-white">{t('audit.title')}</h1>
          <p className="text-sm text-zinc-400">{t('audit.subtitle')}</p>
        </div>
      </div>

      <section className="mt-6 rounded-2xl border border-white/10 bg-[#14141a] p-6">
        <h2 className="text-sm font-semibold uppercase tracking-wider text-zinc-400">
          {t('audit.statusCardTitle')}
        </h2>

        <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-3">
          <div className="rounded-xl border border-white/10 bg-[#0b0b0f] p-4">
            <span className="text-xs text-zinc-400">{t('system.stateLabel')}</span>
            <p className="mt-1 flex items-center gap-2 text-lg font-bold text-white">
              {systemStatus.ready ? (
                <CheckCircle2 className="h-5 w-5 text-emerald-400" />
              ) : (
                <Clock className="h-5 w-5 text-amber-400" />
              )}
              {systemStatus.state}
            </p>
          </div>

          <div className="rounded-xl border border-white/10 bg-[#0b0b0f] p-4">
            <span className="text-xs text-zinc-400">{t('audit.dataCleaned')}</span>
            <p className="mt-1 text-lg font-bold text-white">
              {systemStatus.dataCleaned ? t('audit.yes') : t('audit.no')}
            </p>
          </div>

          <div className="rounded-xl border border-white/10 bg-[#0b0b0f] p-4">
            <span className="text-xs text-zinc-400">{t('audit.recommenderReady')}</span>
            <p className="mt-1 text-lg font-bold text-white">
              {systemStatus.recommenderReady ? t('audit.yes') : t('audit.no')}
            </p>
          </div>
        </div>
      </section>

      {error && (
        <div className="mt-6 flex items-center gap-2 rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-sm text-red-200">
          <AlertCircle className="h-4 w-4 flex-shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <section className="mt-6 rounded-2xl border border-white/10 bg-[#14141a] p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-zinc-400">
            {t('audit.summaryTitle')}
          </h2>
          {summary && (
            <div className="flex flex-wrap gap-4 text-xs text-zinc-400">
              <span>
                {t('audit.startedAt')}: <strong className="text-zinc-200">{formatTimestamp(summary.startedAt)}</strong>
              </span>
              <span>
                {t('audit.finishedAt')}: <strong className="text-zinc-200">{formatTimestamp(summary.finishedAt)}</strong>
              </span>
            </div>
          )}
        </div>

        <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
          {METRIC_FIELDS.map(([key, label]) => (
            <div key={key} className="rounded-xl border border-white/10 bg-[#0b0b0f] p-3.5">
              <span className="block truncate text-[11px] font-mono text-zinc-400">{label}</span>
              <p className="mt-1 text-xl font-bold text-white">
                {summary?.metrics?.[key] ?? 0}
              </p>
            </div>
          ))}
        </div>
      </section>

      <section className="mt-6 rounded-2xl border border-white/10 bg-[#14141a] p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold uppercase tracking-wider text-zinc-400">
              {t('audit.logsTitle')}
            </h2>
            <p className="mt-0.5 text-xs text-zinc-500">
              {t('audit.totalLogs', { total: logsPageData.total })}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={collectionFilter}
              onChange={(e) => {
                setCollectionFilter(e.target.value);
                setPage(1);
              }}
              className="rounded-lg border border-white/10 bg-[#0b0b0f] px-3 py-1.5 text-xs text-zinc-200 focus:border-[#e50914] focus:outline-none"
            >
              <option value="">{t('audit.allCollections')}</option>
              <option value="movies">movies</option>
              <option value="reviews">reviews</option>
            </select>

            <select
              value={actionFilter}
              onChange={(e) => {
                setActionFilter(e.target.value);
                setPage(1);
              }}
              className="rounded-lg border border-white/10 bg-[#0b0b0f] px-3 py-1.5 text-xs text-zinc-200 focus:border-[#e50914] focus:outline-none"
            >
              <option value="">{t('audit.allActions')}</option>
              {AUDIT_ACTIONS.map((act) => (
                <option key={act} value={act}>
                  {act}
                </option>
              ))}
            </select>
          </div>
        </div>

        {loading ? (
          <div className="mt-6 flex items-center justify-center py-10 text-zinc-400">
            <Loader2 className="h-5 w-5 animate-spin text-[#e50914]" />
          </div>
        ) : logsPageData.items.length === 0 ? (
          <p className="mt-6 py-8 text-center text-sm text-zinc-400">{t('audit.emptyLogs')}</p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs text-zinc-300">
              <thead className="border-b border-white/10 text-[11px] uppercase text-zinc-400">
                <tr>
                  <th className="py-2 pr-3">Collection</th>
                  <th className="py-2 pr-3">Action</th>
                  <th className="py-2 pr-3">Field</th>
                  <th className="py-2 pr-3">Document</th>
                  <th className="py-2 pr-3">Before → After</th>
                  <th className="py-2 pr-3">Reason</th>
                  <th className="py-2">Model</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/5">
                {logsPageData.items.map((log) => (
                  <tr key={log.id} className="align-top hover:bg-white/[0.02]">
                    <td className="py-2.5 pr-3 font-mono text-zinc-300">{log.collection}</td>
                    <td className="py-2.5 pr-3">
                      <span className="rounded bg-white/10 px-1.5 py-0.5 font-mono text-[11px] text-zinc-200">
                        {log.action}
                      </span>
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-zinc-400">{log.field}</td>
                    <td className="py-2.5 pr-3 font-mono text-[11px] text-zinc-500">
                      {log.documentId}
                    </td>
                    <td className="max-w-xs py-2.5 pr-3 font-mono text-[11px] text-zinc-300">
                      <span className="text-red-300/80">{formatValue(log.before)}</span>
                      <span className="mx-1 text-zinc-500">→</span>
                      <span className="text-emerald-300/90">{formatValue(log.after)}</span>
                    </td>
                    <td className="max-w-xs py-2.5 pr-3 text-zinc-300">{log.reason}</td>
                    <td className="py-2.5 font-mono text-[11px] text-zinc-400">
                      {log.model || '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {totalPages > 1 && (
          <div className="mt-4 flex items-center justify-between border-t border-white/10 pt-4 text-xs text-zinc-400">
            <span>{t('explore.pageInfo', { page, totalPages })}</span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={page <= 1 || loading}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="inline-flex items-center gap-1 rounded-lg border border-white/10 bg-[#0b0b0f] px-2.5 py-1 text-zinc-200 hover:border-white/25 disabled:opacity-40"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                {t('explore.previous')}
              </button>
              <button
                type="button"
                disabled={page >= totalPages || loading}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="inline-flex items-center gap-1 rounded-lg border border-white/10 bg-[#0b0b0f] px-2.5 py-1 text-zinc-200 hover:border-white/25 disabled:opacity-40"
              >
                {t('explore.next')}
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )}
      </section>
    </main>
  );
}
