import { api } from "@/lib/api";

export const customerService = {
  list: async (params) => (await api.get("/customers/", { params })).data,
  getProfile: async (id) => (await api.get(`/customers/${id}/profile/`)).data,
  create: async (payload) => (await api.post("/customers/", payload)).data,
  update: async (id, payload) => (await api.patch(`/customers/${id}/`, payload)).data,
  deleteCustomer: async (id) => (await api.delete(`/customers/${id}/`)).data,
  setPortalPassword: async (id, password) =>
    (await api.post(`/customers/${id}/set-portal-password/`, { password })).data,
  addContact: async (id, payload) => (await api.post(`/customers/${id}/add-contact/`, payload)).data,
  uploadPhoto: async (id, file) => {
    const form = new FormData();
    form.append("photo", file);
    return (await api.post(`/customers/${id}/photo/`, form)).data;
  },
  getLedger: async (id, params) => (await api.get(`/customers/${id}/ledger/`, { params })).data,
  downloadLedger: async (id, exportFormat, params = {}) => {
    const res = await api.get(`/customers/${id}/ledger-export/`, {
      params: { ...params, export_format: exportFormat },
      responseType: "blob",
    });
    return res.data;
  },
  // Customer Portal (strictly own profile)
  getPortalMe: async () => (await api.get("/portal/me/")).data,
  downloadPortalReceiptPdf: async (paymentId) => {
    const res = await api.get(`/portal/receipts/${paymentId}/pdf/`, { responseType: "blob" });
    return res.data;
  },
  downloadPortalLedger: async (exportFormat, params = {}) => {
    const res = await api.get("/portal/ledger-export/", {
      params: { ...params, export_format: exportFormat },
      responseType: "blob",
    });
    return res.data;
  },
};
