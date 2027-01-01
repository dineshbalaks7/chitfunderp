import { useTranslation } from '../language';
import { useCallback, useEffect, useState } from 'react';
import { FileSpreadsheet, FileText } from 'lucide-react';
import { apiFetch, downloadFile } from '../api';

interface ReportRow {
  id: string;
  date: string;
  store_code: string;
  store_name: string;
  store_section?: string | null;
  agent_name: string;
  payment_method: string;
  source: string;
  status: string;
  amount: string;
}

const fmtINR = (val: string) =>
  new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 }).format(
    Number(val) || 0,
  );

export function ReportsPage() {
  const t = useTranslation();
  const [dateFrom, setDateFrom] = useState(() => new Date().toISOString().slice(0, 10));
  const [dateTo, setDateTo] = useState(() => new Date().toISOString().slice(0, 10));
  const [rows, setRows] = useState<ReportRow[]>([]);
  const [confirmedTotal, setConfirmedTotal] = useState('0.00');
  const [reversedTotal, setReversedTotal] = useState('0.00');
  const [loading, setLoading] = useState(true);
  const [exportErr, setExportErr] = useState<string | null>(null);

  const load = useCallback(() => {
    setLoading(true);
    const params = new URLSearchParams();
    if (dateFrom) params.set('date_from', dateFrom);
    if (dateTo) params.set('date_to', dateTo);
    apiFetch<{ rows: ReportRow[]; confirmed_total: string; reversed_total: string }>(
      `/api/reports/collections?${params.toString()}`,
    )
      .then((res) => {
        setRows(res.rows);
        setConfirmedTotal(res.confirmed_total);
        setReversedTotal(res.reversed_total);
      })
      .finally(() => setLoading(false));
  }, [dateFrom, dateTo]);

  useEffect(() => {
    load();
  }, [load]);

  const queryStr = new URLSearchParams({
    ...(dateFrom ? { date_from: dateFrom } : {}),
    ...(dateTo ? { date_to: dateTo } : {}),
  }).toString();

  const handleExport = async (kind: 'excel' | 'pdf') => {
    setExportErr(null);
    try {
      await downloadFile(
        `/api/reports/export/${kind}?${queryStr}`,
        kind === 'excel' ? 'sivalingam-collection-report.xlsx' : 'sivalingam-collection-report.pdf',
      );
    } catch (err: any) {
      setExportErr(err.message);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-[22px] font-semibold tracking-[-0.02em] text-slate-900 dark:text-white">
            {t('Financial Reports')}
          </h2>
          <p className="text-[13px] text-slate-500 dark:text-slate-400">
            {t('Export totals match PostgreSQL records exactly.')}
          </p>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => handleExport('excel')}
            className="pressable inline-flex items-center gap-1.5 rounded-full bg-emerald-600 px-4 py-2 text-[13px] font-semibold text-white"
          >
            <FileSpreadsheet className="h-4 w-4" />
            Excel (.xlsx)
          </button>
          <button
            type="button"
            onClick={() => handleExport('pdf')}
            className="pressable inline-flex items-center gap-1.5 rounded-full bg-slate-900 px-4 py-2 text-[13px] font-semibold text-white dark:bg-white dark:text-slate-900"
          >
            <FileText className="h-4 w-4" />
            PDF
          </button>
        </div>
      </div>

      <div className="glass-surface-subtle flex flex-wrap items-center gap-3 rounded-2xl p-3.5">
        <div className="flex items-center gap-2 text-[13px]">
          <span className="text-slate-500">{t('From')}</span>
          <input
            type="date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
            className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-[13px] dark:border-white/15 dark:bg-slate-900 dark:text-white"
          />
        </div>
        <div className="flex items-center gap-2 text-[13px]">
          <span className="text-slate-500">{t('To')}</span>
          <input
            type="date"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
            className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-[13px] dark:border-white/15 dark:bg-slate-900 dark:text-white"
          />
        </div>
        <div className="ml-auto flex flex-wrap gap-4 text-[13px] tabular-nums">
          <span className="text-slate-600 dark:text-slate-300">
            {t('Confirmed:')} <strong className="text-emerald-700 dark:text-emerald-400">{fmtINR(confirmedTotal)}</strong>
          </span>
          <span className="text-slate-600 dark:text-slate-300">
            {t('Reversed:')} <strong className="text-rose-600 dark:text-rose-400">{fmtINR(reversedTotal)}</strong>
          </span>
        </div>
      </div>

      {exportErr && (
        <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-2 text-[13px] text-rose-700">
          {t(exportErr)}
        </div>
      )}

      <section className="glass-surface rounded-3xl overflow-hidden">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-400">{t('Loading report...')}</div>
        ) : rows.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-400">
            {t('No collection entries in the selected date range.')}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[13px]">
              <thead className="bg-slate-50/70 text-[11px] font-semibold tracking-wider text-slate-500 uppercase dark:bg-white/5 dark:text-slate-400">
                <tr>
                  <th className="px-5 py-3">{t('Date')}</th>
                  <th className="px-5 py-3">{t('Store')}</th>
                  <th className="px-5 py-3">{t('Collector')}</th>
                  <th className="px-5 py-3">{t('Method')}</th>
                  <th className="px-5 py-3">{t('Status')}</th>
                  <th className="px-5 py-3 text-right">{t('Amount')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200/50 dark:divide-white/5">
                {rows.map((r) => (
                  <tr key={r.id}>
                    <td className="px-5 py-3 tabular-nums text-slate-600 dark:text-slate-300">{r.date}</td>
                    <td className="px-5 py-3 font-medium text-slate-900 dark:text-white">
                      <div className="flex items-center gap-2">
                        <span>{r.store_name}</span>
                        {r.store_section && (
                          <span className="inline-flex items-center rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-semibold text-indigo-700 dark:bg-indigo-500/15 dark:text-indigo-300">
                            {r.store_section}
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="px-5 py-3 text-slate-600 dark:text-slate-300">{r.agent_name}</td>
                    <td className="px-5 py-3 uppercase text-slate-500">{t(r.payment_method)}</td>
                    <td className="px-5 py-3 uppercase text-[11px] font-semibold">{t(r.status)}</td>
                    <td className="px-5 py-3 text-right font-semibold tabular-nums text-slate-900 dark:text-white">
                      {fmtINR(r.amount)}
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
