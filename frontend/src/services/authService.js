import { api } from "@/lib/api";

export const authService = {
  login: async (payload) =>
    (await api.post("/auth/login/", {
      ...payload,
      username: (payload?.username || "").trim(),
    })).data,
  logout: async (refresh) => (await api.post("/auth/logout/", { refresh })).data,
  getProfile: async () => (await api.get("/auth/me/")).data,
  updateProfile: async (payload) => (await api.patch("/auth/me/", payload)).data,
  changePassword: async (payload) => (await api.post("/auth/change-password/", payload)).data,
  listStaff: async (params) => (await api.get("/auth/staff/", { params })).data,
  createStaff: async (payload) => (await api.post("/auth/staff/", payload)).data,
  updateStaff: async (id, payload) => (await api.patch(`/auth/staff/${id}/`, payload)).data,
  deleteStaff: async (id) => (await api.delete(`/auth/staff/${id}/`)).data,
};
