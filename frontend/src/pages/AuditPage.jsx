import { Link } from 'react-router-dom';
import { ArrowLeft, CheckCircle2, Clock, ShieldCheck } from 'lucide-react';
import { useApp } from '../context/AppContext';

export default function AuditPage() {
  const { systemStatus, t } = useApp();

  return (
    <main className="mx-auto max-w-4xl px-4 py-10 sm:px-6 lg:px-10">
      <Link
        to="/"
        className="inline-flex items-center gap-1.5 text-xs font-medium text-zinc-400 transition-colors hover:text-white sm:text-sm"
      >
        <ArrowLeft className="h-4 w-4" />
        {t('audit.backHome')}
      </Link>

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
    </main>
  );
}
