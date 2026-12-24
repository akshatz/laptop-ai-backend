import { useEffect, useRef } from 'react';

// Signs a person out after some time without activity, like Open WebUI (loader.js). laptop-backend
// says how long (IDLE_SIGNOUT_MINUTES; 0 for admins, or when it's off). Activity in any tab counts
// (shared through localStorage). The browser does the timing, so this protects an unattended
// screen; it isn't a server-side session limit.
export const IDLE_KEY = 'idleSignout.lastActivity';
const EVENTS = ['pointerdown', 'pointermove', 'keydown', 'wheel', 'touchstart'];

function read(key: string): number {
  try { return Number(localStorage.getItem(key)) || 0; } catch { return 0; }
}

export function useIdleSignOut(minutes: number, onIdle: () => void) {
  const callback = useRef(onIdle);
  callback.current = onIdle;
  useEffect(() => {
    if (!(minutes > 0)) return;
    const limit = minutes * 60_000;
    let done = false;
    // Kept here too, so it still works when storage is blocked.
    let last = read(IDLE_KEY) || Date.now();
    const lastSeen = () => Math.max(last, read(IDLE_KEY));
    const check = () => {
      if (done || Date.now() - lastSeen() < limit) return false;
      done = true;
      callback.current();
      return true;
    };
    const stamp = () => {
      // Checked first: waking a sleeping laptop signs out rather than counting as activity.
      if (check() || done || Date.now() - lastSeen() < 5000) return;
      last = Date.now();
      try { localStorage.setItem(IDLE_KEY, String(last)); } catch { /* storage blocked */ }
    };
    if (!check()) {
      try { if (!read(IDLE_KEY)) localStorage.setItem(IDLE_KEY, String(last)); } catch { /* storage blocked */ }
    }
    const timer = window.setInterval(check, Math.min(60_000, limit / 4));
    EVENTS.forEach(e => window.addEventListener(e, stamp, { passive: true }));
    document.addEventListener('visibilitychange', check);
    return () => {
      done = true;
      window.clearInterval(timer);
      EVENTS.forEach(e => window.removeEventListener(e, stamp));
      document.removeEventListener('visibilitychange', check);
    };
  }, [minutes]);
}
