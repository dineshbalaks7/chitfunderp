import { useTranslation } from '../language';
import { memo } from 'react';
import { CheckCircle2, Trash2 } from 'lucide-react';
import type { SessionSummary } from '../types';

interface SummaryBarProps {
  summary: SessionSummary;
  onClear: () => void;
  onConfirm: () => void;
}

const formatINR = (amount: number) =>
  new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 0,
  }).format(amount);

export const SummaryBar = memo(function SummaryBar({
  summary,
  onClear,
  onConfirm,
}: SummaryBarProps) {
  const t = useTranslation();
  return (
    <section className="glass-surface rounded-[24px] p-4 sm:p-5">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <p className="text-[11px] font-semibold tracking-[0.04em] text-slate-500 uppercase">
            {t('Running Collection Total')}
          </p>
          <div className="mt-0.5 flex items-baseline gap-3">
            <span className="text-[32px] font-semibold tracking-[-0.03em] text-slate-950 tabular-nums">
              {formatINR(summary.total_amount)}
            </span>
            <span className="text-[13px] font-medium text-slate-500 tabular-nums">
              {summary.transaction_count}{' '}
              {summary.transaction_count === 1 ? t('entry') : t('entries')}
              {summary.provisional_count > 0 && t(' · {0} live', summary.provisional_count)}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onClear}
            disabled={summary.transaction_count === 0 && summary.unknown_count === 0}
            className="pressable inline-flex items-center justify-center gap-1.5 rounded-full border border-slate-200/90 bg-white/80 px-4 py-2.5 text-[13px] font-medium text-slate-700 hover:bg-white disabled:cursor-not-allowed disabled:opacity-45"
          >
            <Trash2 className="h-3.5 w-3.5" />
            {t('Clear')}
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={summary.transaction_count === 0 || summary.confirmed}
            className={`pressable inline-flex flex-1 items-center justify-center gap-1.5 rounded-full px-5 py-2.5 text-[13px] font-semibold shadow-sm sm:flex-none disabled:cursor-not-allowed disabled:opacity-50 ${
              summary.confirmed
                ? 'bg-emerald-600 text-white'
                : 'bg-slate-900 text-white hover:bg-slate-800'
            }`}
          >
            <CheckCircle2 className="h-4 w-4" />
            {summary.confirmed ? t('Session Confirmed') : t('Confirm Session')}
          </button>
        </div>
      </div>

      {summary.confirmed && (
        <div className="mt-3 rounded-xl border border-amber-200/80 bg-amber-50/85 px-3.5 py-2 text-[12px] text-amber-800">
          {t('Session confirmed in memory only. Database persistence is scheduled for a later phase — entries are not yet permanently saved.')}
        </div>
      )}
    </section>
  );
});
