import { useTranslation } from '../language';
import { memo, useMemo, useState } from 'react';
import { AlertCircle, Check, ChevronDown, Search, Sparkles, X } from 'lucide-react';
import type { StoreInfo, UnknownCandidate, UnknownEntry } from '../types';

interface UnknownReviewProps {
  unknowns: UnknownEntry[];
  stores: StoreInfo[];
  storeSections?: Record<number, string | null | undefined>;
  onResolve: (unknownId: string, storeId: number, amount: number, learnAlias?: boolean) => Promise<void>;
  onDismiss: (unknownId: string) => Promise<void>;
}

function SearchableCustomerPicker({
  stores,
  storeSections,
  candidates,
  selectedId,
  onSelect,
}: {
  stores: StoreInfo[];
  storeSections?: Record<number, string | null | undefined>;
  candidates: UnknownCandidate[];
  selectedId: number;
  onSelect: (id: number) => void;
}) {
  const t = useTranslation();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');

  const candidateIds = useMemo(() => new Set(candidates.map((c) => c.store_id)), [candidates]);

  const selectedStore = useMemo(
    () => stores.find((s) => s.id === selectedId),
    [stores, selectedId],
  );
  const selectedSection = storeSections?.[selectedId] ?? candidates.find((c) => c.store_id === selectedId)?.section;

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = q
      ? stores.filter((s) => {
          const sec = (storeSections?.[s.id] ?? '').toLowerCase();
          return (
            s.name.toLowerCase().includes(q) ||
            sec.includes(q) ||
            `group ${sec}`.includes(q) ||
            `${t('Group')} ${sec}`.includes(q) ||
            s.aliases.some((a) => a.toLowerCase().includes(q))
          );
        })
      : stores;

    // Float closest speech matches to the top when no search query is entered
    if (!q && candidateIds.size > 0) {
      const top = candidates
        .map((c) => list.find((s) => s.id === c.store_id))
        .filter((s): s is StoreInfo => Boolean(s));
      const rest = list.filter((s) => !candidateIds.has(s.id));
      return [...top, ...rest];
    }
    return list;
  }, [query, stores, storeSections, candidates, candidateIds, t]);

  return (
    <div className="relative flex-1">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2 text-left text-[13px] text-slate-900 focus:border-slate-400 focus:outline-none dark:border-white/15 dark:bg-slate-900 dark:text-white"
      >
        <span className="flex min-w-0 items-center gap-2">
          <span className="truncate font-medium">{selectedStore?.name ?? t('Select customer...')}</span>
          {selectedSection && (
            <span className="shrink-0 rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-semibold text-indigo-700 dark:bg-indigo-500/20 dark:text-indigo-300">
              {t('Group')} {selectedSection}
            </span>
          )}
        </span>
        <ChevronDown className="h-4 w-4 shrink-0 text-slate-400" />
      </button>

      {open && (
        <div className="absolute right-0 left-0 z-40 mt-1.5 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl dark:border-white/15 dark:bg-slate-900">
          <div className="flex items-center gap-2 border-b border-slate-100 px-3 py-2 dark:border-white/10">
            <Search className="h-3.5 w-3.5 shrink-0 text-slate-400" />
            <input
              type="text"
              autoFocus
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t("Search name, alias, or group...")}
              className="w-full bg-transparent text-[13px] text-slate-900 focus:outline-none dark:text-white"
            />
            {query && (
              <button type="button" onClick={() => setQuery('')} className="text-slate-400 hover:text-slate-600">
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
          <ul className="max-h-56 overflow-y-auto py-1">
            {filtered.length === 0 ? (
              <li className="px-3 py-3 text-center text-[12px] text-slate-400">{t('No matching customers')}</li>
            ) : (
              filtered.map((s) => {
                const sec = storeSections?.[s.id];
                const isSuggested = candidateIds.has(s.id);
                const isSelected = s.id === selectedId;
                return (
                  <li key={s.id}>
                    <button
                      type="button"
                      onClick={() => {
                        onSelect(s.id);
                        setOpen(false);
                        setQuery('');
                      }}
                      className={`flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-[13px] transition-colors ${
                        isSelected
                          ? 'bg-slate-100 font-semibold text-slate-900 dark:bg-white/10 dark:text-white'
                          : 'text-slate-700 hover:bg-slate-50 dark:text-slate-200 dark:hover:bg-white/5'
                      }`}
                    >
                      <span className="flex min-w-0 items-center gap-2">
                        <span className="truncate">{s.name}</span>
                        {isSuggested && (
                          <span className="shrink-0 rounded-full bg-amber-100 px-1.5 py-0.5 text-[9px] font-semibold text-amber-800 uppercase dark:bg-amber-500/20 dark:text-amber-300">
                            {t('Close')}
                          </span>
                        )}
                      </span>
                      {sec && (
                        <span className="shrink-0 rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-semibold text-indigo-700 dark:bg-indigo-500/20 dark:text-indigo-300">
                          {t('Group')} {sec}
                        </span>
                      )}
                    </button>
                  </li>
                );
              })
            )}
          </ul>
        </div>
      )}
    </div>
  );
}

export const UnknownReview = memo(function UnknownReview({
  unknowns,
  stores,
  storeSections,
  onResolve,
  onDismiss,
}: UnknownReviewProps) {
  const t = useTranslation();
  const [selectedStore, setSelectedStore] = useState<Record<string, number>>({});
  const [enteredAmount, setEnteredAmount] = useState<Record<string, string>>({});
  const [learnFlags, setLearnFlags] = useState<Record<string, boolean>>({});

  if (unknowns.length === 0) return null;

  return (
    <section className="glass-surface rounded-[24px] border-amber-200/70 dark:border-amber-500/25">
      <div className="flex items-center justify-between rounded-t-[24px] border-b border-amber-200/60 bg-amber-50/50 px-5 py-3 dark:border-amber-500/20 dark:bg-amber-500/10">
        <div className="flex items-center gap-2 text-[13px] font-semibold text-amber-800 dark:text-amber-300">
          <AlertCircle className="h-4 w-4" />
          {t('Needs Review')}
        </div>
        <span className="text-[12px] font-medium text-amber-700 dark:text-amber-300 tabular-nums">
          {unknowns.length} {unknowns.length === 1 ? t('item') : t('items')}
        </span>
      </div>

      <ul className="divide-y divide-amber-100/80 dark:divide-white/5">
        {unknowns.map((unk) => {
          const candidates = unk.candidates ?? [];
          const isGroupConflict =
            candidates.length > 1 && unk.reason.toLowerCase().includes('multiple groups');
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
                  aria-label={t("Dismiss unknown entry")}
                >
                  <X className="h-4 w-4" />
                </button>
              </div>

              {/* 1-tap Closest Match / Group Confirmation chips */}
              {candidates.length > 0 && (
                <div className="space-y-1">
                  <p className="text-[11px] font-medium text-slate-500 dark:text-slate-400">
                    {isGroupConflict ? t('Select matching group:') : t('Closest matches:')}
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {candidates.map((cand) => (
                      <button
                        key={cand.store_id}
                        type="button"
                        onClick={() => {
                          const amt = Number(amountStr);
                          if (Number.isFinite(amt) && amt > 0) {
                            onResolve(unk.id, cand.store_id, Math.round(amt), canLearn && shouldLearn);
                          } else {
                            setSelectedStore((prev) => ({ ...prev, [unk.id]: cand.store_id }));
                          }
                        }}
                        className="pressable inline-flex items-center gap-1.5 rounded-full border border-indigo-200 bg-indigo-50 px-3 py-1 text-[12px] font-semibold text-indigo-800 hover:bg-indigo-100 dark:border-indigo-400/30 dark:bg-indigo-500/20 dark:text-indigo-200"
                      >
                        <span>{cand.store_name}</span>
                        {cand.section && (
                          <span className="rounded-full bg-indigo-600 px-1.5 py-0.5 text-[10px] font-bold text-white">
                            {t('Group')} {cand.section}
                          </span>
                        )}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                <SearchableCustomerPicker
                  stores={stores}
                  storeSections={storeSections}
                  candidates={candidates}
                  selectedId={storeId}
                  onSelect={(id) => setSelectedStore((prev) => ({ ...prev, [unk.id]: id }))}
                />
                <input
                  type="number"
                  min={1}
                  placeholder={t("Amount")}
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
                  {t('Assign')}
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
                  {t('Remember “')}{unk.spoken_name}{t('” for future recordings')}
                </label>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
});
