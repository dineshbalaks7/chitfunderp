import { useCallback, useEffect, useState } from 'react';
import { Plus, X } from 'lucide-react';
import { apiFetch } from '../api';
import type { ChitPlan, ErpStore } from '../types';

const fmtINR = (val: string) =>
  new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 }).format(
    Number(val) || 0,
  );

export function ChitPlansPage({ isAdmin }: { isAdmin: boolean }) {
  const [plans, setPlans] = useState<ChitPlan[]>([]);
  const [stores, setStores] = useState<ErpStore[]>([]);
  const [loading, setLoading] = useState(true);
  const [showCreate, setShowCreate] = useState(false);
  const [enrollPlan, setEnrollPlan] = useState<ChitPlan | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Create plan form
  const [name, setName] = useState('');
  const [chitValue, setChitValue] = useState('50000');
  const [installment, setInstallment] = useState('500');
  const [frequency, setFrequency] = useState('daily');
  const [duration, setDuration] = useState('100');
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
      apiFetch<{ stores: ErpStore[] }>('/api/stores'),
    ])
      .then(([pRes, sRes]) => {
        setPlans(pRes.plans);
        setStores(sRes.stores);
        if (sRes.stores[0] && !enrollStoreId) setEnrollStoreId(sRes.stores[0].id);
      })
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, [enrollStoreId]);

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

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-[22px] font-semibold tracking-[-0.02em] text-slate-900 dark:text-white">
            Chit Plans
          </h2>
          <p className="text-[13px] text-slate-500 dark:text-slate-400">
            Configure daily, weekly, or monthly chit plans and store enrollments.
          </p>
        </div>
        {isAdmin && (
          <button
            type="button"
            onClick={() => setShowCreate(true)}
            className="pressable inline-flex items-center gap-1.5 rounded-full bg-slate-900 px-4 py-2.5 text-[13px] font-semibold text-white dark:bg-white dark:text-slate-900"
          >
            <Plus className="h-4 w-4" />
            New Chit Plan
          </button>
        )}
      </div>

      {error && (
        <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-[13px] text-rose-700">
          {error}
        </div>
      )}

      {loading ? (
        <div className="glass-surface h-40 animate-pulse rounded-3xl" />
      ) : plans.length === 0 ? (
        <div className="glass-surface rounded-3xl p-8 text-center text-sm text-slate-400">
          No chit plans created yet.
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
                    {p.collection_frequency} · {p.duration_count} installments · {p.member_count} members
                  </p>
                </div>
                <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-400">
                  {fmtINR(p.installment_amount)} / inst.
                </span>
              </div>

              <div className="grid grid-cols-3 gap-2 rounded-2xl bg-slate-100/70 p-3 text-center dark:bg-white/5">
                <div>
                  <p className="text-[10px] font-semibold text-slate-500 uppercase">Chit Value</p>
                  <p className="mt-0.5 text-[13px] font-semibold text-slate-900 dark:text-white tabular-nums">
                    {fmtINR(p.chit_value)}
                  </p>
                </div>
                <div>
                  <p className="text-[10px] font-semibold text-slate-500 uppercase">Collected</p>
                  <p className="mt-0.5 text-[13px] font-semibold text-emerald-700 dark:text-emerald-400 tabular-nums">
                    {fmtINR(p.collected_amount)}
                  </p>
                </div>
                <div>
                  <p className="text-[10px] font-semibold text-slate-500 uppercase">Remaining</p>
                  <p className="mt-0.5 text-[13px] font-semibold text-amber-700 dark:text-amber-400 tabular-nums">
                    {fmtINR(p.remaining_amount)}
                  </p>
                </div>
              </div>

              {isAdmin && (
                <button
                  type="button"
                  onClick={() => setEnrollPlan(p)}
                  className="pressable w-full rounded-full border border-slate-200 bg-white/80 py-2 text-[13px] font-medium text-slate-800 hover:bg-white dark:border-white/15 dark:bg-white/10 dark:text-white"
                >
                  Enroll Store Membership
                </button>
              )}
            </div>
          ))}
        </div>
      )}

      {showCreate && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-sm">
          <form onSubmit={handleCreatePlan} className="glass-surface w-full max-w-md rounded-3xl p-6 space-y-3.5">
            <div className="flex items-center justify-between">
              <h3 className="text-[17px] font-semibold text-slate-900 dark:text-white">Create Chit Plan</h3>
              <button type="button" onClick={() => setShowCreate(false)}>
                <X className="h-4 w-4 text-slate-500" />
              </button>
            </div>
            <input
              required
              placeholder="Plan Name (e.g. Daily 100000 Plan)"
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] dark:border-white/15 dark:bg-slate-900 dark:text-white"
            />
            <div className="grid grid-cols-2 gap-2">
              <input
                required
                type="number"
                placeholder="Chit Value"
                value={chitValue}
                onChange={(e) => setChitValue(e.target.value)}
                className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] tabular-nums dark:border-white/15 dark:bg-slate-900 dark:text-white"
              />
              <input
                required
                type="number"
                placeholder="Installment Amount"
                value={installment}
                onChange={(e) => setInstallment(e.target.value)}
                className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] tabular-nums dark:border-white/15 dark:bg-slate-900 dark:text-white"
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <select
                value={frequency}
                onChange={(e) => setFrequency(e.target.value)}
                className="rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] dark:border-white/15 dark:bg-slate-900 dark:text-white"
              >
                <option value="daily">Daily</option>
                <option value="weekly">Weekly</option>
                <option value="monthly">Monthly</option>
              </select>
              <input
                required
                type="number"
                placeholder="Duration"
                value={duration}
                onChange={(e) => setDuration(e.target.value)}
                className="rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] tabular-nums dark:border-white/15 dark:bg-slate-900 dark:text-white"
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
              Create Plan
            </button>
          </form>
        </div>
      )}

      {enrollPlan && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-sm">
          <form onSubmit={handleEnroll} className="glass-surface w-full max-w-md rounded-3xl p-6 space-y-3.5">
            <div className="flex items-center justify-between">
              <h3 className="text-[17px] font-semibold text-slate-900 dark:text-white">
                Enroll in {enrollPlan.name}
              </h3>
              <button type="button" onClick={() => setEnrollPlan(null)}>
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
                  {s.store_code} — {s.name}
                </option>
              ))}
            </select>
            <input
              placeholder="Membership Label (e.g. Primary, Slot 2)"
              value={memberLabel}
              onChange={(e) => setMemberLabel(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] dark:border-white/15 dark:bg-slate-900 dark:text-white"
            />
            <input
              type="number"
              min="1"
              placeholder="Initial installment schedules to generate"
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
              Set as default membership for voice collection
            </label>
            <button
              type="submit"
              className="pressable w-full rounded-full bg-slate-900 py-2.5 text-[14px] font-semibold text-white dark:bg-white dark:text-slate-900"
            >
              Enroll Store
            </button>
          </form>
        </div>
      )}
    </div>
  );
}
