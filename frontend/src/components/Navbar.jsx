import { useEffect, useRef, useState } from 'react';
import { Link, NavLink, useNavigate } from 'react-router-dom';
import { ChevronDown, Compass, Globe, Home, Loader2, Sparkles, User } from 'lucide-react';
import { fetchRandomMovie } from '../api/graphql';
import { formatUserId, useApp } from '../context/AppContext';
import { SUPPORTED_LANGUAGES } from '../i18n/translations';

const QUICK_USERS = ['usr_0001', 'usr_0002', 'usr_0010', 'usr_0500'];

export default function Navbar() {
  const { userId, userDisplayName, setUserId, language, setLanguage, addToast, t } = useApp();
  const navigate = useNavigate();

  const [userPopoverOpen, setUserPopoverOpen] = useState(false);
  const [langPopoverOpen, setLangPopoverOpen] = useState(false);
  const [customInput, setCustomInput] = useState('');
  const [userError, setUserError] = useState('');
  const [surprising, setSurprising] = useState(false);

  const userMenuRef = useRef(null);
  const langMenuRef = useRef(null);

  useEffect(() => {
    const handleClickOutside = (event) => {
      if (userMenuRef.current && !userMenuRef.current.contains(event.target)) {
        setUserPopoverOpen(false);
      }
      if (langMenuRef.current && !langMenuRef.current.contains(event.target)) {
        setLangPopoverOpen(false);
      }
    };

    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        setUserPopoverOpen(false);
        setLangPopoverOpen(false);
      }
    };

    document.addEventListener('mousedown', handleClickOutside);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, []);

  const handleSelectQuickUser = (id) => {
    if (setUserId(id)) {
      setUserPopoverOpen(false);
      setCustomInput('');
      setUserError('');
      addToast(t('toasts.userChanged', { userId: id }), 'info', 2500);
    }
  };

  const handleCustomUserSubmit = (e) => {
    e.preventDefault();
    const raw = customInput.trim();
    const match = /^(?:usr_)?(\d+)$/i.exec(raw);

    if (!match) {
      setUserError(t('nav.invalidUserRange'));
      return;
    }

    const parsed = Number(match[1]);
    if (!Number.isInteger(parsed) || parsed < 1 || parsed > 2000) {
      setUserError(t('nav.invalidUserRange'));
      return;
    }

    const formatted = formatUserId(parsed);
    if (setUserId(formatted)) {
      setUserPopoverOpen(false);
      setCustomInput('');
      setUserError('');
      addToast(t('toasts.userChanged', { userId: formatted }), 'info', 2500);
    }
  };

  const handleSurpriseMe = async () => {
    if (surprising) return;
    setSurprising(true);
    try {
      const movie = await fetchRandomMovie();
      if (movie?.id) {
        navigate(`/movie/${movie.id}`);
      } else {
        addToast(t('toasts.surpriseNotFound'), 'info');
      }
    } catch {
      addToast(t('toasts.surpriseError'), 'error');
    } finally {
      setSurprising(false);
    }
  };

  const activeLang =
    SUPPORTED_LANGUAGES.find((item) => item.code === language) || SUPPORTED_LANGUAGES[0];

  return (
    <header className="sticky top-0 z-40 border-b border-white/10 bg-[#0b0b0f]/90 backdrop-blur-md">
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-3 px-4 sm:px-6 lg:px-10">
        {/* Izquierda: Logo + Navegación */}
        <div className="flex items-center gap-5 sm:gap-8">
          <Link
            to="/"
            className="flex items-center gap-1.5 text-xl font-black tracking-tight text-white sm:text-2xl"
          >
            <span className="text-[#e50914]">DCIC</span>
            <span>-Flix</span>
          </Link>

          <nav className="flex items-center gap-1 sm:gap-2">
            <NavLink
              to="/"
              end
              className={({ isActive }) =>
                `inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${
                  isActive
                    ? 'bg-white/10 text-white'
                    : 'text-zinc-400 hover:bg-white/5 hover:text-zinc-100'
                }`
              }
            >
              <Home className="h-4 w-4" />
              <span className="hidden sm:inline">{t('nav.home')}</span>
            </NavLink>

            <NavLink
              to="/explore"
              className={({ isActive }) =>
                `inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${
                  isActive
                    ? 'bg-white/10 text-white'
                    : 'text-zinc-400 hover:bg-white/5 hover:text-zinc-100'
                }`
              }
            >
              <Compass className="h-4 w-4" />
              <span className="hidden sm:inline">{t('nav.explore')}</span>
            </NavLink>
          </nav>
        </div>

        {/* Derecha: Sorprendeme + Selector de Usuario + Idioma */}
        <div className="flex items-center gap-2 sm:gap-3">
          {/* Botón Sorprendeme */}
          <button
            type="button"
            onClick={handleSurpriseMe}
            disabled={surprising}
            className="inline-flex items-center gap-1.5 rounded-lg bg-[#e50914] px-3 py-1.5 text-xs font-semibold text-white shadow-md shadow-[#e50914]/25 transition-all hover:bg-[#f6121d] active:scale-[0.98] disabled:opacity-60 sm:px-3.5 sm:py-2 sm:text-sm"
          >
            {surprising ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Sparkles className="h-4 w-4" />
            )}
            <span className="hidden md:inline">{t('nav.surpriseMe')}</span>
          </button>

          {/* Selector de Usuario con saludo personalizado */}
          <div className="relative" ref={userMenuRef}>
            <button
              type="button"
              onClick={() => {
                setUserPopoverOpen((prev) => !prev);
                setLangPopoverOpen(false);
                setUserError('');
              }}
              aria-expanded={userPopoverOpen}
              className="inline-flex items-center gap-2 rounded-lg border border-white/10 bg-[#14141a] px-2.5 py-1.5 text-xs font-medium text-zinc-100 transition-colors hover:border-white/20 hover:bg-[#1c1c24] sm:px-3 sm:py-2 sm:text-sm"
            >
              <span className="flex h-6 w-6 items-center justify-center rounded-full bg-[#e50914]/20 text-[#e50914]">
                <User className="h-3.5 w-3.5" />
              </span>
              <span className="max-w-[130px] truncate sm:max-w-none">
                {t('nav.greeting', { userId: userDisplayName })}
              </span>
              <ChevronDown
                className={`h-3.5 w-3.5 text-zinc-400 transition-transform ${
                  userPopoverOpen ? 'rotate-180' : ''
                }`}
              />
            </button>

            {userPopoverOpen && (
              <div className="absolute right-0 mt-2 w-72 rounded-xl border border-white/10 bg-[#14141a] p-4 shadow-2xl ring-1 ring-black/60 sm:w-80">
                <p className="text-sm font-bold text-white">{t('nav.userSelectorTitle')}</p>
                <p className="mt-0.5 text-xs text-zinc-400">{t('nav.userSelectorSubtitle')}</p>

                <div className="mt-3">
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
                    {t('nav.quickPicks')}
                  </span>
                  <div className="mt-1.5 grid grid-cols-2 gap-1.5">
                    {QUICK_USERS.map((id) => {
                      const isActive = id === userId;
                      return (
                        <button
                          key={id}
                          type="button"
                          onClick={() => handleSelectQuickUser(id)}
                          className={`rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition-colors ${
                            isActive
                              ? 'border-[#e50914] bg-[#e50914]/15 text-white'
                              : 'border-white/10 bg-[#1c1c24] text-zinc-300 hover:border-white/25 hover:text-white'
                          }`}
                        >
                          {id}
                        </button>
                      );
                    })}
                  </div>
                </div>

                <form onSubmit={handleCustomUserSubmit} className="mt-4 border-t border-white/10 pt-3">
                  <label
                    htmlFor="custom-user-input"
                    className="block text-[11px] font-semibold uppercase tracking-wider text-zinc-400"
                  >
                    {t('nav.customUserLabel')}
                  </label>
                  <div className="mt-1.5 flex gap-2">
                    <input
                      id="custom-user-input"
                      type="text"
                      inputMode="numeric"
                      value={customInput}
                      onChange={(e) => {
                        setCustomInput(e.target.value);
                        if (userError) setUserError('');
                      }}
                      placeholder={t('nav.customUserPlaceholder')}
                      className="w-full rounded-lg border border-white/10 bg-[#0b0b0f] px-3 py-1.5 text-sm text-white placeholder-zinc-500 focus:border-[#e50914] focus:outline-none"
                    />
                    <button
                      type="submit"
                      className="flex-shrink-0 rounded-lg bg-[#e50914] px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-[#f6121d]"
                    >
                      {t('nav.applyUser')}
                    </button>
                  </div>
                  {userError && (
                    <p className="mt-1.5 text-xs text-red-400">{userError}</p>
                  )}
                </form>
              </div>
            )}
          </div>

          {/* Selector de Idioma */}
          <div className="relative" ref={langMenuRef}>
            <button
              type="button"
              onClick={() => {
                setLangPopoverOpen((prev) => !prev);
                setUserPopoverOpen(false);
              }}
              aria-label={t('nav.languageLabel')}
              aria-expanded={langPopoverOpen}
              className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-[#14141a] px-2.5 py-1.5 text-xs font-semibold text-zinc-200 transition-colors hover:border-white/20 hover:bg-[#1c1c24] sm:py-2"
            >
              <Globe className="h-3.5 w-3.5 text-zinc-400" />
              <span>{activeLang.label}</span>
              <ChevronDown
                className={`h-3 w-3 text-zinc-400 transition-transform ${
                  langPopoverOpen ? 'rotate-180' : ''
                }`}
              />
            </button>

            {langPopoverOpen && (
              <div className="absolute right-0 mt-2 w-40 overflow-hidden rounded-xl border border-white/10 bg-[#14141a] py-1 shadow-2xl">
                {SUPPORTED_LANGUAGES.map((item) => {
                  const isActive = item.code === language;
                  return (
                    <button
                      key={item.code}
                      type="button"
                      onClick={() => {
                        setLanguage(item.code);
                        setLangPopoverOpen(false);
                      }}
                      className={`flex w-full items-center justify-between px-3.5 py-2 text-left text-xs transition-colors ${
                        isActive
                          ? 'bg-[#e50914]/15 font-semibold text-white'
                          : 'text-zinc-300 hover:bg-white/5 hover:text-white'
                      }`}
                    >
                      <span>{item.name}</span>
                      <span className="font-bold text-zinc-400">{item.label}</span>
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      </div>
    </header>
  );
}
