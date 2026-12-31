import { memo, useState } from 'react';
import { AlertCircle, Check, Sparkles, X } from 'lucide-react';
import type { StoreInfo, UnknownEntry } from '../types';

interface UnknownReviewProps {
  unknowns: UnknownEntry[];
  stores: StoreInfo[];
  onResolve: (unknownId: string, storeId: number, amount: number, learnAlias?: boolean) => Promise<void>;
  onDismiss: (unknownId: string) => Promise<void>;
}

export const UnknownReview = memo(function UnknownReview({
  unknowns,
  stores,
  onResolve,
  onDismiss,
}: UnknownReviewProps) {
  const [selectedStore, setSelectedStore] = useState<Record<string, number>>({});
  const [enteredAmount, setEnteredAmount] = useState<Record<string, string>>({});
  const [learnFlags, setLearnFlags] = useState<Record<string, boolean>>({});

  if (unknowns.length === 0) return null;

  return (
    <section className="glass-surface rounded-[24px] border-amber-200/70 overflow-hidden dark:border-amber-500/25">
      <div className="flex items-center justify-between border-b border-amber-200/60 bg-amber-50/50 px-5 py-3 dark:border-amber-500/20 dark:bg-amber-500/10">
        <div className="flex items-center gap-2 text-[13px] font-semibold text-amber-800 dark:text-amber-300">
          <AlertCircle className="h-4 w-4" />
          Needs Review
        </div>
        <span className="text-[12px] font-medium text-amber-700 dark:text-amber-300 tabular-nums">
          {unknowns.length} {unknowns.length === 1 ? 'item' : 'items'}
        </span>
      </div>

      <ul className="divide-y divide-amber-100/80 dark:divide-white/5">
        {unknowns.map((unk) => {
          const candidates = unk.candidates ?? [];
          const isGroupConflict = candidates.length > 1;
          const storeId = selectedStore[unk.id] ?? candidates[0]?.store_id ?? stores[0]?.id ?? 1;
          const amountStr = enteredAmount[unk.id] ?? (unk.amount != null ? String(unk.amount) : '');
          const canLearn =
            !isGroupConflict &&
            Boolean(unk.spoken_name) &&
            unk.spoken_name.toLowerCase() !== 'unassigned' &&
            !/^\d+$/.test(unk.spoken_name.trim());
          const shouldLearn = learnFlags[unk.id] ?? canLearn;

          return (
            <li key={unk.id} className="px-4 py-3.5 sm:px-5 space-y-2.5">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="text-[14px] font-semibold text-slate-900 dark:text-white">
                    “{unk.raw_text}”
                  </p>
                  <p className="text-[12px] text-amber-700 dark:text-amber-300">{unk.reason}</p>
                </div>
                <button
                  type="button"
                  onClick={() => onDismiss(unk.id)}
                  className="pressable flex h-7 w-7 items-center justify-center rounded-full text-slate-400 hover:bg-slate-200/60 hover:text-slate-700 dark:hover:bg-white/10"
                  aria-label="Dismiss unknown entry"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>

              {/* 1-tap Group Disambiguation buttons when same name exists in multiple groups */}
              {isGroupConflict && (
                <div className="flex flex-wrap gap-2">
                  {candidates.map((cand) => (
                    <button
                      key={cand.store_id}
                      type="button"
                      onClick={() => {
                        const amt = Number(amountStr);
                        if (Number.isFinite(amt) && amt > 0) {
                          onResolve(unk.id, cand.store_id, Math.round(amt), false);
                        }
                      }}
                      className="pressable inline-flex items-center gap-1.5 rounded-full border border-indigo-200 bg-indigo-50 px-3.5 py-1.5 text-[12px] font-semibold text-indigo-800 hover:bg-indigo-100 dark:border-indigo-400/30 dark:bg-indigo-500/20 dark:text-indigo-200"
                    >
                      <span>{cand.store_name}</span>
                      {cand.section && (
                        <span className="rounded-full bg-indigo-600 px-1.5 py-0.5 text-[10px] font-bold text-white">
                          Group {cand.section}
                        </span>
                      )}
                    </button>
                  ))}
                </div>
              )}

              <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                <select
                  value={storeId}
                  onChange={(e) =>
                    setSelectedStore((prev) => ({ ...prev, [unk.id]: Number(e.target.value) }))
                  }
                  className="flex-1 rounded-xl border border-slate-200 bg-white px-3 py-2 text-[13px] text-slate-900 focus:border-slate-400 focus:outline-none dark:border-white/15 dark:bg-slate-900 dark:text-white"
                >
                  {stores.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </select>
                <input
                  type="number"
                  min={1}
                  placeholder="Amount"
                  value={amountStr}
                  onChange={(e) =>
                    setEnteredAmount((prev) => ({ ...prev, [unk.id]: e.target.value }))
                  }
                  className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-[13px] text-slate-900 tabular-nums focus:border-slate-400 focus:outline-none sm:w-28 dark:border-white/15 dark:bg-slate-900 dark:text-white"
                />
                <button
                  type="button"
                  onClick={() => {
                    const amt = Number(amountStr);
                    if (Number.isFinite(amt) && amt > 0) {
                      onResolve(unk.id, storeId, Math.round(amt), canLearn && shouldLearn);
                    }
                  }}
                  className="pressable inline-flex items-center justify-center gap-1 rounded-xl bg-slate-900 px-3.5 py-2 text-[13px] font-medium text-white dark:bg-white dark:text-slate-900"
                >
                  <Check className="h-3.5 w-3.5" />
                  Assign
                </button>
              </div>

              {canLearn && (
                <label className="inline-flex cursor-pointer items-center gap-1.5 text-[11px] font-medium text-slate-600 dark:text-slate-300">
                  <input
                    type="checkbox"
                    checked={shouldLearn}
                    onChange={(e) =>
                      setLearnFlags((prev) => ({ ...prev, [unk.id]: e.target.checked }))
                    }
                    className="rounded border-slate-300"
                  />
                  <Sparkles className="h-3 w-3 text-indigo-500" />
                  Remember “{unk.spoken_name}” for future recordings
                </label>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
});
