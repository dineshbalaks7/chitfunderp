import { useTranslation } from '../language';
import { memo } from 'react';
import { Wifi, WifiOff, RefreshCw } from 'lucide-react';
import type { ConnectionState } from '../types';

interface HeaderProps {
  connectionState: ConnectionState;
  sarvamConfigured: boolean;
  sarvamModel: string;
}

export const Header = memo(function Header({
  connectionState,
  sarvamConfigured,
  sarvamModel,
}: HeaderProps) {
  const t = useTranslation();
  const statusConfig = {
    connected: {
      label: t('Connected'),
      dot: 'bg-emerald-500',
      icon: Wifi,
      tone: 'text-emerald-700 bg-emerald-50/80 border-emerald-200/70',
    },
    connecting: {
      label: t('Connecting'),
      dot: 'bg-amber-500',
      icon: RefreshCw,
      tone: 'text-amber-700 bg-amber-50/80 border-amber-200/70',
    },
    reconnecting: {
      label: t('Reconnecting'),
      dot: 'bg-amber-500',
      icon: RefreshCw,
      tone: 'text-amber-700 bg-amber-50/80 border-amber-200/70',
    },
    disconnected: {
      label: t('Offline'),
      dot: 'bg-rose-500',
      icon: WifiOff,
      tone: 'text-rose-700 bg-rose-50/80 border-rose-200/70',
    },
  }[connectionState];

  const Icon = statusConfig.icon;

  return (
    <header className="flex items-center justify-between gap-3 pt-2 pb-1">
      <div className="min-w-0">
        <div className="flex items-center gap-2">
          <div className="h-10 w-10 shrink-0 overflow-hidden rounded-2xl bg-white p-0.5 shadow-sm ring-1 ring-slate-200/70">
            <img
              src="/logo.jpg"
              alt={t("Sivalingam Chit Funds")}
              className="h-full w-full object-contain"
            />
          </div>
          <div className="min-w-0">
            <h1 className="truncate text-[17px] font-semibold tracking-[-0.02em] text-slate-900">
              {t('Sivalingam Chit Funds')}
            </h1>
            <p className="truncate text-[12px] text-slate-500">
              {t('Voice Collection Engine ·')} {sarvamConfigured ? sarvamModel : t('Key not set')}
            </p>
          </div>
        </div>
      </div>

      <div
        className={`inline-flex shrink-0 items-center gap-1.5 rounded-full border px-3 py-1.5 text-[12px] font-medium ${statusConfig.tone}`}
        aria-live="polite"
      >
        <span className={`h-1.5 w-1.5 rounded-full ${statusConfig.dot}`} />
        <Icon className={`h-3.5 w-3.5 ${connectionState === 'reconnecting' || connectionState === 'connecting' ? 'animate-spin' : ''}`} />
        <span className="hidden sm:inline">{statusConfig.label}</span>
      </div>
    </header>
  );
});
