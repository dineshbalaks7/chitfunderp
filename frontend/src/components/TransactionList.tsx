import { useTranslation } from '../language';
import { memo, useState } from 'react';
import { Check, Pencil, Trash2, X } from 'lucide-react';
import type { CollectionEntry, StoreInfo } from '../types';

interface TransactionListProps {
  agentName: string;
  entries: CollectionEntry[];
  stores: StoreInfo[];
  defaultSections?: Record<number, string | null | undefined>;
  onUpdate: (entryId: string, patch: { store_id?: number; amount?: number }) => Promise<void>;
  onDelete: (entryId: string) => Promise<void>;
}

const formatINR = (amount: number) =>
  new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 0,
  }).format(amount);

export const TransactionList = memo(function TransactionList({
  agentName,
  entries,
  stores,
  defaultSections,
  onUpdate,
  onDelete,
}: TransactionListProps) {
  const t = useTranslation();
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editStoreId, setEditStoreId] = useState<number>(1);
  const [editAmount, setEditAmount] = useState<string>('');

  const customerTotals = new Map<number, number>();
  for (const entry of entries) {
    customerTotals.set(entry.store_id, (customerTotals.get(entry.store_id) ?? 0) + entry.amount);
  }

  const beginEdit = (entry: CollectionEntry) => {
    setEditingId(entry.id);
    setEditStoreId(entry.store_id);
    setEditAmount(String(entry.amount));
  };

  const cancelEdit = () => {
    setEditingId(null);
  };

  const saveEdit = async (entryId: string) => {
    const num = Number(editAmount);
    if (!Number.isFinite(num) || num <= 0) return;
    await onUpdate(entryId, { store_id: editStoreId, amount: Math.round(num) });
    setEditingId(null);
  };

  return (
    <section className="glass-surface rounded-[24px] overflow-hidden">
      <div className="flex items-center justify-between border-b border-slate-200/60 px-5 py-3.5">
        <h2 className="text-[14px] font-semibold tracking-[-0.01em] text-slate-900">
          {t('Matched Collections')}
        </h2>
        <span className="text-[12px] font-medium text-slate-500 tabular-nums">
          {entries.length} {entries.length === 1 ? t('item') : t('items')}
        </span>
      </div>

      {entries.length === 0 ? (
        <div className="px-5 py-10 text-center">
          <p className="text-[14px] font-medium text-slate-600">{t('No collections detected yet')}</p>
          <p className="mt-1 text-[12px] text-slate-400">
            {t('Entries appear here live as soon as you speak a store name and amount.')}
          </p>
        </div>
      ) : (
        <ul className="divide-y divide-slate-200/55">
          {entries.map((entry) => {
            const customerTotal = customerTotals.get(entry.store_id) ?? entry.amount;
            const isEditing = editingId === entry.id;
            const statusStyle =
              entry.status === 'provisional'
                ? 'bg-sky-50 text-sky-700 border-sky-200/70'
                : entry.status === 'edited'
                  ? 'bg-violet-50 text-violet-700 border-violet-200/70'
                  : 'bg-emerald-50 text-emerald-700 border-emerald-200/70';
            const statusLabel =
              entry.status === 'provisional'
                ? t('Live')
                : entry.status === 'edited'
                  ? t('Edited')
                  : t('Matched');

            return (
              <li
                key={entry.id}
                className="entry-animate px-4 py-3.5 transition-colors hover:bg-white/40 sm:px-5"
              >
                {isEditing ? (
                  <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center">
                    <select
                      value={editStoreId}
                      onChange={(e) => setEditStoreId(Number(e.target.value))}
                      className="flex-1 rounded-xl border border-slate-200 bg-white px-3 py-2 text-[14px] text-slate-900 focus:border-slate-400 focus:outline-none"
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
                      step={1}
                      value={editAmount}
                      onChange={(e) => setEditAmount(e.target.value)}
                      className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-[14px] font-medium text-slate-900 tabular-nums focus:border-slate-400 focus:outline-none sm:w-32"
                    />
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => saveEdit(entry.id)}
                        className="pressable inline-flex h-9 w-9 items-center justify-center rounded-xl bg-slate-900 text-white"
                        aria-label={t("Save edit")}
                      >
                        <Check className="h-4 w-4" />
                      </button>
                      <button
                        type="button"
                        onClick={cancelEdit}
                        className="pressable inline-flex h-9 w-9 items-center justify-center rounded-xl bg-slate-100 text-slate-600"
                        aria-label={t("Cancel edit")}
                      >
                        <X className="h-4 w-4" />
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="truncate text-[15px] font-semibold text-slate-900 dark:text-white">
                          {entry.store_name}
                        </span>
                        {(entry.section || defaultSections?.[entry.store_id]) && (
                          <span className="inline-flex items-center rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-semibold text-indigo-700 border border-indigo-200/70 dark:bg-indigo-500/15 dark:text-indigo-300 dark:border-indigo-400/20">
                            {t('Group')} {entry.section || defaultSections?.[entry.store_id]}
                          </span>
                        )}
                        {entry.confidence === 'fuzzy' && (
                          <span className="inline-flex items-center rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-700 border border-amber-200/70 dark:bg-amber-500/15 dark:text-amber-300 dark:border-amber-400/20">
                            {t('Fuzzy')}
                          </span>
                        )}
                        <span
                          className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.03em] ${statusStyle}`}
                        >
                          {statusLabel}
                        </span>
                      </div>
                      <p className="mt-0.5 truncate text-[12px] text-slate-500">
                        {t('Heard “')}{entry.raw_text}”
                        {entry.detection_latency_ms != null && (
                          <span className="ml-2 text-slate-400 tabular-nums">
                            {Math.round(entry.detection_latency_ms)} {t('ms')}
                          </span>
                        )}
                      </p>
                    </div>

                    <div className="flex shrink-0 items-center gap-2">
                      <span className="text-[17px] font-semibold tracking-[-0.02em] text-slate-950 tabular-nums dark:text-white">
                        {formatINR(entry.amount)}
                      </span>
                      <button
                        type="button"
                        onClick={() => beginEdit(entry)}
                        className="pressable flex h-8 w-8 items-center justify-center rounded-full text-slate-400 hover:bg-slate-200/60 hover:text-slate-800"
                        aria-label={t('Edit {0}', entry.store_name)}
                      >
                        <Pencil className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => onDelete(entry.id)}
                        className="pressable flex h-8 w-8 items-center justify-center rounded-full text-slate-400 hover:bg-rose-100 hover:text-rose-600"
                        aria-label={t('Delete {0}', entry.store_name)}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                    <div className="flex w-full flex-wrap items-center justify-between gap-x-3 gap-y-1 text-[12px] text-slate-600 dark:text-slate-300">
                      <span className="tabular-nums">
                        {t('Collected this session')} <strong>{formatINR(customerTotal)}</strong>
                      </span>
                      <span className="break-words">{t('Added by')} {agentName}</span>
                    </div>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
});
