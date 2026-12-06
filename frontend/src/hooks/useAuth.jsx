import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { authService } from "@/services/authService";
import { tokenStorage } from "@/lib/api";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const queryClient = useQueryClient();
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  const bootstrap = useCallback(async () => {
    setLoading(true);
    try {
      if (tokenStorage.getAccess()) {
        const profile = await authService.getProfile();
        setUser(profile);
      } else {
        setUser(null);
      }
    } catch {
      setUser(null);
      tokenStorage.clear();
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    bootstrap();
    const onExpired = () => {
      setUser(null);
      queryClient.clear();
    };
    window.addEventListener("smm-auth-expired", onExpired);
    return () => window.removeEventListener("smm-auth-expired", onExpired);
  }, [bootstrap, queryClient]);

  const login = async (credentials) => {
    const res = await authService.login(credentials);
    tokenStorage.setTokens(res.access, res.refresh);
    setUser(res.user);
    return res.user;
  };

  const logout = async () => {
    const refresh = tokenStorage.getRefresh();
    try {
      await authService.logout(refresh);
    } catch {
      // Clear local session regardless
    }
    tokenStorage.clear();
    setUser(null);
    queryClient.clear();
  };

  const refreshProfile = async () => {
    const profile = await authService.getProfile();
    setUser(profile);
    return profile;
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        isAdmin: Boolean(user?.is_superuser || user?.role === "ADMIN"),
        isSuperuser: Boolean(user?.is_superuser),
        isStaff: Boolean(!user?.is_superuser && user?.role === "STAFF"),
        isCustomer: Boolean(!user?.is_superuser && user?.role === "CUSTOMER"),
        login,
        logout,
        refreshProfile,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
