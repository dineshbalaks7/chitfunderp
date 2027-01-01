import { useTranslation } from '../language';
import { useEffect, useState } from 'react';
import { CheckCircle2 } from 'lucide-react';
import { apiFetch } from '../api';
import type { ErpStore } from '../types';

export function ManualCollectPage() {
  const t = useTranslation();
  const [stores, setStores] = useState<ErpStore[]>([]);
  const [memberships, setMemberships] = useState<Array<{ id: string; plan_name: string; member_label: string; is_default_for_store: boolean }>>([]);
  const [storeId, setStoreId] = useState('');
  const [membershipId, setMembershipId] = useState('');
  const [amount, setAmount] = useState('');
  const [paymentMethod, setPaymentMethod] = useState<'cash' | 'upi' | 'bank'>('cash');
  const [collDate, setCollDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [remarks, setRemarks] = useState('');
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);

  useEffect(() => {
    apiFetch<{ stores: ErpStore[] }>('/api/stores').then((res) => {
      setStores(res.stores);
      if (res.stores[0]) setStoreId(res.stores[0].id);
    });
  }, []);

  useEffect(() => {
    if (!storeId) return;
    apiFetch<{ memberships: Array<{ id: string; plan_name: string; member_label: string; is_default_for_store: boolean }> }>(
      `/api/chits/memberships?store_id=${storeId}`,
    ).then((res) => {
      setMemberships(res.memberships);
      const def = res.memberships.find((m) => m.is_default_for_store) ?? res.memberships[0];
      setMembershipId(def?.id ?? '');
    });
  }, [storeId]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setMessage(null);
    try {
      await apiFetch('/api/collections/manual', {
        method: 'POST',
        body: JSON.stringify({
          store_id: storeId,
          membership_id: membershipId || null,
          amount: Number(amount),
          payment_method: paymentMethod,
          collection_date: collDate,
          remarks: remarks || null,
          client_transaction_id: `man_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
        }),
      });
      setMessage({ kind: 'ok', text: `Recorded ₹${amount} collection and updated ledger atomically.` });
      setAmount('');
      setRemarks('');
    } catch (err: any) {
      setMessage({ kind: 'err', text: err.message });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="mx-auto max-w-xl space-y-5">
      <div>
        <h2 className="text-[22px] font-semibold tracking-[-0.02em] text-slate-900 dark:text-white">
          {t('Manual Collection Entry')}
        </h2>
        <p className="text-[13px] text-slate-500 dark:text-slate-400">
          {t('Updates collection history, ledger entries, and installment schedules atomically.')}
        </p>
      </div>

      {message && (
        <div
          className={`rounded-2xl border px-4 py-3 text-[13px] ${
            message.kind === 'ok'
              ? 'border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-300'
              : 'border-rose-200 bg-rose-50 text-rose-800 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-300'
          }`}
        >
          {t(message.text)}
        </div>
      )}

      <form onSubmit={handleSubmit} className="glass-surface rounded-3xl p-6 space-y-4">
        <div>
          <label className="mb-1.5 block text-[12px] font-medium text-slate-600 dark:text-slate-300">
            {t('Store')}
          </label>
          <select
            required
            value={storeId}
            onChange={(e) => setStoreId(e.target.value)}
            className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-[14px] text-slate-900 dark:border-white/15 dark:bg-slate-900 dark:text-white"
          >
            {stores.map((s) => (
              <option key={s.id} value={s.id}>
                {s.store_code} — {s.name}
              </option>
            ))}
          </select>
        </div>

        {memberships.length > 0 && (
          <div>
            <label className="mb-1.5 block text-[12px] font-medium text-slate-600 dark:text-slate-300">
              {t('Chit Membership')}
            </label>
            <select
              value={membershipId}
              onChange={(e) => setMembershipId(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-[14px] text-slate-900 dark:border-white/15 dark:bg-slate-900 dark:text-white"
            >
              {memberships.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.plan_name} ({m.member_label}){m.is_default_for_store ? t(' · Default') : ''}
                </option>
              ))}
            </select>
          </div>
        )}

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label className="mb-1.5 block text-[12px] font-medium text-slate-600 dark:text-slate-300">
              {t('Amount (INR)')}
            </label>
            <input
              type="number"
              required
              min="1"
              step="0.01"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              placeholder="500.00"
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-[16px] font-semibold text-slate-900 tabular-nums dark:border-white/15 dark:bg-slate-900 dark:text-white"
            />
          </div>
          <div>
            <label className="mb-1.5 block text-[12px] font-medium text-slate-600 dark:text-slate-300">
              {t('Collection Date')}
            </label>
            <input
              type="date"
              required
              value={collDate}
              onChange={(e) => setCollDate(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-[14px] text-slate-900 dark:border-white/15 dark:bg-slate-900 dark:text-white"
            />
          </div>
        </div>

        <div>
          <label className="mb-1.5 block text-[12px] font-medium text-slate-600 dark:text-slate-300">
            {t('Payment Method')}
          </label>
          <div className="grid grid-cols-3 gap-2">
            {(['cash', 'upi', 'bank'] as const).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setPaymentMethod(m)}
                className={`pressable rounded-xl border py-2.5 text-[13px] font-semibold uppercase ${
                  paymentMethod === m
                    ? 'border-slate-900 bg-slate-900 text-white dark:border-white dark:bg-white dark:text-slate-900'
                    : 'border-slate-200 bg-white text-slate-600 dark:border-white/10 dark:bg-white/5 dark:text-slate-300'
                }`}
              >
                {t(m)}
              </button>
            ))}
          </div>
        </div>

        <div>
          <label className="mb-1.5 block text-[12px] font-medium text-slate-600 dark:text-slate-300">
            {t('Remarks (optional)')}
          </label>
          <input
            type="text"
            value={remarks}
            onChange={(e) => setRemarks(e.target.value)}
            placeholder={t("Receipt note...")}
            className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-[14px] text-slate-900 dark:border-white/15 dark:bg-slate-900 dark:text-white"
          />
        </div>

        <button
          type="submit"
          disabled={saving}
          className="pressable flex w-full items-center justify-center gap-2 rounded-full bg-slate-900 py-3 text-[14px] font-semibold text-white hover:bg-slate-800 disabled:opacity-50 dark:bg-white dark:text-slate-900"
        >
          <CheckCircle2 className="h-4 w-4" />
          {saving ? t('Saving...') : t('Record Collection')}
        </button>
      </form>
    </div>
  );
}
