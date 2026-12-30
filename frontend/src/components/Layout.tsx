import { useState, useEffect } from 'react';
import { Link, Outlet, useLocation } from 'react-router-dom';
import { getAgentStatus } from '../api/client';

export interface LayoutOutletContext {
  aiMode: boolean;
  aiAvailable: boolean | null;
}

const navItems = [
  { to: '/', label: 'Home' },
  { to: '/ocr', label: 'Image to Document' },
  { to: '/voice', label: 'Voice Typist' },
];

export default function Layout() {
  const location = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);
  const [darkMode, setDarkMode] = useState(() => {
    const stored = localStorage.getItem('theme');
    if (stored) return stored === 'dark';
    return window.matchMedia('(prefers-color-scheme: dark)').matches;
  });
  const [aiMode, setAiMode] = useState(() => {
    const stored = localStorage.getItem('ai_mode');
    return stored === null ? true : stored === 'true';
  });
  const [aiAvailable, setAiAvailable] = useState<boolean | null>(null);

  useEffect(() => {
    localStorage.setItem('ai_mode', String(aiMode));
  }, [aiMode]);

  useEffect(() => {
    let active = true;
    getAgentStatus()
      .then((res) => {
        if (active) setAiAvailable(res.enabled);
      })
      .catch(() => {
        if (active) setAiAvailable(null);
      });
    return () => {
      active = false;
    };
  }, []);

  const aiDotClass = !aiMode
    ? 'bg-slate-400 dark:bg-slate-600'
    : aiAvailable === true
      ? 'bg-emerald-500'
      : aiAvailable === false
        ? 'bg-amber-500'
        : 'bg-indigo-400';

  const aiTitle = !aiMode
    ? 'AI Mode is off — click to enable'
    : aiAvailable === true
      ? 'AI Mode enabled (Gemini ready) — click to turn off'
      : aiAvailable === false
        ? 'AI Mode enabled (GEMINI_API_KEY not set on server) — click to turn off'
        : 'AI Mode enabled — click to turn off';

  const renderAiToggle = (compact = false) => (
    <button
      type="button"
      role="switch"
      aria-checked={aiMode}
      onClick={() => setAiMode((prev) => !prev)}
      title={aiTitle}
      className={`inline-flex items-center gap-2 rounded-xl border px-3 h-9 text-[11px] font-bold uppercase tracking-wider transition shadow-sm ${
        aiMode
          ? 'border-indigo-200 bg-indigo-50/80 text-indigo-700 hover:bg-indigo-100/70 dark:border-indigo-800/80 dark:bg-indigo-950/50 dark:text-indigo-300 dark:hover:bg-indigo-950/80'
          : 'border-slate-200 bg-slate-50/50 text-slate-500 hover:bg-slate-100 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400 dark:hover:bg-slate-800'
      }`}
    >
      <span className={`h-2 w-2 rounded-full ${aiDotClass}`} />
      <span>{compact ? 'AI' : aiMode ? 'AI Mode On' : 'AI Mode Off'}</span>
      <span
        className={`relative inline-flex h-4 w-7 items-center rounded-full transition-colors ${
          aiMode ? 'bg-indigo-600' : 'bg-slate-300 dark:bg-slate-700'
        }`}
      >
        <span
          className={`inline-block h-3 w-3 transform rounded-full bg-white shadow transition-transform ${
            aiMode ? 'translate-x-3.5' : 'translate-x-0.5'
          }`}
        />
      </span>
    </button>
  );

  useEffect(() => {
    if (darkMode) {
      document.documentElement.classList.add('dark');
      localStorage.setItem('theme', 'dark');
    } else {
      document.documentElement.classList.remove('dark');
      localStorage.setItem('theme', 'light');
    }
  }, [darkMode]);

  return (
    <div className="min-h-screen bg-slate-50/50 text-slate-800 dark:bg-slate-950 dark:text-slate-100 transition-colors duration-300">
      {/* Background ambient glows */}
      <div className="pointer-events-none fixed inset-0 z-0 overflow-hidden">
        <div className="absolute -top-[40%] -left-[20%] h-[80%] w-[60%] rounded-full bg-indigo-200/20 dark:bg-indigo-900/10 blur-[120px]" />
        <div className="absolute top-[60%] -right-[10%] h-[70%] w-[50%] rounded-full bg-violet-200/20 dark:bg-violet-900/10 blur-[120px]" />
      </div>

      <header className="sticky top-0 z-50 border-b border-slate-200/60 bg-white/70 backdrop-blur-md dark:border-slate-800/60 dark:bg-slate-950/75">
        <div className="mx-auto flex max-w-6xl flex-col px-6 py-4">
          <div className="flex items-center justify-between w-full">
            <Link to="/" className="flex items-center gap-2 group">
              <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-tr from-indigo-600 to-violet-600 text-white shadow-md shadow-indigo-200 dark:shadow-indigo-950/30 group-hover:scale-105 transition">
                ✍️
              </span>
              <span className="text-xl font-extrabold tracking-tight bg-gradient-to-r from-slate-900 via-indigo-950 to-indigo-700 dark:from-slate-100 dark:to-indigo-300 bg-clip-text text-transparent">
                AI Typist
              </span>
            </Link>

            {/* Desktop Navigation & Dark Mode Toggle */}
            <div className="hidden md:flex items-center gap-4">
              <nav className="flex items-center gap-1.5 rounded-xl bg-slate-100/80 p-1 border border-slate-200/40 dark:bg-slate-900/80 dark:border-slate-800/60">
                {navItems.map((item) => {
                  const active = location.pathname === item.to;
                  return (
                    <Link
                      key={item.to}
                      to={item.to}
                      className={`relative rounded-lg px-4 py-2 text-xs font-semibold tracking-wide uppercase transition-all duration-300 ${
                        active
                          ? 'bg-white text-indigo-700 shadow-sm dark:bg-slate-850 dark:text-indigo-400'
                          : 'text-slate-600 hover:text-slate-900 hover:bg-white/40 dark:text-slate-300 dark:hover:text-white dark:hover:bg-slate-800/40'
                      }`}
                    >
                      {item.label}
                    </Link>
                  );
                })}
              </nav>
              
              {renderAiToggle(false)}

              <button
                type="button"
                onClick={() => setDarkMode(!darkMode)}
                className="flex h-9 w-9 items-center justify-center rounded-xl border border-slate-200 bg-slate-50/50 text-slate-600 hover:bg-slate-100 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-800 transition shadow-sm"
                title="Toggle Dark Mode"
              >
                {darkMode ? '☀️' : '🌙'}
              </button>
            </div>

            {/* Mobile Header Actions */}
            <div className="flex md:hidden items-center gap-2">
              {renderAiToggle(true)}

              <button
                type="button"
                onClick={() => setDarkMode(!darkMode)}
                className="flex h-9 w-9 items-center justify-center rounded-xl border border-slate-200 bg-slate-50/50 text-slate-600 hover:bg-slate-100 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-800 transition shadow-sm"
                title="Toggle Dark Mode"
              >
                {darkMode ? '☀️' : '🌙'}
              </button>

              <button
                type="button"
                onClick={() => setMenuOpen(!menuOpen)}
                className="flex h-9 w-9 items-center justify-center rounded-xl border border-slate-200 bg-slate-50/50 text-slate-600 hover:bg-slate-100 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-800 transition"
                aria-label="Toggle menu"
              >
                {menuOpen ? (
                  <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" strokeWidth={2} stroke="currentColor" className="w-5 h-5">
                    <path strokeLinecap="round" strokeLinejoin="round" d="M6 18 18 6M6 6l12 12" />
                  </svg>
                ) : (
                  <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" strokeWidth={2} stroke="currentColor" className="w-5 h-5">
                    <path strokeLinecap="round" strokeLinejoin="round" d="M3.75 6.75h16.5M3.75 12h16.5m-16.5 5.25h16.5" />
                  </svg>
                )}
              </button>
            </div>
          </div>

          {/* Mobile Navigation Panel */}
          {menuOpen && (
            <nav className="flex md:hidden flex-col gap-1 mt-4 rounded-2xl bg-slate-100/50 p-2 border border-slate-200/40 dark:bg-slate-900/50 dark:border-slate-800/60 animate-fadeIn">
              {navItems.map((item) => {
                const active = location.pathname === item.to;
                return (
                  <Link
                    key={item.to}
                    to={item.to}
                    onClick={() => setMenuOpen(false)}
                    className={`rounded-xl px-4 py-3 text-sm font-bold uppercase tracking-wider transition ${
                      active
                        ? 'bg-white text-indigo-700 shadow-sm dark:bg-slate-800 dark:text-indigo-400'
                        : 'text-slate-600 hover:bg-white/30 dark:text-slate-300 dark:hover:bg-slate-800/30'
                    }`}
                  >
                    {item.label}
                  </Link>
                );
              })}
            </nav>
          )}
        </div>
      </header>
      
      <main className="relative z-10 mx-auto max-w-6xl px-6 py-10">
        <Outlet context={{ aiMode, aiAvailable } satisfies LayoutOutletContext} />
      </main>
    </div>
  );
}
