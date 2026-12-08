import { AlertCircle, CheckCircle2, Info, X } from 'lucide-react';
import { useApp } from '../context/AppContext';

const STYLE_MAP = {
  success: {
    container: 'border-emerald-500/35 bg-[#121e19]/95 text-emerald-100',
    icon: CheckCircle2,
    iconColor: 'text-emerald-400',
  },
  error: {
    container: 'border-red-500/40 bg-[#221215]/95 text-red-100',
    icon: AlertCircle,
    iconColor: 'text-red-400',
  },
  info: {
    container: 'border-white/15 bg-[#1c1c24]/95 text-zinc-100',
    icon: Info,
    iconColor: 'text-sky-400',
  },
};

export default function ToastContainer() {
  const { toasts, removeToast } = useApp();

  if (toasts.length === 0) return null;

  return (
    <div
      aria-live="polite"
      className="pointer-events-none fixed bottom-5 right-5 z-50 flex w-full max-w-sm flex-col gap-2.5 px-4 sm:px-0"
    >
      {toasts.map((toast) => {
        const style = STYLE_MAP[toast.type] || STYLE_MAP.info;
        const Icon = style.icon;
        return (
          <div
            key={toast.id}
            role="status"
            className={`pointer-events-auto flex items-start gap-3 rounded-xl border px-4 py-3.5 text-sm shadow-2xl backdrop-blur-md transition-all ${style.container}`}
          >
            <Icon className={`mt-0.5 h-5 w-5 flex-shrink-0 ${style.iconColor}`} />
            <p className="flex-1 leading-snug">{toast.message}</p>
            <button
              type="button"
              onClick={() => removeToast(toast.id)}
              aria-label="Close notification"
              className="rounded-md p-0.5 text-zinc-400 transition-colors hover:bg-white/10 hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        );
      })}
    </div>
  );
}
