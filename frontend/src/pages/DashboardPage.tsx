import { useTranslation } from '../language';
import { useEffect, useState } from 'react';
import { Mic, TrendingUp, Store as StoreIcon, Layers, AlertCircle, CheckCircle2 } from 'lucide-react';
import { apiFetch } from '../api';

interface DashboardData {
  kpis: {
    todays_total: string;
    expected_today: string;
    outstanding_total: string;
    active_stores: number;
    stores_collected_today: number;
    stores_pending_today: number;
    active_memberships: number;
  };
  collector_performance: Array<{
    agent_id: string;
    agent_name: string;
    entry_count: number;
    total_amount: string;
  }>;
  daily_trend: Array<{ date: string; amount: string }>;
  recent_transactions: Array<{
    id: string;
    store_name: string;
    store_section?: string | null;
    agent_name: string;
    amount: string;
    payment_method: string;
    source: string;
    status: string;
    collection_date: string;
  }>;
}

const fmtINR = (val: string | number) =>
  new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 2,
  }).format(Number(val) || 0);

export function DashboardPage({ onOpenVoice }: { onOpenVoice: () => void }) {
  const t = useTranslation();
  const [data, setData] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    apiFetch<DashboardData>('/api/dashboard')
      .then((res) => {
        if (active) {
          setData(res);
          setError(null);
        }
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  if (loading) {
    return (
      <div className="space-y-4">
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {[1, 2, 3, 4].map((k) => (
            <div key={k} className="glass-surface h-28 animate-pulse rounded-3xl" />
          ))}
        </div>
        <div className="glass-surface h-64 animate-pulse rounded-3xl" />
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="glass-surface rounded-3xl p-6 text-center text-sm text-rose-600 dark:text-rose-400">
        {t(error ?? 'Could not load dashboard metrics.')}
      </div>
    );
  }

  const maxTrend = Math.max(1, ...data.daily_trend.map((d) => Number(d.amount) || 0));

  return (
    <div className="space-y-5">
      {/* Header row with quick voice action */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-[22px] font-semibold tracking-[-0.02em] text-slate-900 dark:text-white">
            {t('Today’s Overview')}
          </h2>
          <p className="text-[13px] text-slate-500 dark:text-slate-400">
            {t('Live figures derived directly from PostgreSQL ledger records')}
          </p>
        </div>
        <button
          type="button"
          onClick={onOpenVoice}
          className="pressable inline-flex items-center gap-2 rounded-full bg-slate-900 px-5 py-2.5 text-[13px] font-semibold text-white shadow-sm hover:bg-slate-800 dark:bg-white dark:text-slate-900"
        >
          <Mic className="h-4 w-4" />
          {t('Quick Voice Collect')}
        </button>
      </div>

      {/* Primary KPI Grid */}
      <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          label={t('Collected Today')}
          value={fmtINR(data.kpis.todays_total)}
          sub={t('Expected today: {0}', fmtINR(data.kpis.expected_today))}
          icon={TrendingUp}
          accent="text-emerald-600 bg-emerald-50 dark:bg-emerald-500/15 dark:text-emerald-400"
        />
        <KpiCard
          label={t('Outstanding Ledger')}
          value={fmtINR(data.kpis.outstanding_total)}
          sub={t('Debits minus validated credits')}
          icon={AlertCircle}
          accent="text-amber-600 bg-amber-50 dark:bg-amber-500/15 dark:text-amber-400"
        />
        <KpiCard
          label={t('Stores Progress')}
          value={`${data.kpis.stores_collected_today} / ${data.kpis.active_stores}`}
          sub={t('{0} pending today', data.kpis.stores_pending_today)}
          icon={StoreIcon}
          accent="text-sky-600 bg-sky-50 dark:bg-sky-500/15 dark:text-sky-400"
        />
        <KpiCard
          label={t('Active Memberships')}
          value={String(data.kpis.active_memberships)}
          sub={t('Enrolled across active chit plans')}
          icon={Layers}
          accent="text-indigo-600 bg-indigo-50 dark:bg-indigo-500/15 dark:text-indigo-400"
        />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        {/* 7-Day Trend */}
        <section className="glass-surface rounded-3xl p-5 lg:col-span-2">
          <div className="mb-4 flex items-center justify-between">
            <h3 className="text-[15px] font-semibold text-slate-900 dark:text-white">
              {t('7-Day Collection Trend')}
            </h3>
            <span className="text-[12px] text-slate-500 dark:text-slate-400">{t('Confirmed only')}</span>
          </div>
          <div className="flex h-44 items-end gap-2 sm:gap-3">
            {data.daily_trend.map((pt) => {
              const val = Number(pt.amount) || 0;
              const pct = Math.max(4, Math.round((val / maxTrend) * 100));
              const label = pt.date.slice(5);
              return (
                <div key={pt.date} className="flex flex-1 flex-col items-center gap-2">
                  <div className="flex h-36 w-full items-end">
                    <div
                      title={`${pt.date}: ${fmtINR(val)}`}
                      className="w-full rounded-xl bg-gradient-to-t from-slate-900 to-slate-700 transition-all duration-300 dark:from-sky-500 dark:to-sky-400"
                      style={{ height: `${val === 0 ? 4 : pct}%`, opacity: val === 0 ? 0.18 : 1 }}
                    />
                  </div>
                  <span className="text-[11px] text-slate-500 dark:text-slate-400 tabular-nums">
                    {label}
                  </span>
                </div>
              );
            })}
          </div>
        </section>

        {/* Collector-wise performance */}
        <section className="glass-surface rounded-3xl p-5">
          <h3 className="mb-3 text-[15px] font-semibold text-slate-900 dark:text-white">
            {t('Collector Performance')}
          </h3>
          {data.collector_performance.length === 0 ? (
            <p className="py-8 text-center text-[13px] text-slate-400">
              {t('No collections recorded today yet.')}
            </p>
          ) : (
            <ul className="space-y-3">
              {data.collector_performance.map((row) => (
                <li
                  key={row.agent_id}
                  className="flex items-center justify-between rounded-2xl bg-slate-100/70 px-3.5 py-2.5 dark:bg-white/5"
                >
                  <div>
                    <p className="text-[14px] font-medium text-slate-900 dark:text-white">
                      {row.agent_name}
                    </p>
                    <p className="text-[12px] text-slate-500 dark:text-slate-400 tabular-nums">
                      {row.entry_count} {row.entry_count === 1 ? t('entry') : t('entries')}
                    </p>
                  </div>
                  <span className="text-[15px] font-semibold text-slate-900 dark:text-white tabular-nums">
                    {fmtINR(row.total_amount)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      {/* Recent Transactions */}
      <section className="glass-surface rounded-3xl overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-200/60 px-5 py-3.5 dark:border-white/10">
          <h3 className="text-[15px] font-semibold text-slate-900 dark:text-white">
            {t('Recent Transactions')}
          </h3>
        </div>
        {data.recent_transactions.length === 0 ? (
          <div className="px-5 py-10 text-center text-[13px] text-slate-400">
            {t('No transactions yet. Use Quick Voice Collect or Manual Entry to record your first collection.')}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[13px]">
              <thead className="bg-slate-50/70 text-[11px] font-semibold tracking-wider text-slate-500 uppercase dark:bg-white/5 dark:text-slate-400">
                <tr>
                  <th className="px-5 py-2.5">{t('Store')}</th>
                  <th className="px-5 py-2.5">{t('Collector')}</th>
                  <th className="px-5 py-2.5">{t('Method')}</th>
                  <th className="px-5 py-2.5">{t('Source')}</th>
                  <th className="px-5 py-2.5">{t('Status')}</th>
                  <th className="px-5 py-2.5 text-right">{t('Amount')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200/50 dark:divide-white/5">
                {data.recent_transactions.map((tx) => (
                  <tr key={tx.id} className="hover:bg-white/40 dark:hover:bg-white/5">
                    <td className="px-5 py-3 font-medium text-slate-900 dark:text-white">
                      <div className="flex items-center gap-2">
                        <span>{tx.store_name}</span>
                        {tx.store_section && (
                          <span className="inline-flex items-center rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-semibold text-indigo-700 dark:bg-indigo-500/15 dark:text-indigo-300">
                            {tx.store_section}
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="px-5 py-3 text-slate-600 dark:text-slate-300">
                      {tx.agent_name}
                    </td>
                    <td className="px-5 py-3 uppercase text-slate-500 dark:text-slate-400">
                      {t(tx.payment_method)}
                    </td>
                    <td className="px-5 py-3 capitalize text-slate-500 dark:text-slate-400">
                      {t(tx.source)}
                    </td>
                    <td className="px-5 py-3">
                      <span
                        className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${
                          tx.status === 'confirmed'
                            ? 'bg-emerald-50 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-400'
                            : 'bg-rose-50 text-rose-700 dark:bg-rose-500/15 dark:text-rose-400'
                        }`}
                      >
                        <CheckCircle2 className="h-3 w-3" />
                        {t(tx.status)}
                      </span>
                    </td>
                    <td className="px-5 py-3 text-right font-semibold text-slate-900 dark:text-white tabular-nums">
                      {fmtINR(tx.amount)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

function KpiCard({
  label,
  value,
  sub,
  icon: Icon,
  accent,
}: {
  label: string;
  value: string;
  sub: string;
  icon: React.ComponentType<{ className?: string }>;
  accent: string;
}) {
  return (
    <div className="glass-surface rounded-3xl p-5">
      <div className="flex items-start justify-between gap-2">
        <span className="text-[12px] font-medium text-slate-500 dark:text-slate-400">{label}</span>
        <div className={`flex h-8 w-8 items-center justify-center rounded-xl ${accent}`}>
          <Icon className="h-4 w-4" />
        </div>
      </div>
      <div className="mt-2 text-[26px] font-semibold tracking-[-0.03em] text-slate-950 dark:text-white tabular-nums">
        {value}
      </div>
      <p className="mt-1 text-[12px] text-slate-500 dark:text-slate-400">{sub}</p>
    </div>
  );
}
