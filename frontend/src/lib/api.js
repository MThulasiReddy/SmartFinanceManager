import axios from "axios";

export function normalizeApiBaseUrl(raw) {
  const trimmed = (raw || "").trim().replace(/\/+$/, "");
  if (!trimmed) return "/api";
  if (trimmed === "/api" || trimmed.endsWith("/api")) return trimmed;
  if (/^https?:\/\//i.test(trimmed)) {
    try {
      const parsed = new URL(trimmed);
      if (parsed.pathname === "/" || parsed.pathname === "") {
        return `${parsed.origin}/api`;
      }
    } catch {
      // Keep trimmed value if URL parsing fails
    }
  }
  return trimmed;
}

const runtimeApiBaseUrl =
  typeof document !== "undefined"
    ? document.querySelector('meta[name="smm-api-base-url"]')?.getAttribute("content")?.trim()
    : "";

const API_BASE_URL = normalizeApiBaseUrl(runtimeApiBaseUrl || import.meta.env.VITE_API_BASE_URL || "/api");

// Keep auth tokens isolated; NEVER store financial records in localStorage.
const ACCESS_KEY = "smm_access_token";
const REFRESH_KEY = "smm_refresh_token";

export const tokenStorage = {
  getAccess: () => sessionStorage.getItem(ACCESS_KEY),
  getRefresh: () => sessionStorage.getItem(REFRESH_KEY),
  setTokens: (access, refresh) => {
    if (access) sessionStorage.setItem(ACCESS_KEY, access);
    if (refresh) sessionStorage.setItem(REFRESH_KEY, refresh);
  },
  clear: () => {
    sessionStorage.removeItem(ACCESS_KEY);
    sessionStorage.removeItem(REFRESH_KEY);
  },
};

export const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 30000,
});

api.interceptors.request.use((config) => {
  const token = tokenStorage.getAccess();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

let refreshPromise = null;

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const original = error.config;
    if (
      error.response?.status === 401 &&
      !original?._retry &&
      !original?.url?.includes("/auth/login/") &&
      !original?.url?.includes("/auth/refresh/")
    ) {
      const refresh = tokenStorage.getRefresh();
      if (!refresh) {
        tokenStorage.clear();
        return Promise.reject(error);
      }
      original._retry = true;
      try {
        if (!refreshPromise) {
          refreshPromise = axios
            .post(`${API_BASE_URL}/auth/refresh/`, { refresh })
            .then((res) => {
              tokenStorage.setTokens(res.data.access, res.data.refresh || refresh);
              return res.data.access;
            })
            .finally(() => {
              refreshPromise = null;
            });
        }
        const newAccess = await refreshPromise;
        original.headers.Authorization = `Bearer ${newAccess}`;
        return api(original);
      } catch (refreshErr) {
        tokenStorage.clear();
        window.dispatchEvent(new Event("smm-auth-expired"));
        return Promise.reject(refreshErr);
      }
    }
    return Promise.reject(error);
  }
);

export function extractErrorMessage(err, fallback = "Something went wrong. Please try again.") {
  const data = err?.response?.data;
  if (!data) return err?.message || fallback;
  if (typeof data.detail === "string") return data.detail;
  if (Array.isArray(data.detail)) return data.detail.join(" ");
  if (Array.isArray(data.non_field_errors)) return data.non_field_errors.join(" ");
  if (typeof data === "object") {
    const firstKey = Object.keys(data)[0];
    const val = data[firstKey];
    if (Array.isArray(val)) return `${firstKey}: ${val.join(" ")}`;
    if (typeof val === "string") return val;
  }
  if (typeof data === "string" && err?.response?.status) {
    return `Server returned HTTP ${err.response.status}. Check backend API URL configuration.`;
  }
  return fallback;
}
