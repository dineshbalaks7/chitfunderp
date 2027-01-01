import { useTranslation } from '../language';
import { useEffect, useState } from 'react';
import { Save } from 'lucide-react';
import { apiFetch } from '../api';
import type { AuthUser } from '../types';

export function SettingsPage() {
  const t = useTranslation();
  const [users, setUsers] = useState<AuthUser[]>([]);
  const [brandName, setBrandName] = useState('Sivalingam Chit Funds');
  const [backdateDays, setBackdateDays] = useState(0);
  const [retentionDays, setRetentionDays] = useState(30);
  const [retainAudio, setRetainAudio] = useState(false);
  const [requireAlloc, setRequireAlloc] = useState(true);
  const [logs, setLogs] = useState<Array<{ id: string; action: string; entity_type: string; created_at: string }>>([]);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      apiFetch<any>('/api/settings'),
      apiFetch<{ users: AuthUser[] }>('/api/users'),
      apiFetch<{ logs: Array<{ id: string; action: string; entity_type: string; created_at: string }> }>('/api/audit-logs?limit=25'),
    ]).then(([cfg, uRes, lRes]) => {
      setBrandName(cfg.brand_display_name);
      setBackdateDays(cfg.allow_agent_backdated_days);
      setRetentionDays(cfg.transcript_retention_days);
      setRetainAudio(cfg.retain_raw_audio);
      setRequireAlloc(cfg.require_membership_allocation);
      setUsers(uRes.users);
      setLogs(lRes.logs);
    });
  }, []);

  const saveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiFetch('/api/settings', {
      method: 'PATCH',
      body: JSON.stringify({
        brand_display_name: brandName,
        allow_agent_backdated_days: Number(backdateDays),
        transcript_retention_days: Number(retentionDays),
        retain_raw_audio: retainAudio,
        require_membership_allocation: requireAlloc,
      }),
    });
    setMsg('Organization settings saved.');
  };

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-[22px] font-semibold tracking-[-0.02em] text-slate-900 dark:text-white">
          {t('Organization Settings & Audit')}
        </h2>
        <p className="text-[13px] text-slate-500 dark:text-slate-400">
          {t('Administrator controls for privacy, backdating rules, users, and audit logs.')}
        </p>
      </div>

      {msg && (
        <div className="rounded-2xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-[13px] text-emerald-800">
          {t(msg)}
        </div>
      )}

      <form onSubmit={saveSettings} className="glass-surface rounded-3xl p-6 space-y-4">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <div>
            <label className="mb-1 block text-[12px] font-medium text-slate-600 dark:text-slate-300">
              {t('Brand Name')}
            </label>
            <input
              value={brandName}
              onChange={(e) => setBrandName(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] dark:border-white/15 dark:bg-slate-900 dark:text-white"
            />
          </div>
          <div>
            <label className="mb-1 block text-[12px] font-medium text-slate-600 dark:text-slate-300">
              {t('Agent Backdated Days Limit')}
            </label>
            <input
              type="number"
              min={0}
              max={30}
              value={backdateDays}
              onChange={(e) => setBackdateDays(Number(e.target.value))}
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] tabular-nums dark:border-white/15 dark:bg-slate-900 dark:text-white"
            />
          </div>
          <div>
            <label className="mb-1 block text-[12px] font-medium text-slate-600 dark:text-slate-300">
              {t('Transcript Retention (days)')}
            </label>
            <input
              type="number"
              min={1}
              max={365}
              value={retentionDays}
              onChange={(e) => setRetentionDays(Number(e.target.value))}
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] tabular-nums dark:border-white/15 dark:bg-slate-900 dark:text-white"
            />
          </div>
        </div>
        <div className="flex flex-wrap gap-6 text-[13px] text-slate-700 dark:text-slate-300">
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={requireAlloc}
              onChange={(e) => setRequireAlloc(e.target.checked)}
            />
            {t('Require membership allocation when a store has multiple plans')}
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={retainAudio}
              onChange={(e) => setRetainAudio(e.target.checked)}
            />
            {t('Retain raw audio (off by default)')}
          </label>
        </div>
        <button
          type="submit"
          className="pressable inline-flex items-center gap-2 rounded-full bg-slate-900 px-5 py-2.5 text-[13px] font-semibold text-white dark:bg-white dark:text-slate-900"
        >
          <Save className="h-4 w-4" />
          {t('Save Settings')}
        </button>
      </form>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <section className="glass-surface rounded-3xl p-5">
          <h3 className="mb-3 text-[15px] font-semibold text-slate-900 dark:text-white">{t('Users')}</h3>
          <ul className="divide-y divide-slate-200/50 text-[13px] dark:divide-white/5">
            {users.map((u) => (
              <li key={u.id} className="flex items-center justify-between py-2.5">
                <div>
                  <p className="font-medium text-slate-900 dark:text-white">{u.full_name}</p>
                  <p className="text-[12px] text-slate-500">{u.email}</p>
                </div>
                <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-semibold uppercase text-slate-700 dark:bg-white/10 dark:text-slate-200">
                  {t(u.role)}
                </span>
              </li>
            ))}
          </ul>
        </section>

        <section className="glass-surface rounded-3xl p-5">
          <h3 className="mb-3 text-[15px] font-semibold text-slate-900 dark:text-white">{t('Recent Audit Activity')}</h3>
          <ul className="divide-y divide-slate-200/50 text-[12px] dark:divide-white/5">
            {logs.map((l) => (
              <li key={l.id} className="flex items-center justify-between py-2">
                <span className="font-medium text-slate-800 dark:text-slate-200">{t(l.action)}</span>
                <span className="text-slate-400 tabular-nums">{l.created_at.slice(0, 19).replace('T', ' ')}</span>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
