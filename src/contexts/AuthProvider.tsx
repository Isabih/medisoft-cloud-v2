import { createContext, useState, useEffect, ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { loginUser } from "@/lib/api";


export interface AuthUser {
  id: string;
  username: string;
  role: "admin" | "user" | "superadmin" | "admin_pending";
}

export interface AuthContextType {
  user: AuthUser | null;
  token: string | null;
  isAuthenticated: boolean;
  login: (username: string, password: string) => Promise<void>;
  logout: () => void;
}

export const AuthContext = createContext<AuthContextType | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [warning, setWarning] = useState<{seconds:number; reason:string}|null>(null);
  const [user, setUser] = useState<AuthUser | null>(() => {
    const stored = localStorage.getItem("auth_user");
    return stored ? JSON.parse(stored) : null;
  });

  const [token, setToken] = useState<string | null>(() =>
    localStorage.getItem("auth_token") === "dev-token" ? null : localStorage.getItem("auth_token")
  );

  const persist = (accessToken: string, userData: AuthUser) => {
    localStorage.setItem("medisoft_last_activity", String(Date.now()));
    localStorage.setItem("auth_token", accessToken);
    localStorage.setItem("auth_user", JSON.stringify(userData));
    setToken(accessToken);
    setUser(userData);
  };

  const login = async (username: string, password: string) => {
    // Real backend login only
    try {
      const res = await loginUser(username, password);
      const { access_token, user: userData } = res.data;
      persist(access_token, userData);
    } catch (err) {
      // 3. If backend down AND dev creds — already handled above.
      throw err;
    }
  };

  const logout = () => {
    localStorage.removeItem("auth_token");
    localStorage.removeItem("auth_user");
    localStorage.removeItem("medisoft_last_activity");
    setWarning(null);
    void queryClient.cancelQueries();
    queryClient.clear();
    setToken(null);
    setUser(null);
  };

  useEffect(() => {
    if (!token) return;
    let expires = 0;
    try {
      const part = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
      expires = Number(JSON.parse(atob(part)).exp) * 1000;
    } catch { /* invalid token */ }
    if (!Number.isFinite(expires)) expires = 0;
    const activityKey = "medisoft_last_activity";
    if (!localStorage.getItem(activityKey)) localStorage.setItem(activityKey, String(Date.now()));
    const end = (reason: string) => {
      sessionStorage.setItem("medisoft_logout_reason", reason);
      logout();
      const base = (import.meta.env.VITE_ROUTER_BASENAME || "/").replace(/\/$/, "");
      window.location.replace(base + "/login");
    };
    const tick = () => {
      if (localStorage.getItem("auth_token") !== token) { logout(); return; }
      const last = Number(localStorage.getItem(activityKey)) || 0;
      const idle = last + 300000;
      const reason = expires <= idle ? "Session expired" : "Logged out due to inactivity";
      const seconds = Math.ceil((Math.min(idle, expires) - Date.now()) / 1000);
      if (seconds <= 0) end(reason);
      else setWarning(seconds <= 10 ? {seconds, reason} : null);
    };
    const activity = () => {
      const last = Number(localStorage.getItem(activityKey)) || 0;
      if (Date.now() >= Math.min(last + 300000, expires)) { tick(); return; }
      localStorage.setItem(activityKey, String(Date.now()));
      tick();
    };
    const events = ["pointerdown", "pointermove", "keydown", "scroll", "touchstart"];
    events.forEach(event => window.addEventListener(event, activity, {passive:true}));
    window.addEventListener("focus", tick);
    const timer = window.setInterval(tick, 500);
    tick();
    return () => {
      clearInterval(timer);
      events.forEach(event => window.removeEventListener(event, activity));
      window.removeEventListener("focus", tick);
    };
  }, [token]);

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        isAuthenticated: !!token,
        login,
        logout,
      }}
    >
      {children}
      {warning && token && <div role="alert" className="fixed right-5 top-5 z-[9999] rounded-xl border border-amber-400 bg-slate-900/95 p-4 text-white shadow-xl backdrop-blur">
        <div className="font-semibold">{warning.reason}</div>
        <div className="text-sm">Automatic logout in <span className="animate-pulse font-bold text-amber-300">{warning.seconds}s</span></div>
        <div className="mt-2 h-1 rounded bg-slate-700"><div className="h-1 rounded bg-amber-400 transition-all duration-500" style={{width: warning.seconds * 10 + "%"}} /></div>
      </div>}
    </AuthContext.Provider>
  );
}
