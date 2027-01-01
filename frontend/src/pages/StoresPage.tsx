import { useTranslation } from '../language';
import { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, Pencil, Plus, Search, X } from 'lucide-react';
import { apiFetch } from '../api';
import type { ErpStore } from '../types';

const fmtINR = (val: string | number | null | undefined) =>
  new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 }).format(
    Number(val) || 0,
  );

const SECTION_SUGGESTIONS = ['A', 'B', 'C', 'அ', 'ஆ', 'இ', 'க'];

interface CustomerDetailPayload {
  store: ErpStore;
  month: string;
  avg_daily_payment: string;
  payment_days_count: number;
  memberships: Array<{
    id: string;
    plan_name: string;
    chit_value: string;
    daily_amount: string;
    interest_rate: string;
    maturity_payout_amount: string;
    early_withdrawal_total_payable: string;
    member_label: string;
    status: string;
    has_withdrawn: boolean;
    withdrawn_date: string | null;
    monthly_target: string;
    paid_this_month: string;
    remaining_this_month: string;
    month_status: 'fulfilled' | 'partial' | 'pending';
  }>;
  collections: Array<{
    id: string;
    amount: string;
    payment_method: string;
    source: string;
    collection_date: string;
    status: string;
    agent_name: string;
    remarks: string | null;
  }>;
}

export function StoresPage({ isAdmin }: { isAdmin: boolean }) {
  const t = useTranslation();
  const [customers, setCustomers] = useState<ErpStore[]>([]);
  const [sections, setSections] = useState<string[]>([]);
  const [selectedSection, setSelectedSection] = useState<string>('');
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [showCreate, setShowCreate] = useState(false);
  const [editing, setEditing] = useState<ErpStore | null>(null);
  const [detail, setDetail] = useState<CustomerDetailPayload | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailOpen, setDetailOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [, setCode] = useState('');
  const [name, setName] = useState('');
  const [section, setSection] = useState('');
  const [owner, setOwner] = useState('');
  const [mobile, setMobile] = useState('');
  const [aliasesText, setAliasesText] = useState('');

  const load = useCallback(() => {
    setLoading(true);
    const params = new URLSearchParams();
    if (search.trim()) params.set('search', search.trim());
    if (selectedSection) params.set('section', selectedSection);
    const qs = params.toString() ? `?${params.toString()}` : '';
    apiFetch<{ stores: ErpStore[]; sections?: string[] }>(`/api/stores${qs}`)
      .then((res) => {
        setCustomers(res.stores);
        if (Array.isArray(res.sections)) setSections(res.sections);
      })
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, [search, selectedSection]);

  useEffect(() => {
    load();
  }, [load]);

  const openCustomerDetail = async (c: ErpStore) => {
    setDetailOpen(true);
    setDetailLoading(true);
    setDetail(null);
    try {
      const res = await apiFetch<CustomerDetailPayload>(`/api/stores/${c.id}`);
      setDetail(res);
    } catch (err: any) {
      setError(err.message);
      setDetailOpen(false);
    } finally {
      setDetailLoading(false);
    }
  };

  const toggleMemberWithdrawn = async (memId: string, current: boolean) => {
    if (!detail) return;
    try {
      await apiFetch(`/api/chits/memberships/${memId}`, {
        method: 'PATCH',
        body: JSON.stringify({ has_withdrawn: !current }),
      });
      const refreshed = await apiFetch<CustomerDetailPayload>(`/api/stores/${detail.store.id}`);
      setDetail(refreshed);
      const anyWithdrawn = refreshed.memberships.some((m) => m.has_withdrawn);
      setCustomers((prev) =>
        prev.map((c) => (c.id === refreshed.store.id ? { ...c, has_withdrawn: anyWithdrawn } : c)),
      );
    } catch (err: any) {
      setError(err.message);
    }
  };

  const resetForm = () => {
    setCode('');
    setName('');
    setSection('');
    setOwner('');
    setMobile('');
    setAliasesText('');
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const res = await apiFetch<{ store: ErpStore }>('/api/stores', {
        method: 'POST',
        body: JSON.stringify({
          name,
          section: section.trim() || null,
          owner_name: owner || null,
          mobile_number: mobile || null,
          aliases: aliasesText
            .split(',')
            .map((a) => a.trim())
            .filter(Boolean),
        }),
      });
      const created = res.store;
      if (!selectedSection || created.section === selectedSection) {
        setCustomers((prev) => [...prev, created]);
      }
      if (created.section) {
        setSections((prev) =>
          prev.includes(created.section!) ? prev : [...prev, created.section!].sort(),
        );
      }
      setShowCreate(false);
      resetForm();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const openEdit = (c: ErpStore) => {
    setEditing(c);
    setName(c.name);
    setSection(c.section ?? '');
    setOwner(c.owner_name ?? '');
    setMobile(c.mobile_number ?? '');
    setAliasesText(c.aliases.join(', '));
  };

  const handleUpdate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editing) return;
    setError(null);
    try {
      const res = await apiFetch<{ store: ErpStore }>(`/api/stores/${editing.id}`, {
        method: 'PATCH',
        body: JSON.stringify({
          name,
          section: section.trim() || null,
          owner_name: owner || null,
          mobile_number: mobile || null,
          aliases: aliasesText
            .split(',')
            .map((a) => a.trim())
            .filter(Boolean),
        }),
      });
      const updated = res.store;
      setCustomers((prev) => {
        if (selectedSection && updated.section !== selectedSection) {
          return prev.filter((c) => c.id !== updated.id);
        }
        return prev.map((c) => (c.id === updated.id ? { ...c, ...updated } : c));
      });
      if (updated.section) {
        setSections((prev) =>
          prev.includes(updated.section!) ? prev : [...prev, updated.section!].sort(),
        );
      }
      setEditing(null);
      resetForm();
    } catch (err: any) {
      setError(err.message);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-[22px] font-semibold tracking-[-0.02em] text-slate-900 dark:text-white">
            {t('Customers')}
          </h2>
          <p className="text-[13px] text-slate-500 dark:text-slate-400">
            {t('Click any customer to view daily rate, taken/not taken status, monthly progress, and installment history.')}
          </p>
        </div>
        {isAdmin && (
          <button
            type="button"
            onClick={() => {
              resetForm();
              setShowCreate(true);
            }}
            className="pressable inline-flex items-center gap-1.5 rounded-full bg-slate-900 px-4 py-2.5 text-[13px] font-semibold text-white dark:bg-white dark:text-slate-900"
          >
            <Plus className="h-4 w-4" />
            {t('Add Customer')}
          </button>
        )}
      </div>

      {/* Search & Group Filter Bar */}
      <div className="space-y-2.5">
        <div className="glass-surface-subtle flex items-center gap-2 rounded-2xl px-3.5 py-2.5">
          <Search className="h-4 w-4 text-slate-400" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t("Search by customer name, code, group, or Tamil/English alias...")}
            className="w-full bg-transparent text-[14px] text-slate-900 focus:outline-none dark:text-white"
          />
        </div>

        {sections.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setSelectedSection('')}
              className={`pressable rounded-full px-3 py-1 text-[12px] font-medium ${
                selectedSection === ''
                  ? 'bg-slate-900 text-white dark:bg-white dark:text-slate-900'
                  : 'border border-slate-200 bg-white/75 text-slate-600 dark:border-white/10 dark:bg-white/5 dark:text-slate-300'
              }`}
            >
              {t('All Groups')}
            </button>
            {sections.map((sec) => (
              <button
                key={sec}
                type="button"
                onClick={() => setSelectedSection(sec === selectedSection ? '' : sec)}
                className={`pressable rounded-full px-3 py-1 text-[12px] font-medium ${
                  selectedSection === sec
                    ? 'bg-slate-900 text-white dark:bg-white dark:text-slate-900'
                    : 'border border-slate-200 bg-white/75 text-slate-700 dark:border-white/10 dark:bg-white/5 dark:text-slate-200'
                }`}
              >
                {t('Group')} {sec}
              </button>
            ))}
          </div>
        )}
      </div>

      {error && (
        <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-[13px] text-rose-700">
          {t(error)}
        </div>
      )}

      <section className="glass-surface rounded-3xl overflow-hidden">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-400">{t('Loading customers...')}</div>
        ) : customers.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-400">{t('No customers found.')}</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[13px]">
              <thead className="bg-slate-50/70 text-[11px] font-semibold tracking-wider text-slate-500 uppercase dark:bg-white/5 dark:text-slate-400">
                <tr>
                  <th className="px-5 py-3">{t('Code')}</th>
                  <th className="px-5 py-3">{t('Group')}</th>
                  <th className="px-5 py-3">{t('Customer Name')}</th>
                  <th className="px-5 py-3">{t('Plan / Status')}</th>
                  <th className="px-5 py-3">{t('Ongoing Installment')}</th>
                  <th className="px-5 py-3 text-right">{t('Outstanding')}</th>
                  {isAdmin && <th className="px-5 py-3 text-right">{t('Edit')}</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200/50 dark:divide-white/5">
                {customers.map((c) => (
                  <tr
                    key={c.id}
                    onClick={() => openCustomerDetail(c)}
                    className="cursor-pointer transition-colors hover:bg-slate-100/70 dark:hover:bg-white/5"
                  >
                    <td className="px-5 py-3 font-mono text-[12px] text-slate-500 dark:text-slate-400">
                      {c.store_code}
                    </td>
                    <td className="px-5 py-3">
                      {c.section ? (
                        <span className="inline-flex items-center rounded-full bg-indigo-50 px-2.5 py-0.5 text-[12px] font-semibold text-indigo-700 dark:bg-indigo-500/15 dark:text-indigo-300">
                          {c.section}
                        </span>
                      ) : (
                        <span className="text-slate-400">—</span>
                      )}
                    </td>
                    <td className="px-5 py-3">
                      <p className="font-semibold text-slate-900 dark:text-white">{c.name}</p>
                      <p className="text-[12px] text-slate-500 dark:text-slate-400">
                        {c.owner_name ?? '—'} {c.mobile_number ? `· ${c.mobile_number}` : ''}
                      </p>
                    </td>
                    <td className="px-5 py-3">
                      {c.membership_count > 0 && c.chit_value ? (
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="font-semibold text-slate-800 dark:text-slate-200 tabular-nums">
                            {new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(Number(c.chit_value))}
                          </span>
                          <span
                            className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                              c.has_withdrawn
                                ? 'bg-amber-50 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300'
                                : 'bg-sky-50 text-sky-700 dark:bg-sky-500/15 dark:text-sky-300'
                            }`}
                          >
                            {c.has_withdrawn ? t('Withdrawn') : t('Not Taken')}
                          </span>
                        </div>
                      ) : (
                        <span className="text-[12px] text-slate-400">{t('No plan')}</span>
                      )}
                    </td>
                    <td className="px-5 py-3">
                      {c.ongoing_installment != null && c.total_installments != null ? (
                        <span className="inline-flex items-center rounded-full bg-slate-100 px-2.5 py-0.5 text-[12px] font-semibold text-slate-800 tabular-nums dark:bg-white/10 dark:text-slate-200">
                          {c.ongoing_installment} / {c.total_installments}
                        </span>
                      ) : (
                        <span className="text-[12px] text-slate-400">—</span>
                      )}
                    </td>
                    <td className="px-5 py-3 text-right font-semibold text-slate-900 dark:text-white tabular-nums">
                      {fmtINR(c.outstanding_balance)}
                    </td>
                    {isAdmin && (
                      <td className="px-5 py-3 text-right" onClick={(e) => e.stopPropagation()}>
                        <button
                          type="button"
                          onClick={() => openEdit(c)}
                          className="pressable inline-flex h-8 w-8 items-center justify-center rounded-full text-slate-400 hover:bg-slate-200/60 hover:text-slate-900 dark:hover:bg-white/10 dark:hover:text-white"
                          aria-label={t('Edit {0}', c.name)}
                        >
                          <Pencil className="h-3.5 w-3.5" />
                        </button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Customer Detail Modal */}
      {detailOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 p-4 backdrop-blur-sm"
          onClick={() => setDetailOpen(false)}
        >
          <div
            className="glass-surface w-full max-w-2xl max-h-[88dvh] overflow-y-auto rounded-3xl p-6 space-y-5"
            onClick={(e) => e.stopPropagation()}
          >
            {detailLoading || !detail ? (
              <div className="py-16 text-center text-sm text-slate-400">{t('Loading customer details...')}</div>
            ) : (
              <>
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-[20px] font-semibold text-slate-900 dark:text-white">
                        {detail.store.name}
                      </h3>
                      {detail.store.section && (
                        <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-[11px] font-semibold text-indigo-700 dark:bg-indigo-500/20 dark:text-indigo-300">
                          {t('Group')} {detail.store.section}
                        </span>
                      )}
                      <span className="font-mono text-[11px] text-slate-400">
                        {detail.store.store_code}
                      </span>
                    </div>
                    <p className="mt-0.5 text-[13px] text-slate-500 dark:text-slate-400">
                      {detail.store.owner_name ?? '—'} {detail.store.mobile_number ? `· ${detail.store.mobile_number}` : ''}
                    </p>
                  </div>
                  <button
                    type="button"
                    aria-label={t('Close')}
                    onClick={() => setDetailOpen(false)}
                    className="rounded-full p-1.5 text-slate-400 hover:bg-slate-200/60 hover:text-slate-900 dark:hover:bg-white/10"
                  >
                    <X className="h-5 w-5" />
                  </button>
                </div>

                {/* Quick Summary Stats */}
                <div className="grid grid-cols-3 gap-2.5">
                  <div className="rounded-2xl bg-slate-100/80 p-3 dark:bg-white/5">
                    <p className="text-[10px] font-semibold text-slate-500 uppercase">{t('Avg Paid / Day')}</p>
                    <p className="mt-0.5 text-[17px] font-semibold text-slate-900 dark:text-white tabular-nums">
                      {fmtINR(detail.avg_daily_payment)}
                    </p>
                    <p className="text-[10px] text-slate-400">{t('Across')} {detail.payment_days_count} {t('day(s)')}</p>
                  </div>
                  <div className="rounded-2xl bg-emerald-50/80 p-3 dark:bg-emerald-500/10">
                    <p className="text-[10px] font-semibold text-emerald-700 uppercase dark:text-emerald-300">
                      {t('Total Collected')}
                    </p>
                    <p className="mt-0.5 text-[17px] font-semibold text-emerald-800 dark:text-emerald-200 tabular-nums">
                      {fmtINR(detail.store.collected_amount)}
                    </p>
                  </div>
                  <div className="rounded-2xl bg-amber-50/80 p-3 dark:bg-amber-500/10">
                    <p className="text-[10px] font-semibold text-amber-700 uppercase dark:text-amber-300">
                      {t('Outstanding')}
                    </p>
                    <p className="mt-0.5 text-[17px] font-semibold text-amber-800 dark:text-amber-200 tabular-nums">
                      {fmtINR(detail.store.outstanding_balance)}
                    </p>
                  </div>
                </div>

                {/* Active EMI Chit Plans */}
                <div className="space-y-2.5">
                  <h4 className="text-[13px] font-semibold text-slate-900 dark:text-white uppercase tracking-wider">
                    {t('EMI Chit Plans (')}{detail.month})
                  </h4>
                  {detail.memberships.length === 0 ? (
                    <div className="rounded-2xl border border-dashed border-slate-200 p-4 text-center text-[13px] text-slate-400 dark:border-white/15">
                      {t('Not enrolled in any EMI chit plan yet. Enroll from')} <strong>{t('EMI Chits')}</strong>.
                    </div>
                  ) : (
                    detail.memberships.map((m) => {
                      const target = Number(m.monthly_target) || 0;
                      const paid = Number(m.paid_this_month) || 0;
                      const pct = target > 0 ? Math.min(100, Math.round((paid / target) * 100)) : 0;
                      return (
                        <div
                          key={m.id}
                          className="rounded-2xl border border-slate-200/70 bg-white/60 p-4 space-y-3 dark:border-white/10 dark:bg-white/5"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div>
                              <p className="text-[15px] font-semibold text-slate-900 dark:text-white">
                                {m.plan_name}{' '}
                                <span className="text-[12px] font-normal text-slate-500">
                                  ({fmtINR(m.daily_amount)}{t('/day ·')} {Number(m.interest_rate)}{t('% interest)')}
                                </span>
                              </p>
                              <p className="text-[12px] text-slate-500 dark:text-slate-400">
                                {t('Full-term payout:')} <strong>{fmtINR(m.maturity_payout_amount)}</strong> {t('· Early take payable:')} <strong>{fmtINR(m.early_withdrawal_total_payable)}</strong>
                              </p>
                            </div>
                            <div className="flex items-center gap-2">
                              <span
                                className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                                  m.has_withdrawn
                                    ? 'bg-amber-50 text-amber-800 dark:bg-amber-500/20 dark:text-amber-300'
                                    : 'bg-sky-50 text-sky-700 dark:bg-sky-500/20 dark:text-sky-300'
                                }`}
                              >
                                {m.has_withdrawn ? t('Withdrawn') : t('Not Taken')}
                              </span>
                              {isAdmin && (
                                <button
                                  type="button"
                                  onClick={() => toggleMemberWithdrawn(m.id, m.has_withdrawn)}
                                  className="pressable rounded-full border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 dark:border-white/15 dark:bg-slate-900 dark:text-slate-200"
                                >
                                  {m.has_withdrawn ? t('Set Not Taken') : t('Mark Withdrawn')}
                                </button>
                              )}
                            </div>
                          </div>

                          <div>
                            <div className="mb-1 flex items-center justify-between text-[12px] tabular-nums">
                              <span className="font-medium text-slate-700 dark:text-slate-200">
                                {t('This month:')} {fmtINR(paid)} / {fmtINR(target)}
                              </span>
                              {m.month_status === 'fulfilled' ? (
                                <span className="inline-flex items-center gap-1 font-semibold text-emerald-600">
                                  <CheckCircle2 className="h-3.5 w-3.5" /> {t('Fulfilled')}
                                </span>
                              ) : (
                                <span className="text-amber-700 dark:text-amber-300">
                                  {fmtINR(m.remaining_this_month)} {t('remaining')}
                                </span>
                              )}
                            </div>
                            <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200/80 dark:bg-white/10">
                              <div
                                className={`h-full rounded-full ${
                                  m.month_status === 'fulfilled' ? 'bg-emerald-500' : 'bg-sky-500'
                                }`}
                                style={{ width: `${pct}%` }}
                              />
                            </div>
                          </div>
                        </div>
                      );
                    })
                  )}
                </div>

                {/* Installment Payment History */}
                <div className="space-y-2">
                  <h4 className="text-[13px] font-semibold text-slate-900 dark:text-white uppercase tracking-wider">
                    {t('Installment Payment History')}
                  </h4>
                  {detail.collections.length === 0 ? (
                    <div className="rounded-2xl border border-dashed border-slate-200 p-4 text-center text-[13px] text-slate-400 dark:border-white/15">
                      {t('No payments recorded yet.')}
                    </div>
                  ) : (
                    <div className="overflow-x-auto rounded-2xl border border-slate-200/70 dark:border-white/10">
                      <table className="w-full text-left text-[12px]">
                        <thead className="bg-slate-50/70 text-[10px] font-semibold text-slate-500 uppercase dark:bg-white/5">
                          <tr>
                            <th className="px-3.5 py-2">{t('Date')}</th>
                            <th className="px-3.5 py-2">{t('Method')}</th>
                            <th className="px-3.5 py-2">{t('Source')}</th>
                            <th className="px-3.5 py-2">{t('Status')}</th>
                            <th className="px-3.5 py-2 text-right">{t('Amount')}</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-200/50 dark:divide-white/5">
                          {detail.collections.map((tx) => (
                            <tr key={tx.id}>
                              <td className="px-3.5 py-2 tabular-nums text-slate-700 dark:text-slate-300">
                                {tx.collection_date}
                              </td>
                              <td className="px-3.5 py-2 uppercase text-slate-500">{t(tx.payment_method)}</td>
                              <td className="px-3.5 py-2 capitalize text-slate-500">{t(tx.source)}</td>
                              <td className="px-3.5 py-2">
                                <span
                                  className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                                    tx.status === 'confirmed'
                                      ? 'bg-emerald-50 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300'
                                      : 'bg-rose-50 text-rose-700 dark:bg-rose-500/15 dark:text-rose-300'
                                  }`}
                                >
                                  {t(tx.status)}
                                </span>
                              </td>
                              <td className="px-3.5 py-2 text-right font-semibold tabular-nums text-slate-900 dark:text-white">
                                {fmtINR(tx.amount)}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              </>
            )}
          </div>
        </div>
      )}

      {/* Create / Edit Customer Modal */}
      {(showCreate || editing) && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-sm">
          <form
            onSubmit={editing ? handleUpdate : handleCreate}
            className="glass-surface w-full max-w-md rounded-3xl p-6 space-y-3.5"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-[17px] font-semibold text-slate-900 dark:text-white">
                {editing ? t('Edit Customer') : t('New Customer')}
              </h3>
              <button
                type="button"
                aria-label={t('Close')}
                onClick={() => {
                  setShowCreate(false);
                  setEditing(null);
                }}
              >
                <X className="h-4 w-4 text-slate-500" />
              </button>
            </div>

            <input
              required
              placeholder={t("Customer Name (e.g. AK Commission)")}
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] dark:border-white/15 dark:bg-slate-900 dark:text-white"
            />

            <div>
              <input
                placeholder={t("Group (e.g. A, B, C or அ, ஆ, இ)")}
                value={section}
                onChange={(e) => setSection(e.target.value)}
                className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] dark:border-white/15 dark:bg-slate-900 dark:text-white"
              />
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                {SECTION_SUGGESTIONS.map((sug) => (
                  <button
                    key={sug}
                    type="button"
                    onClick={() => setSection(sug)}
                    className={`rounded-full px-2.5 py-0.5 text-[11px] font-medium ${
                      section === sug
                        ? 'bg-slate-900 text-white dark:bg-white dark:text-slate-900'
                        : 'bg-slate-100 text-slate-600 hover:bg-slate-200 dark:bg-white/10 dark:text-slate-300'
                    }`}
                  >
                    {sug}
                  </button>
                ))}
              </div>
              {!editing && (
                <p className="mt-1.5 text-[11px] text-slate-500 dark:text-slate-400">
                  {t('Customer code auto-generates as')}{' '}
                  <span className="font-mono font-semibold text-slate-700 dark:text-slate-200">
                    {(section.trim() || 'CUST').toUpperCase()}-001
                  </span>{' '}
                  {t('(next available number).')}
                </p>
              )}
            </div>

            <div className="grid grid-cols-2 gap-2">
              <input
                placeholder={t("Owner / Contact Name")}
                value={owner}
                onChange={(e) => setOwner(e.target.value)}
                className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] dark:border-white/15 dark:bg-slate-900 dark:text-white"
              />
              <input
                placeholder={t("Mobile")}
                value={mobile}
                onChange={(e) => setMobile(e.target.value)}
                className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] dark:border-white/15 dark:bg-slate-900 dark:text-white"
              />
            </div>
            <input
              placeholder={
                editing
                  ? t('Voice aliases (comma separated, e.g. AK, A K, ஏ கே)')
                  : t('Voice aliases (optional — auto-generated if left blank)')
              }
              value={aliasesText}
              onChange={(e) => setAliasesText(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] dark:border-white/15 dark:bg-slate-900 dark:text-white"
            />
            <button
              type="submit"
              className="pressable w-full rounded-full bg-slate-900 py-2.5 text-[14px] font-semibold text-white dark:bg-white dark:text-slate-900"
            >
              {editing ? t('Save Changes') : t('Create Customer')}
            </button>
          </form>
        </div>
      )}
    </div>
  );
}
