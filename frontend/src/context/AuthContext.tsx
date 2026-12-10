import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { fetchMe, loginUser, registerUser, type UserProfile } from "../api/auth";
import { REFRESH_STORAGE_KEY, TOKEN_STORAGE_KEY } from "../api/client";

interface AuthContextValue {
  user: UserProfile | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (payload: {
    email: string;
    password: string;
    full_name: string;
    birth_date?: string | null;
    sex_at_birth?: string | null;
  }) => Promise<void>;
  logout: () => void;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [loading, setLoading] = useState(true);

  const refreshUser = useCallback(async () => {
    const token = localStorage.getItem(TOKEN_STORAGE_KEY);
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const profile = await fetchMe();
      setUser(profile);
    } catch {
      localStorage.removeItem(TOKEN_STORAGE_KEY);
      localStorage.removeItem(REFRESH_STORAGE_KEY);
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshUser();
  }, [refreshUser]);

  const login = async (email: string, password: string) => {
    const res = await loginUser({ email, password });
    localStorage.setItem(TOKEN_STORAGE_KEY, res.access_token);
    localStorage.setItem(REFRESH_STORAGE_KEY, res.refresh_token);
    setUser(res.user);
  };

  const register = async (payload: {
    email: string;
    password: string;
    full_name: string;
    birth_date?: string | null;
    sex_at_birth?: string | null;
  }) => {
    const res = await registerUser(payload);
    localStorage.setItem(TOKEN_STORAGE_KEY, res.access_token);
    localStorage.setItem(REFRESH_STORAGE_KEY, res.refresh_token);
    setUser(res.user);
  };

  const logout = () => {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    localStorage.removeItem(REFRESH_STORAGE_KEY);
    setUser(null);
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout, refreshUser }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
