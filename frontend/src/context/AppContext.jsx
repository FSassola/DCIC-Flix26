import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { fetchSystemStatus, fetchUserProfile } from '../api/graphql';
import { SUPPORTED_LANGUAGES, translate } from '../i18n/translations';

const USER_STORAGE_KEY = 'dcic_flix_user_id';
const LANG_STORAGE_KEY = 'dcic_flix_language';
const VALID_USER_REGEX = /^usr_(\d{4})$/;
const VALID_LANGUAGES = new Set(SUPPORTED_LANGUAGES.map((l) => l.code));

export function formatUserId(num) {
  return `usr_${String(num).padStart(4, '0')}`;
}

function isValidUserId(value) {
  if (typeof value !== 'string') return false;
  const match = VALID_USER_REGEX.exec(value.trim());
  if (!match) return false;
  const num = Number(match[1]);
  return Number.isInteger(num) && num >= 1 && num <= 2000;
}

function getInitialUserId() {
  try {
    const stored = localStorage.getItem(USER_STORAGE_KEY);
    if (stored && isValidUserId(stored)) return stored;
  } catch {
    // Fallback a usr_0001 si localStorage no está disponible.
  }
  return 'usr_0001';
}

function getInitialLanguage() {
  try {
    const stored = localStorage.getItem(LANG_STORAGE_KEY);
    if (stored && VALID_LANGUAGES.has(stored)) return stored;
  } catch {
    // Fallback a español.
  }
  return 'es';
}

const AppContext = createContext(null);

export function AppProvider({ children }) {
  const [userId, setUserIdState] = useState(getInitialUserId);
  const [userNameCache, setUserNameCache] = useState({});
  const [language, setLanguageState] = useState(getInitialLanguage);
  const [systemStatus, setSystemStatus] = useState({
    state: 'CLEANING',
    ready: false,
    dataCleaned: false,
    recommenderReady: false,
    loading: true,
    error: false,
  });
  const [toasts, setToasts] = useState([]);
  const toastIdRef = useRef(0);

  const setUserId = useCallback((nextUserId) => {
    if (!isValidUserId(nextUserId)) return false;
    setUserIdState(nextUserId);
    try {
      localStorage.setItem(USER_STORAGE_KEY, nextUserId);
    } catch {
      // Ignorar errores de almacenamiento.
    }
    return true;
  }, []);

  const setLanguage = useCallback((nextLang) => {
    if (!VALID_LANGUAGES.has(nextLang)) return;
    setLanguageState(nextLang);
    try {
      localStorage.setItem(LANG_STORAGE_KEY, nextLang);
    } catch {
      // Ignorar errores de almacenamiento.
    }
    document.documentElement.lang = nextLang;
  }, []);

  useEffect(() => {
    document.documentElement.lang = language;
  }, [language]);

  useEffect(() => {
    if (Object.prototype.hasOwnProperty.call(userNameCache, userId)) {
      return undefined;
    }

    const controller = new AbortController();

    fetchUserProfile(userId, { signal: controller.signal })
      .then((profile) => {
        const resolvedName =
          typeof profile?.userName === 'string' && profile.userName.trim()
            ? profile.userName.trim()
            : null;
        setUserNameCache((prev) => ({ ...prev, [userId]: resolvedName }));
      })
      .catch((err) => {
        if (err.name === 'AbortError') return;
      });

    return () => controller.abort();
  }, [userId, userNameCache]);

  const removeToast = useCallback((id) => {
    setToasts((prev) => prev.filter((toast) => toast.id !== id));
  }, []);

  const addToast = useCallback(
    (message, type = 'info', duration = 4500) => {
      const id = ++toastIdRef.current;
      setToasts((prev) => [...prev, { id, message, type }]);
      if (duration > 0) {
        setTimeout(() => {
          removeToast(id);
        }, duration);
      }
      return id;
    },
    [removeToast],
  );

  // Consulta inicial y polling cada 4s mientras el sistema no esté listo
  useEffect(() => {
    let active = true;
    let timerId = null;

    const pollStatus = async () => {
      try {
        const status = await fetchSystemStatus();
        if (!active) return;

        setSystemStatus({
          state: status?.state || 'CLEANING',
          ready: Boolean(status?.ready),
          dataCleaned: Boolean(status?.dataCleaned),
          recommenderReady: Boolean(status?.recommenderReady),
          loading: false,
          error: false,
        });

        if (!status?.ready) {
          timerId = setTimeout(pollStatus, 4000);
        }
      } catch {
        if (!active) return;
        setSystemStatus((prev) => ({
          ...prev,
          loading: false,
          error: true,
        }));
        timerId = setTimeout(pollStatus, 4000);
      }
    };

    pollStatus();

    return () => {
      active = false;
      if (timerId) clearTimeout(timerId);
    };
  }, []);

  const t = useCallback((key, params) => translate(language, key, params), [language]);

  const userName = userNameCache[userId] ?? null;
  const userDisplayName = userName || userId;

  const value = useMemo(
    () => ({
      userId,
      userName,
      userDisplayName,
      setUserId,
      language,
      setLanguage,
      systemStatus,
      toasts,
      addToast,
      removeToast,
      t,
    }),
    [
      userId,
      userName,
      userDisplayName,
      setUserId,
      language,
      setLanguage,
      systemStatus,
      toasts,
      addToast,
      removeToast,
      t,
    ],
  );

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useApp() {
  const ctx = useContext(AppContext);
  if (!ctx) {
    throw new Error('useApp debe utilizarse dentro de AppProvider');
  }
  return ctx;
}
