import { useEffect, useState } from 'react';
import {
  FileBarChart2,
  History,
  Layers,
  LayoutDashboard,
  LogOut,
  Mic,
  Moon,
  PlusCircle,
  Settings,
  Store,
  Sun,
} from 'lucide-react';
import { apiFetch, getToken, setToken } from './api';
import { ChitPlansPage } from './pages/ChitPlansPage';
import { CollectionsPage } from './pages/CollectionsPage';
import { DashboardPage } from './pages/DashboardPage';
import { ManualCollectPage } from './pages/ManualCollectPage';
import { ReportsPage } from './pages/ReportsPage';
import { SettingsPage } from './pages/SettingsPage';
import { StoresPage } from './pages/StoresPage';
import { VoiceCollectPage } from './pages/VoiceCollectPage';
import type { AuthUser } from './types';

type Tab =
  | 'dashboard'
  | 'voice'
  | 'manual'
  | 'stores'
  | 'chits'
  | 'collections'
  | 'reports'
  | 'settings';

export default function App() {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [tab, setTab] = useState<Tab>('dashboard');
  const [dark, setDark] = useState(() => localStorage.getItem('sivalingam_theme') === 'dark');

  // Login state
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [loginError, setLoginError] = useState<string | null>(null);
  const [signingIn, setSigningIn] = useState(false);

  useEffect(() => {
    const root = document.documentElement;
    if (dark) root.classList.add('dark');
    else root.classList.remove('dark');
    localStorage.setItem('sivalingam_theme', dark ? 'dark' : 'light');
  }, [dark]);

  useEffect(() => {
    const token = getToken();
    if (!token) {
      setCheckingAuth(false);
      return;
    }
    apiFetch<{ user: AuthUser }>('/api/auth/me')
      .then((res) => setUser(res.user))
      .catch(() => setToken(null))
      .finally(() => setCheckingAuth(false));
  }, []);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setSigningIn(true);
    setLoginError(null);
    try {
      const res = await apiFetch<{ access_token: string; user: AuthUser }>('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email, password }),
      });
      setToken(res.access_token);
      setUser(res.user);
      setTab('dashboard');
    } catch (err: any) {
      setLoginError(err.message ?? 'Invalid credentials');
    } finally {
      setSigningIn(false);
    }
  };

  const handleLogout = () => {
    setToken(null);
    setUser(null);
  };

  if (checkingAuth) {
    return (
      <div className="ambient-canvas flex min-h-dvh items-center justify-center text-sm text-slate-500">
        Loading Sivalingam Chit Funds ERP...
      </div>
    );
  }

  if (!user) {
    return (
      <div className="ambient-canvas flex min-h-dvh items-center justify-center p-4">
        <div className="glass-surface w-full max-w-sm rounded-[32px] p-7">
          <div className="mb-6 flex flex-col items-center text-center">
            <div className="mb-3 overflow-hidden rounded-2xl bg-white p-2 shadow-sm ring-1 ring-slate-200/70">
              <img
                src="/logo.jpg"
                alt="Sivalingam Chit Funds"
                className="h-24 w-auto object-contain"
              />
            </div>
            <h1 className="sr-only">Sivalingam Chit Funds</h1>
            <p className="mt-0.5 text-[13px] text-slate-500 dark:text-slate-400">
              Sign in to Daily Collection ERP
            </p>
          </div>

          {loginError && (
            <div className="mb-4 rounded-2xl border border-rose-200 bg-rose-50 px-3.5 py-2 text-[13px] text-rose-700 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-300">
              {loginError}
            </div>
          )}

          <form onSubmit={handleLogin} className="space-y-3.5">
            <div>
              <label className="mb-1 block text-[12px] font-medium text-slate-600 dark:text-slate-300">
                Email
              </label>
              <input
                type="email"
                required
                autoComplete="username"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="name@sivalingam.local"
                className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-[14px] text-slate-900 focus:border-slate-400 focus:outline-none dark:border-white/15 dark:bg-slate-900 dark:text-white"
              />
            </div>
            <div>
              <label className="mb-1 block text-[12px] font-medium text-slate-600 dark:text-slate-300">
                Password
              </label>
              <input
                type="password"
                required
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-[14px] text-slate-900 focus:border-slate-400 focus:outline-none dark:border-white/15 dark:bg-slate-900 dark:text-white"
              />
            </div>
            <button
              type="submit"
              disabled={signingIn}
              className="pressable mt-2 w-full rounded-full bg-slate-900 py-3 text-[14px] font-semibold text-white shadow-sm hover:bg-slate-800 disabled:opacity-50 dark:bg-white dark:text-slate-900"
            >
              {signingIn ? 'Signing in...' : 'Sign In'}
            </button>
          </form>

          <button
            type="button"
            onClick={() => setDark((d) => !d)}
            className="mt-5 flex w-full items-center justify-center gap-1.5 text-[12px] text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
          >
            {dark ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
            {dark ? 'Switch to Light Mode' : 'Switch to Dark Mode'}
          </button>
        </div>
      </div>
    );
  }

  const isAdmin = user.role === 'admin';
  const navItems: Array<{ id: Tab; label: string; icon: React.ComponentType<{ className?: string }>; adminOnly?: boolean }> = [
    { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { id: 'voice', label: 'Voice Collect', icon: Mic },
    { id: 'manual', label: 'Manual Entry', icon: PlusCircle },
    { id: 'stores', label: 'Customers', icon: Store },
    { id: 'chits', label: 'EMI Chits', icon: Layers },
    { id: 'collections', label: 'History', icon: History },
    { id: 'reports', label: 'Reports', icon: FileBarChart2 },
    { id: 'settings', label: 'Settings', icon: Settings, adminOnly: true },
  ];
  const visibleNav = navItems.filter((n) => !n.adminOnly || isAdmin);

  return (
    <div className="ambient-canvas min-h-dvh flex">
      {/* Desktop Sidebar (fixed to viewport) */}
      <aside className="hidden lg:flex lg:fixed lg:inset-y-0 lg:left-0 lg:z-30 w-64 shrink-0 flex-col justify-between overflow-y-auto border-r border-slate-200/60 bg-white/75 p-4 backdrop-blur-xl dark:border-white/10 dark:bg-slate-950/75">
        <div>
          <div className="mb-6 flex items-center gap-2.5 px-1 pt-1">
            <div className="h-10 w-10 shrink-0 overflow-hidden rounded-xl bg-white p-0.5 shadow-sm ring-1 ring-slate-200/70">
              <img
                src="/logo.jpg"
                alt="Sivalingam Chit Funds"
                className="h-full w-full object-contain"
              />
            </div>
            <div className="min-w-0">
              <p className="truncate text-[14px] font-semibold text-slate-900 dark:text-white">
                {user.organization_name}
              </p>
              <p className="truncate text-[11px] text-slate-500 capitalize">{user.role} workspace</p>
            </div>
          </div>

          <nav className="space-y-1">
            {visibleNav.map((item) => {
              const Icon = item.icon;
              const active = tab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setTab(item.id)}
                  className={`pressable flex w-full items-center gap-2.5 rounded-xl px-3 py-2.5 text-[13px] font-medium ${
                    active
                      ? 'bg-slate-900 text-white shadow-sm dark:bg-white dark:text-slate-900'
                      : 'text-slate-600 hover:bg-slate-200/50 hover:text-slate-900 dark:text-slate-300 dark:hover:bg-white/10'
                  }`}
                >
                  <Icon className="h-4 w-4" />
                  {item.label}
                </button>
              );
            })}
          </nav>
        </div>

        <div className="space-y-2 border-t border-slate-200/60 pt-3 dark:border-white/10">
          <div className="px-2">
            <p className="truncate text-[13px] font-medium text-slate-900 dark:text-white">
              {user.full_name}
            </p>
            <p className="truncate text-[11px] text-slate-500">{user.email}</p>
          </div>
          <div className="flex gap-1.5">
            <button
              type="button"
              onClick={() => setDark((d) => !d)}
              className="pressable flex flex-1 items-center justify-center gap-1.5 rounded-xl border border-slate-200 bg-white/80 py-2 text-[12px] font-medium text-slate-700 dark:border-white/10 dark:bg-white/5 dark:text-slate-200"
            >
              {dark ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
              {dark ? 'Light' : 'Dark'}
            </button>
            <button
              type="button"
              onClick={handleLogout}
              className="pressable flex flex-1 items-center justify-center gap-1.5 rounded-xl border border-slate-200 bg-white/80 py-2 text-[12px] font-medium text-rose-600 dark:border-white/10 dark:bg-white/5"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign out
            </button>
          </div>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col lg:pl-64">
        {/* Mobile Top Bar */}
        <header className="sticky top-0 z-20 flex items-center justify-between border-b border-slate-200/60 bg-white/75 px-4 py-2.5 backdrop-blur-xl lg:hidden dark:border-white/10 dark:bg-slate-950/75">
          <div className="flex items-center gap-2">
            <div className="h-8 w-8 shrink-0 overflow-hidden rounded-lg bg-white p-0.5 shadow-sm ring-1 ring-slate-200/70">
              <img
                src="/logo.jpg"
                alt="Sivalingam Chit Funds"
                className="h-full w-full object-contain"
              />
            </div>
            <span className="text-[15px] font-semibold text-slate-900 dark:text-white">
              Sivalingam Chit Funds
            </span>
          </div>
          <div className="flex items-center gap-2">
            <button type="button" onClick={() => setDark((d) => !d)} className="p-1.5 text-slate-600 dark:text-slate-300">
              {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
            <button type="button" onClick={handleLogout} className="p-1.5 text-rose-600">
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-5 pb-24 lg:px-8 lg:py-7 lg:pb-10">
          {tab === 'dashboard' && <DashboardPage onOpenVoice={() => setTab('voice')} />}
          {tab === 'voice' && <VoiceCollectPage />}
          {tab === 'manual' && <ManualCollectPage />}
          {tab === 'stores' && <StoresPage isAdmin={isAdmin} />}
          {tab === 'chits' && <ChitPlansPage isAdmin={isAdmin} />}
          {tab === 'collections' && <CollectionsPage isAdmin={isAdmin} />}
          {tab === 'reports' && <ReportsPage />}
          {tab === 'settings' && isAdmin && <SettingsPage />}
        </main>

        {/* Mobile Bottom Navigation */}
        <nav className="fixed right-0 bottom-0 left-0 z-30 flex items-center justify-around border-t border-slate-200/70 bg-white/85 px-1 py-2 backdrop-blur-xl lg:hidden dark:border-white/10 dark:bg-slate-950/85">
          {visibleNav.slice(0, 5).map((item) => {
            const Icon = item.icon;
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setTab(item.id)}
                className={`flex flex-col items-center gap-0.5 rounded-xl px-2.5 py-1 text-[10px] font-medium ${
                  active ? 'text-slate-900 dark:text-white' : 'text-slate-400'
                }`}
              >
                <Icon className="h-4 w-4" />
                <span>{item.label.split(' ')[0]}</span>
              </button>
            );
          })}
        </nav>
      </div>
    </div>
  );
}
