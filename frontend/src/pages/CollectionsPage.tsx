import { useTranslation } from '../language';
import { useCallback, useEffect, useState } from 'react';
import { Check, RotateCcw, X } from 'lucide-react';
import { apiFetch } from '../api';
import type { CollectionRecord } from '../types';

const fmtINR = (val: string) =>
  new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 }).format(
    Number(val) || 0,
  );

export function CollectionsPage({ isAdmin }: { isAdmin: boolean }) {
  const t = useTranslation();
  const [rows, setRows] = useState<CollectionRecord[]>([]);
  const [confirmedTotal, setConfirmedTotal] = useState('0.00');
  const [loading, setLoading] = useState(true);
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [corrTarget, setCorrTarget] = useState<CollectionRecord | null>(null);
  const [corrAmount, setCorrAmount] = useState('');
  const [corrReason, setCorrReason] = useState('');
  const [pendingReqs, setPendingReqs] = useState<Array<{ id: string; collection_id: string; request_type: string; proposed_amount: string | null; reason: string; status: string }>>([]);
  const [msg, setMsg] = useState<string | null>(null);

  const load = useCallback(() => {
    setLoading(true);
    Promise.all([
      apiFetch<{ collections: CollectionRecord[]; confirmed_total: string; pagination: { total: number } }>(
        `/api/collections?page=${page}&page_size=25`,
      ),
      apiFetch<{ requests: Array<{ id: string; collection_id: string; request_type: string; proposed_amount: string | null; reason: string; status: string }> }>(
        '/api/correction-requests?status=pending',
      ),
    ])
      .then(([cRes, rRes]) => {
        setRows(cRes.collections);
        setConfirmedTotal(cRes.confirmed_total);
        setTotal(cRes.pagination.total);
        setPendingReqs(rRes.requests);
      })
      .finally(() => setLoading(false));
  }, [page]);

  useEffect(() => {
    load();
  }, [load]);

  const submitCorrection = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!corrTarget) return;
    await apiFetch('/api/correction-requests', {
      method: 'POST',
      body: JSON.stringify({
        collection_id: corrTarget.id,
        request_type: corrAmount ? t('correct') : t('reverse'),
        proposed_amount: corrAmount ? Number(corrAmount) : null,
        reason: corrReason,
      }),
    });
    setCorrTarget(null);
    setCorrAmount('');
    setCorrReason('');
    setMsg('Correction request submitted for Administrator approval.');
    load();
  };

  const reviewRequest = async (id: string, decision: 'approve' | 'reject') => {
    await apiFetch(`/api/correction-requests/${id}/review`, {
      method: 'POST',
      body: JSON.stringify({ decision, review_notes: `Reviewed by admin: ${decision}` }),
    });
    setMsg(`Correction request ${decision}d.`);
    load();
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-[22px] font-semibold tracking-[-0.02em] text-slate-900 dark:text-white">
            {t('Collection History')}
          </h2>
          <p className="text-[13px] text-slate-500 dark:text-slate-400 tabular-nums">
            {t('Confirmed total:')} <strong className="text-slate-900 dark:text-white">{fmtINR(confirmedTotal)}</strong> · {total} {t('records')}
          </p>
        </div>
      </div>

      {msg && (
        <div className="rounded-2xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-[13px] text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-300">
          {t(msg)}
        </div>
      )}

      {isAdmin && pendingReqs.length > 0 && (
        <section className="glass-surface rounded-3xl border-amber-200/70 overflow-hidden">
          <div className="border-b border-amber-200/50 bg-amber-50/60 px-5 py-3 text-[13px] font-semibold text-amber-800 dark:bg-amber-500/10 dark:text-amber-300">
            {t('Pending Correction / Reversal Approvals (')}{pendingReqs.length})
          </div>
          <ul className="divide-y divide-amber-100/60 dark:divide-white/5">
            {pendingReqs.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3 text-[13px]">
                <div>
                  <p className="font-medium text-slate-900 dark:text-white capitalize">
                    {t(r.request_type)} {r.proposed_amount ? `→ ${fmtINR(r.proposed_amount)}` : ''}
                  </p>
                  <p className="text-[12px] text-slate-500 dark:text-slate-400">{r.reason}</p>
                </div>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => reviewRequest(r.id, 'approve')}
                    className="pressable inline-flex items-center gap-1 rounded-full bg-emerald-600 px-3.5 py-1.5 text-[12px] font-semibold text-white"
                  >
                    <Check className="h-3.5 w-3.5" />
                    {t('Approve')}
                  </button>
                  <button
                    type="button"
                    onClick={() => reviewRequest(r.id, 'reject')}
                    className="pressable inline-flex items-center gap-1 rounded-full bg-slate-200 px-3.5 py-1.5 text-[12px] font-semibold text-slate-700 dark:bg-white/10 dark:text-slate-200"
                  >
                    <X className="h-3.5 w-3.5" />
                    {t('Reject')}
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="glass-surface rounded-3xl overflow-hidden">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-400">{t('Loading collections...')}</div>
        ) : rows.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-400">{t('No collections recorded yet.')}</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[13px]">
              <thead className="bg-slate-50/70 text-[11px] font-semibold tracking-wider text-slate-500 uppercase dark:bg-white/5 dark:text-slate-400">
                <tr>
                  <th className="px-5 py-3">{t('Date')}</th>
                  <th className="px-5 py-3">{t('Store')}</th>
                  <th className="px-5 py-3">{t('Collector')}</th>
                  <th className="px-5 py-3">{t('Source')}</th>
                  <th className="px-5 py-3">{t('Status')}</th>
                  <th className="px-5 py-3 text-right">{t('Amount')}</th>
                  <th className="px-5 py-3 text-right">{t('Action')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200/50 dark:divide-white/5">
                {rows.map((c) => (
                  <tr key={c.id} className="hover:bg-white/40 dark:hover:bg-white/5">
                    <td className="px-5 py-3 tabular-nums text-slate-600 dark:text-slate-300">
                      {c.collection_date}
                    </td>
                    <td className="px-5 py-3 font-medium text-slate-900 dark:text-white">
                      <div className="flex items-center gap-2">
                        <span>{c.store_name}</span>
                        {c.store_section && (
                          <span className="inline-flex items-center rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-semibold text-indigo-700 dark:bg-indigo-500/15 dark:text-indigo-300">
                            {c.store_section}
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="px-5 py-3 text-slate-600 dark:text-slate-300">{c.agent_name}</td>
                    <td className="px-5 py-3 capitalize text-slate-500 dark:text-slate-400">{t(c.source)}</td>
                    <td className="px-5 py-3">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                          c.status === 'confirmed'
                            ? 'bg-emerald-50 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-400'
                            : 'bg-rose-50 text-rose-700 dark:bg-rose-500/15 dark:text-rose-400'
                        }`}
                      >
                        {t(c.status)}
                      </span>
                    </td>
                    <td className="px-5 py-3 text-right font-semibold tabular-nums text-slate-900 dark:text-white">
                      {fmtINR(c.amount)}
                    </td>
                    <td className="px-5 py-3 text-right">
                      {c.status === 'confirmed' && (
                        <button
                          type="button"
                          onClick={() => {
                            setCorrTarget(c);
                            setCorrAmount(c.amount);
                          }}
                          className="pressable inline-flex items-center gap-1 rounded-full border border-slate-200 px-2.5 py-1 text-[11px] font-medium text-slate-600 hover:bg-white dark:border-white/15 dark:text-slate-300"
                        >
                          <RotateCcw className="h-3 w-3" />
                          {t('Correct')}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {total > 25 && (
        <div className="flex items-center justify-end gap-2">
          <button
            type="button"
            disabled={page === 1}
            onClick={() => setPage((p) => p - 1)}
            className="rounded-full border border-slate-200 bg-white px-3.5 py-1.5 text-[12px] disabled:opacity-40 dark:border-white/15 dark:bg-white/10"
          >
            {t('Previous')}
          </button>
          <span className="text-[12px] text-slate-500 tabular-nums">{t('Page')} {page}</span>
          <button
            type="button"
            disabled={page * 25 >= total}
            onClick={() => setPage((p) => p + 1)}
            className="rounded-full border border-slate-200 bg-white px-3.5 py-1.5 text-[12px] disabled:opacity-40 dark:border-white/15 dark:bg-white/10"
          >
            {t('Next')}
          </button>
        </div>
      )}

      {corrTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-sm">
          <form onSubmit={submitCorrection} className="glass-surface w-full max-w-md rounded-3xl p-6 space-y-3.5">
            <div className="flex items-center justify-between">
              <h3 className="text-[17px] font-semibold text-slate-900 dark:text-white">
                {t('Request Correction / Reversal')}
              </h3>
              <button type="button" aria-label={t('Close')} onClick={() => setCorrTarget(null)}>
                <X className="h-4 w-4 text-slate-500" />
              </button>
            </div>
            <p className="text-[12px] text-slate-500">
              {t('Original:')} {corrTarget.store_name} · {fmtINR(corrTarget.amount)} ({corrTarget.collection_date})
            </p>
            <input
              type="number"
              step="0.01"
              placeholder={t("New amount (leave blank to reverse only)")}
              value={corrAmount}
              onChange={(e) => setCorrAmount(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] tabular-nums dark:border-white/15 dark:bg-slate-900 dark:text-white"
            />
            <textarea
              required
              rows={3}
              placeholder={t("Reason for correction / reversal...")}
              value={corrReason}
              onChange={(e) => setCorrReason(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] dark:border-white/15 dark:bg-slate-900 dark:text-white"
            />
            <button
              type="submit"
              className="pressable w-full rounded-full bg-slate-900 py-2.5 text-[14px] font-semibold text-white dark:bg-white dark:text-slate-900"
            >
              {t('Submit Request')}
            </button>
          </form>
        </div>
      )}
    </div>
  );
}
