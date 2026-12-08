import { AlertTriangle, Loader2 } from 'lucide-react';
import { useApp } from '../context/AppContext';

export default function SystemBanner() {
  const { systemStatus, t } = useApp();

  if (systemStatus.loading || systemStatus.ready) {
    return null;
  }

  const stateLabelMap = {
    CLEANING: t('system.cleaning'),
    INDEXING: t('system.indexing'),
    READY: t('system.ready'),
  };

  const humanState = stateLabelMap[systemStatus.state] || systemStatus.state;

  return (
    <div
      role="status"
      className="border-b border-amber-500/25 bg-gradient-to-r from-amber-500/15 via-[#1c1614] to-amber-500/15 px-4 py-3 text-sm text-amber-100 sm:px-6 lg:px-10"
    >
      <div className="mx-auto flex max-w-7xl flex-col gap-1.5 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-2.5">
          {systemStatus.error ? (
            <AlertTriangle className="h-4 w-4 flex-shrink-0 text-amber-400" />
          ) : (
            <Loader2 className="h-4 w-4 flex-shrink-0 animate-spin text-amber-400" />
          )}
          <span className="font-medium">
            {systemStatus.error ? t('system.connectionError') : t('system.initializing')}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs text-amber-200/85">
          <span className="rounded-full border border-amber-400/30 bg-amber-500/10 px-2.5 py-0.5 font-semibold text-amber-300">
            {t('system.stateLabel')}: {humanState}
          </span>
          <span className="hidden md:inline text-zinc-300">
            {t('system.unavailableBannerNote')}
          </span>
        </div>
      </div>
    </div>
  );
}
