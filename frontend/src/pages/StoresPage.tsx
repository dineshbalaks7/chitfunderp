import { useCallback, useEffect, useState } from 'react';
import { Pencil, Plus, Search, X } from 'lucide-react';
import { apiFetch } from '../api';
import type { ErpStore } from '../types';

const fmtINR = (val: string) =>
  new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 }).format(
    Number(val) || 0,
  );

const SECTION_SUGGESTIONS = ['A', 'B', 'C', 'அ', 'ஆ', 'இ', 'க'];

export function StoresPage({ isAdmin }: { isAdmin: boolean }) {
  const [customers, setCustomers] = useState<ErpStore[]>([]);
  const [sections, setSections] = useState<string[]>([]);
  const [selectedSection, setSelectedSection] = useState<string>('');
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [showCreate, setShowCreate] = useState(false);
  const [editing, setEditing] = useState<ErpStore | null>(null);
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
      // Append locally instead of reloading the entire table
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
      // Patch only the edited customer in state — no full reload or loading flicker
      const updated = res.store;
      setCustomers((prev) => {
        if (selectedSection && updated.section !== selectedSection) {
          return prev.filter((c) => c.id !== updated.id);
        }
        return prev.map((c) => (c.id === updated.id ? updated : c));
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
            Customers
          </h2>
          <p className="text-[13px] text-slate-500 dark:text-slate-400">
            Organize customers by groups (e.g. A, B, C or Tamil letters அ, ஆ, இ) and voice aliases.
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
            Add Customer
          </button>
        )}
      </div>

      {/* Search & Section Filter Bar */}
      <div className="space-y-2.5">
        <div className="glass-surface-subtle flex items-center gap-2 rounded-2xl px-3.5 py-2.5">
          <Search className="h-4 w-4 text-slate-400" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by customer name, code, group, or Tamil/English alias..."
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
              All Groups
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
                Group {sec}
              </button>
            ))}
          </div>
        )}
      </div>

      {error && (
        <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-[13px] text-rose-700">
          {error}
        </div>
      )}

      <section className="glass-surface rounded-3xl overflow-hidden">
        {loading ? (
          <div className="p-8 text-center text-sm text-slate-400">Loading customers...</div>
        ) : customers.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-400">No customers found.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[13px]">
              <thead className="bg-slate-50/70 text-[11px] font-semibold tracking-wider text-slate-500 uppercase dark:bg-white/5 dark:text-slate-400">
                <tr>
                  <th className="px-5 py-3">Code</th>
                  <th className="px-5 py-3">Group</th>
                  <th className="px-5 py-3">Customer Name</th>
                  <th className="px-5 py-3">Voice Aliases</th>
                  <th className="px-5 py-3">Collected</th>
                  <th className="px-5 py-3 text-right">Outstanding</th>
                  {isAdmin && <th className="px-5 py-3 text-right">Edit</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200/50 dark:divide-white/5">
                {customers.map((c) => (
                  <tr key={c.id} className="hover:bg-white/40 dark:hover:bg-white/5">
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
                      <div className="flex flex-wrap gap-1">
                        {c.aliases.map((a) => (
                          <span
                            key={a}
                            className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-medium text-slate-700 dark:bg-white/10 dark:text-slate-200"
                          >
                            {a}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="px-5 py-3 text-emerald-700 dark:text-emerald-400 tabular-nums">
                      {fmtINR(c.collected_amount)}
                    </td>
                    <td className="px-5 py-3 text-right font-semibold text-slate-900 dark:text-white tabular-nums">
                      {fmtINR(c.outstanding_balance)}
                    </td>
                    {isAdmin && (
                      <td className="px-5 py-3 text-right">
                        <button
                          type="button"
                          onClick={() => openEdit(c)}
                          className="pressable inline-flex h-8 w-8 items-center justify-center rounded-full text-slate-400 hover:bg-slate-200/60 hover:text-slate-900 dark:hover:bg-white/10 dark:hover:text-white"
                          aria-label={`Edit ${c.name}`}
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

      {/* Create / Edit Customer Modal */}
      {(showCreate || editing) && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-sm">
          <form
            onSubmit={editing ? handleUpdate : handleCreate}
            className="glass-surface w-full max-w-md rounded-3xl p-6 space-y-3.5"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-[17px] font-semibold text-slate-900 dark:text-white">
                {editing ? 'Edit Customer' : 'New Customer'}
              </h3>
              <button
                type="button"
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
              placeholder="Customer Name (e.g. AK Commission)"
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] dark:border-white/15 dark:bg-slate-900 dark:text-white"
            />

            <div>
              <input
                placeholder="Group (e.g. A, B, C or அ, ஆ, இ)"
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
                  Customer code auto-generates as{' '}
                  <span className="font-mono font-semibold text-slate-700 dark:text-slate-200">
                    {(section.trim() || 'CUST').toUpperCase()}-001
                  </span>{' '}
                  (next available number).
                </p>
              )}
            </div>

            <div className="grid grid-cols-2 gap-2">
              <input
                placeholder="Owner / Contact Name"
                value={owner}
                onChange={(e) => setOwner(e.target.value)}
                className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] dark:border-white/15 dark:bg-slate-900 dark:text-white"
              />
              <input
                placeholder="Mobile"
                value={mobile}
                onChange={(e) => setMobile(e.target.value)}
                className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] dark:border-white/15 dark:bg-slate-900 dark:text-white"
              />
            </div>
            <input
              placeholder={
                editing
                  ? 'Voice aliases (comma separated, e.g. AK, A K, ஏ கே)'
                  : 'Voice aliases (optional — auto-generated if left blank)'
              }
              value={aliasesText}
              onChange={(e) => setAliasesText(e.target.value)}
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[14px] dark:border-white/15 dark:bg-slate-900 dark:text-white"
            />
            <button
              type="submit"
              className="pressable w-full rounded-full bg-slate-900 py-2.5 text-[14px] font-semibold text-white dark:bg-white dark:text-slate-900"
            >
              {editing ? 'Save Changes' : 'Create Customer'}
            </button>
          </form>
        </div>
      )}
    </div>
  );
}
