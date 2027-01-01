import { useTranslation } from '../language';
import { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, Pencil, Plus, X } from 'lucide-react';
import { apiFetch } from '../api';
import type { ChitMembership, ChitPlan, ErpStore } from '../types';

const fmtINR = (val: string | number) =>
  new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(
    Number(val) || 0,
  );

export function ChitPlansPage({ isAdmin }: { isAdmin: boolean }) {
  const t = useTranslation();
  const [plans, setPlans] = useState<ChitPlan[]>([]);
  const [memberships, setMemberships] = useState<ChitMembership[]>([]);
  const [stores, setStores] = useState<ErpStore[]>([]);
  const [selectedMonth, setSelectedMonth] = useState(() => new Date().toISOString().slice(0, 7));
  const [loading, setLoading] = useState(true);
  const [showCreate, setShowCreate] = useState(false);
  const [editingPlan, setEditingPlan] = useState<ChitPlan | null>(null);
  const [enrollPlan, setEnrollPlan] = useState<ChitPlan | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Create plan form (defaults match ₹1,00,000 chit -> ₹200/day, ₹5,000 non-taken, ₹6,000 withdrawn)
  const [name, setName] = useState('');
  const [chitValue, setChitValue] = useState('100000');
  const [installment, setInstallment] = useState('200');
  const [nonPrizedMonthly, setNonPrizedMonthly] = useState('5000');
  const [prizedMonthly, setPrizedMonthly] = useState('6000');
  const [maturityPayout, setMaturityPayout] = useState('58000');
  const [earlyPayable, setEarlyPayable] = useState('70000');
  const [interestRate, setInterestRate] = useState('0');
  const [frequency, setFrequency] = useState('daily');
  const [duration, setDuration] = useState('20');
  const [startDate, setStartDate] = useState(() => new Date().toISOString().slice(0, 10));

  // Enroll form
  const [enrollStoreId, setEnrollStoreId] = useState('');
  const [memberLabel, setMemberLabel] = useState('Primary');
  const [isDefault, setIsDefault] = useState(true);
  const [scheduleCount, setScheduleCount] = useState('10');

  const load = useCallback(() => {
    setLoading(true);
    Promise.all([
      apiFetch<{ plans: ChitPlan[] }>('/api/chits/plans'),
      apiFetch<{ memberships: ChitMembership[] }>(`/api/chits/memberships?month=${selectedMonth}`),
      apiFetch<{ stores: ErpStore[] }>('/api/stores'),
    ])
      .then(([pRes, mRes, sRes]) => {
        setPlans(pRes.plans);
        setMemberships(mRes.memberships);
        setStores(sRes.stores);
        if (sRes.stores[0] && !enrollStoreId) setEnrollStoreId(sRes.stores[0].id);
      })
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, [enrollStoreId, selectedMonth]);

  useEffect(() => {
    load();
  }, [load]);

  const handleCreatePlan = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiFetch('/api/chits/plans', {
        method: 'POST',
        body: JSON.stringify({
          name,
          chit_value: Number(chitValue),
          installment_amount: Number(installment),
          non_prized_monthly_due: Number(nonPrizedMonthly) || 0,
          prized_monthly_due: Number(prizedMonthly) || 0,
          maturity_payout_amount: Number(maturityPayout) || 0,
          early_withdrawal_total_payable: Number(earlyPayable) || 0,
          interest_rate: Number(interestRate) || 0,
          collection_frequency: frequency,
          duration_count: Number(duration),
          start_date: startDate,
        }),
      });
      setShowCreate(false);
      setName('');
      load();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const openEditPlan = (p: ChitPlan) => {
    setEditingPlan(p);
    setName(p.name);
    setChitValue(p.chit_value);
    setInstallment(p.installment_amount);
    setNonPrizedMonthly(p.non_prized_monthly_due);
    setPrizedMonthly(p.prized_monthly_due);
    setMaturityPayout(p.maturity_payout_amount);
    setEarlyPayable(p.early_withdrawal_total_payable);
    setInterestRate(p.interest_rate ?? '0');
  };

  const handleSaveEditPlan = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingPlan) return;
    setError(null);
    try {
      await apiFetch(`/api/chits/plans/${editingPlan.id}`, {
        method: 'PATCH',
        body: JSON.stringify({
          name,
          chit_value: Number(chitValue),
          installment_amount: Number(installment),
          non_prized_monthly_due: Number(nonPrizedMonthly) || 0,
          prized_monthly_due: Number(prizedMonthly) || 0,
          maturity_payout_amount: Number(maturityPayout) || 0,
          early_withdrawal_total_payable: Number(earlyPayable) || 0,
          interest_rate: Number(interestRate) || 0,
        }),
      });
      setEditingPlan(null);
      load();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleEnroll = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!enrollPlan) return;
    setError(null);
    try {
      await apiFetch(`/api/chits/plans/${enrollPlan.id}/memberships`, {
        method: 'POST',
        body: JSON.stringify({
          store_id: enrollStoreId,
          member_label: memberLabel,
          is_default_for_store: isDefault,
          generate_installments: true,
          schedule_count: Number(scheduleCount) || 10,
        }),
      });
      setEnrollPlan(null);
      load();
    } catch (err: any) {
      setError(err.message);
    }
  };

  const toggleWithdrawn = async (mem: ChitMembership) => {
    setError(null);
    try {
      const next = !mem.has_withdrawn;
      const res = await apiFetch<{ membership: { monthly_target: string; withdrawn_date?: string | null } }>(
        `/api/chits/memberships/${mem.id}`,
        {
          method: 'PATCH',
          body: JSON.stringify({ has_withdrawn: next }),
        },
      );
      setMemberships((prev) =>
        prev.map((m) => {
          if (m.id !== mem.id) return m;
          const target = Number(res.membership.monthly_target);
          const paid = Number(m.paid_this_month);
          const rem = Math.max(0, target - paid);
          return {
            ...m,
            has_withdrawn: next,
            withdrawn_date: res.membership.withdrawn_date ?? null,
            monthly_target: String(target),
            remaining_this_month: String(rem),
            month_status: target > 0 && rem <= 0 ? 'fulfilled' : paid > 0 ? 'partial' : 'pending',
          };
        }),
      );
    } catch (err: any) {
      setError(err.message);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-[22px] font-semibold tracking-[-0.02em] text-slate-900 dark:text-white">
            {t('EMI Chit Plans & Monthly Targets')}
          </h2>
          <p className="text-[13px] text-slate-500 dark:text-slate-400">
            {t('Fixed-term EMI chit plans — customers pay daily (₹100 / ₹200 / any amount) toward their monthly due.')}
          </p>
        </div>
        {isAdmin && (
          <button
            type="button"
            onClick={() => setShowCreate(true)}
            className="pressable inline-flex items-center gap-1.5 rounded-full bg-slate-900 px-4 py-2.5 text-[13px] font-semibold text-white dark:bg-white dark:text-slate-900"
          >
            <Plus className="h-4 w-4" />
            {t('New Chit Plan')}
          </button>
        )}
      </div>

      {error && (
        <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-[13px] text-rose-700">
          {t(error)}
        </div>
      )}

      {loading ? (
        <div className="glass-surface h-40 animate-pulse rounded-3xl" />
      ) : plans.length === 0 ? (
        <div className="glass-surface rounded-3xl p-8 text-center text-sm text-slate-400">
          {t('No chit plans created yet.')}
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {plans.map((p) => (
            <div key={p.id} className="glass-surface rounded-3xl p-5 space-y-4">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h3 className="text-[16px] font-semibold text-slate-900 dark:text-white">
                    {p.name}
                  </h3>
                  <p className="text-[12px] text-slate-500 dark:text-slate-400 capitalize">
                    {t(p.collection_frequency)} · {fmtINR(p.installment_amount)}{t('/day typical ·')} {p.member_count} {t('members')}
                    {Number(p.interest_rate) > 0 ? t(' · {0}% interest', Number(p.interest_rate)) : ''}
                  </p>
                </div>
                <div className="flex items-center gap-1.5">
                  <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-400">
                    {fmtINR(p.chit_value)}
                  </span>
                  {isAdmin && (
                    <button
                      type="button"
                      onClick={() => openEditPlan(p)}
                      className="pressable inline-flex h-7 w-7 items-center justify-center rounded-full text-slate-400 hover:bg-slate-200/60 hover:text-slate-900 dark:hover:bg-white/10 dark:hover:text-white"
                      aria-label={t('Edit {0}', p.name)}
                    >
                      <Pencil className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2 text-[12px]">
                <div className="rounded-2xl bg-sky-50/80 px-3 py-2 dark:bg-sky-500/10">
                  <p className="text-[10px] font-semibold text-sky-700 uppercase dark:text-sky-300">
                    {t('Not Taken / Month')}
                  </p>
                  <p className="mt-0.5 text-[14px] font-semibold text-sky-900 dark:text-sky-200 tabular-nums">
                    {fmtINR(p.non_prized_monthly_due)}
                  </p>
                </div>
                <div className="rounded-2xl bg-amber-50/80 px-3 py-2 dark:bg-amber-500/10">
                  <p className="text-[10px] font-semibold text-amber-700 uppercase dark:text-amber-300">
                    {t('Withdrawn / Month')}
                  </p>
                  <p className="mt-0.5 text-[14px] font-semibold text-amber-900 dark:text-amber-200 tabular-nums">
                    {fmtINR(p.prized_monthly_due)}
                  </p>
                </div>
              </div>

              {(Number(p.maturity_payout_amount) > 0 || Number(p.early_withdrawal_total_payable) > 0) && (
                <div className="grid grid-cols-2 gap-2 text-[12px]">
                  <div className="rounded-2xl bg-emerald-50/80 px-3 py-2 dark:bg-emerald-500/10">
                    <p className="text-[10px] font-semibold text-emerald-700 uppercase dark:text-emerald-300">
                      {t('Full-Term Payout')}
                    </p>
                    <p className="mt-0.5 text-[14px] font-semibold text-emerald-900 dark:text-emerald-200 tabular-nums">
                      {fmtINR(p.maturity_payout_amount)}
                    </p>
                  </div>
                  <div className="rounded-2xl bg-rose-50/80 px-3 py-2 dark:bg-rose-500/10">
                    <p className="text-[10px] font-semibold text-rose-700 uppercase dark:text-rose-300">
                      {t('Early Take Total Payable')}
                    </p>
                    <p className="mt-0.5 text-[14px] font-semibold text-rose-900 dark:text-rose-200 tabular-nums">
                      {fmtINR(p.early_withdrawal_total_payable)}
                    </p>
                  </div>
                </div>
              )}

              {isAdmin && (
                <button
                  type="button"
                  onClick={() => setEnrollPlan(p)}
                  className="pressable w-full rounded-full border border-slate-200 bg-white/80 py-2 text-[13px] font-medium text-slate-800 hover:bg-white dark:border-white/15 dark:bg-white/10 dark:text-white"
                >
                  {t('Enroll Customer Membership')}
                </button>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Monthly Fulfillment Tracker */}
      <section className="glass-surface rounded-3xl overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200/60 px-5 py-3.5 dark:border-white/10">
          <div>
            <h3 className="text-[15px] font-semibold text-slate-900 dark:text-white">
              {t('Monthly Fulfillment Tracker')}
            </h3>
            <p className="text-[12px] text-slate-500 dark:text-slate-400">
              {t('All daily payments in the selected month count toward the member’s target.')}
            </p>
          </div>
          <input
            type="month"
            value={selectedMonth}
            onChange={(e) => setSelectedMonth(e.target.value)}
            className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-[13px] text-slate-900 dark:border-white/15 dark:bg-slate-900 dark:text-white"
          />
        </div>

        {memberships.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-400">{t('No enrolled members yet.')}</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[13px]">
              <thead className="bg-slate-50/70 text-[11px] font-semibold tracking-wider text-slate-500 uppercase dark:bg-white/5 dark:text-slate-400">
                <tr>
                  <th className="px-5 py-3">{t('Customer')}</th>
                  <th className="px-5 py-3">{t('Plan')}</th>
                  <th className="px-5 py-3">{t('Status')}</th>
                  <th className="px-5 py-3">{t('Monthly Progress')}</th>
                  <th className="px-5 py-3 text-right">{t('Remaining')}</th>
                  {isAdmin && <th className="px-5 py-3 text-right">{t('Action')}</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200/50 dark:divide-white/5">
                {memberships.map((m) => {
                  const target = Number(m.monthly_target) || 0;
                  const paid = Number(m.paid_this_month) || 0;
                  const pct = target > 0 ? Math.min(100, Math.round((paid / target) * 100)) : 0;
                  return (
                    <tr key={m.id} className="hover:bg-white/40 dark:hover:bg-white/5">
                      <td className="px-5 py-3">
                        <div className="flex items-center gap-2">
                          <span className="font-semibold text-slate-900 dark:text-white">
                            {m.store_name}
                          </span>
                          {m.store_section && (
                            <span className="rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-semibold text-indigo-700 dark:bg-indigo-500/15 dark:text-indigo-300">
                              {t('Group')} {m.store_section}
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="px-5 py-3 text-slate-600 dark:text-slate-300">{m.plan_name}</td>
                      <td className="px-5 py-3">
                        <span
                          className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                            m.has_withdrawn
                              ? 'bg-amber-50 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300'
                              : 'bg-sky-50 text-sky-700 dark:bg-sky-500/15 dark:text-sky-300'
                          }`}
                        >
                          {m.has_withdrawn ? t('Withdrawn') : t('Not Taken')}
                        </span>
                      </td>
                      <td className="px-5 py-3 min-w-[180px]">
                        <div className="flex items-center justify-between text-[12px] tabular-nums mb-1">
                          <span className="font-medium text-slate-800 dark:text-slate-200">
                            {fmtINR(paid)} / {fmtINR(target)}
                          </span>
                          <span className="text-slate-500">{pct}%</span>
                        </div>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-200/80 dark:bg-white/10">
                          <div
                            className={`h-full rounded-full transition-all duration-300 ${
                              m.month_status === 'fulfilled'
                                ? 'bg-emerald-500'
                                : m.month_status === 'partial'
                                  ? 'bg-sky-500'
                                  : 'bg-slate-400'
                            }`}
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                      </td>
                      <td className="px-5 py-3 text-right font-semibold tabular-nums">
                        {m.month_status === 'fulfilled' ? (
                          <span className="inline-flex items-center gap-1 text-emerald-600 dark:text-emerald-400">
                            <CheckCircle2 className="h-3.5 w-3.5" />
                            {t('Fulfilled')}
                          </span>
                        ) : (
                          <span className="text-slate-900 dark:text-white">
                            {fmtINR(m.remaining_this_month)}
                          </span>
                        )}
                      </td>
                      {isAdmin && (
                        <td className="px-5 py-3 text-right">
                          <button
                            type="button"
                            onClick={() => toggleWithdrawn(m)}
                            className="pressable rounded-full border border-slate-200 bg-white px-3 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50 dark:border-white/15 dark:bg-white/10 dark:text-slate-200"
                          >
                            {m.has_withdrawn ? t('Set Not Taken') : t('Mark Withdrawn')}
                          </button>
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {(showCreate || editingPlan) && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-sm">
          <form
            onSubmit={editingPlan ? handleSaveEditPlan : handleCreatePlan}
            className="glass-surface max-h-[90dvh] w-full max-w-md overflow-y-auto rounded-3xl p-6 space-y-3.5"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-[17px] font-semibold text-slate-900 dark:text-white">
                {editingPlan ? t('Edit EMI Chit Plan') : t('Create Chit Plan')}
              </h3>
              <button
                type="button"
                aria-label={t('Close')}
                onClick={() => {
                  setShowCreate(false);
                  setEditingPlan(null);
                }}
              >
                <X className="h-4 w-4 text-slate-500" />
              </button>
            </div>
            <input
              required
              placeholder={t("Plan Name (e.g. Daily ₹1,00,000 Chit)")}
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] dark:border-white/15 dark:bg-slate-900 dark:text-white"
            />
            <div className="grid grid-cols-2 gap-2">
              <label className="text-[11px] text-slate-500">
                {t('Chit Value (₹)')}
                <input
                  required
                  type="number"
                  value={chitValue}
                  onChange={(e) => setChitValue(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] tabular-nums dark:border-white/15 dark:bg-slate-900 dark:text-white"
                />
              </label>
              <label className="text-[11px] text-slate-500">
                {t('Typical Daily (₹100/200)')}
                <input
                  required
                  type="number"
                  value={installment}
                  onChange={(e) => setInstallment(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] tabular-nums dark:border-white/15 dark:bg-slate-900 dark:text-white"
                />
              </label>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <label className="text-[11px] text-sky-700 dark:text-sky-300">
                {t('Not Taken Monthly Due (₹)')}
                <input
                  required
                  type="number"
                  min={0}
                  value={nonPrizedMonthly}
                  onChange={(e) => setNonPrizedMonthly(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] tabular-nums dark:border-white/15 dark:bg-slate-900 dark:text-white"
                />
              </label>
              <label className="text-[11px] text-amber-700 dark:text-amber-300">
                {t('Withdrawn Monthly Due (₹)')}
                <input
                  required
                  type="number"
                  min={0}
                  value={prizedMonthly}
                  onChange={(e) => setPrizedMonthly(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] tabular-nums dark:border-white/15 dark:bg-slate-900 dark:text-white"
                />
              </label>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <label className="text-[11px] text-emerald-700 dark:text-emerald-300">
                {t('Full-Term Payout (₹)')}
                <input
                  type="number"
                  min={0}
                  value={maturityPayout}
                  onChange={(e) => setMaturityPayout(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] tabular-nums dark:border-white/15 dark:bg-slate-900 dark:text-white"
                />
              </label>
              <label className="text-[11px] text-rose-700 dark:text-rose-300">
                {t('Early Take Total Payable (₹)')}
                <input
                  type="number"
                  min={0}
                  value={earlyPayable}
                  onChange={(e) => setEarlyPayable(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] tabular-nums dark:border-white/15 dark:bg-slate-900 dark:text-white"
                />
              </label>
            </div>
            <label className="block text-[11px] text-slate-600 dark:text-slate-300">
              {t('Interest Rate (%)')}
              <input
                type="number"
                min={0}
                max={100}
                step="0.1"
                value={interestRate}
                onChange={(e) => setInterestRate(e.target.value)}
                placeholder={t("e.g. 2 or 12")}
                className="mt-1 w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] tabular-nums dark:border-white/15 dark:bg-slate-900 dark:text-white"
              />
            </label>
            <div className="grid grid-cols-2 gap-2">
              <select
                value={frequency}
                onChange={(e) => setFrequency(e.target.value)}
                className="rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] dark:border-white/15 dark:bg-slate-900 dark:text-white"
              >
                <option value="daily">{t('Daily')}</option>
                <option value="weekly">{t('Weekly')}</option>
                <option value="monthly">{t('Monthly')}</option>
              </select>
              <input
                required
                type="number"
                placeholder={t("Duration (months/count)")}
                value={duration}
                onChange={(e) => setDuration(e.target.value)}
                className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] tabular-nums dark:border-white/15 dark:bg-slate-900 dark:text-white"
              />
            </div>
            <input
              required
              type="date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] dark:border-white/15 dark:bg-slate-900 dark:text-white"
            />
            <button
              type="submit"
              className="pressable w-full rounded-full bg-slate-900 py-2.5 text-[14px] font-semibold text-white dark:bg-white dark:text-slate-900"
            >
              {editingPlan ? t('Save Plan Changes') : t('Create Plan')}
            </button>
          </form>
        </div>
      )}

      {enrollPlan && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-sm">
          <form onSubmit={handleEnroll} className="glass-surface w-full max-w-md rounded-3xl p-6 space-y-3.5">
            <div className="flex items-center justify-between">
              <h3 className="text-[17px] font-semibold text-slate-900 dark:text-white">
                {t('Enroll in')} {enrollPlan.name}
              </h3>
              <button type="button" aria-label={t('Close')} onClick={() => setEnrollPlan(null)}>
                <X className="h-4 w-4 text-slate-500" />
              </button>
            </div>
            <select
              value={enrollStoreId}
              onChange={(e) => setEnrollStoreId(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] dark:border-white/15 dark:bg-slate-900 dark:text-white"
            >
              {stores.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.store_code} — {s.name} {s.section ? t('(Group {0})', s.section) : ''}
                </option>
              ))}
            </select>
            <input
              placeholder={t("Membership Label (e.g. Primary, Slot 2)")}
              value={memberLabel}
              onChange={(e) => setMemberLabel(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] dark:border-white/15 dark:bg-slate-900 dark:text-white"
            />
            <input
              type="number"
              min="1"
              placeholder={t("Initial installment schedules to generate")}
              value={scheduleCount}
              onChange={(e) => setScheduleCount(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] dark:border-white/15 dark:bg-slate-900 dark:text-white"
            />
            <label className="flex items-center gap-2 text-[13px] text-slate-700 dark:text-slate-300">
              <input
                type="checkbox"
                checked={isDefault}
                onChange={(e) => setIsDefault(e.target.checked)}
              />
              {t('Set as default membership for voice collection')}
            </label>
            <button
              type="submit"
              className="pressable w-full rounded-full bg-slate-900 py-2.5 text-[14px] font-semibold text-white dark:bg-white dark:text-slate-900"
            >
              {t('Enroll Customer')}
            </button>
          </form>
        </div>
      )}
    </div>
  );
}
