import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import { messageTemplates, tamil } from './tamil';

type Language = 'en' | 'ta';
type Value = string | number;

const preferenceKey = 'sivalingam_language';
const LanguageContext = createContext({
  language: 'en' as Language,
  setLanguage: (_language: Language) => {},
});

function interpolate(text: string, values: Value[]) {
  return text.replace(/\{(\d+)\}/g, (match, index) => String(values[index] ?? match));
}

function english(text: string, ...values: Value[]) {
  return interpolate(text, values);
}

// Server messages arrive as formatted text. Match the fixed wording and
// preserve the names, amounts and other values supplied by the server.
const patterns = Object.entries(messageTemplates).map(([source, translation]) => {
  const escaped = source.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const pattern = escaped.replace(/\\\{\d+\\\}/g, '(.+?)');
  return { pattern: new RegExp('^' + pattern + '$'), translation };
});

function translateTamil(text: string, ...values: Value[]): string {
  if (Object.prototype.hasOwnProperty.call(tamil, text)) {
    return interpolate(tamil[text], values);
  }
  const row = /^Row (\d+): (.+)$/.exec(text);
  if (row) return `வரிசை ${row[1]} – ${translateTamil(row[2])}`;
  for (const { pattern, translation } of patterns) {
    const match = pattern.exec(text);
    if (match) return interpolate(translation, match.slice(1));
  }
  return text;
}

export function useTranslation() {
  return useContext(LanguageContext).language === 'ta' ? translateTamil : english;
}

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [language, setLanguage] = useState<Language>(() =>
    localStorage.getItem(preferenceKey) === 'ta' ? 'ta' : 'en',
  );

  useEffect(() => {
    document.documentElement.lang = language;
    document.title = (language === 'ta' ? translateTamil : english)(
      'Sivalingam Chit Funds — ERP & Voice Collection',
    );
    localStorage.setItem(preferenceKey, language);
  }, [language]);

  return (
    <LanguageContext.Provider value={{ language, setLanguage }}>
      {children}
    </LanguageContext.Provider>
  );
}

export function LanguageSelector({ className = '' }: { className?: string }) {
  const { language, setLanguage } = useContext(LanguageContext);
  const t = useTranslation();
  const nextLanguage = language === 'en' ? 'ta' : 'en';

  return (
    <button
      type="button"
      aria-label={t('Language')}
      lang={nextLanguage}
      onClick={() => setLanguage(nextLanguage)}
      className={`min-h-10 rounded-xl border border-slate-200 bg-white px-3 text-[13px] font-medium text-slate-700 hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-indigo-500 dark:border-white/15 dark:bg-slate-900 dark:text-white dark:hover:bg-slate-800 ${className}`}
    >
      {nextLanguage === 'ta' ? 'தமிழ்' : 'English'}
    </button>
  );
}
