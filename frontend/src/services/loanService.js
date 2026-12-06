import { api } from "@/lib/api";

export const loanService = {
  list: async (params) => (await api.get("/loans/", { params })).data,
  getDetails: async (id) => (await api.get(`/loans/${id}/details/`)).data,
  create: async (payload) => (await api.post("/loans/", payload)).data,
  updateTerms: async (id, payload) => (await api.patch(`/loans/${id}/`, payload)).data,
  deleteLoan: async (id) => (await api.delete(`/loans/${id}/`)).data,
  classifyLoan: async (id, payload) => (await api.post(`/loans/${id}/classify/`, payload)).data,
  closeLoan: async (id, payload = {}) => (await api.post(`/loans/${id}/close/`, payload)).data,
  cancelLoan: async (id, payload = {}) => (await api.post(`/loans/${id}/cancel/`, payload)).data,
  checkExposure: async (customerId, proposedPrincipal = 0) =>
    (await api.get("/loans/exposure-warning/", { params: { customer: customerId, proposed_principal: proposedPrincipal } })).data,
  previewInterest: async (payload) => (await api.post("/interest/preview/", payload)).data,
  addInterestAdjustment: async (payload) => (await api.post("/interest/adjustments/", payload)).data,
  skipScheduleItem: async (id, payload) => (await api.post(`/loans/${id}/skip-schedule-item/`, payload)).data,
  renewLoan: async (id, payload) => (await api.post(`/loans/${id}/renew/`, payload)).data,
  markMatured: async (id, payload = {}) => (await api.post(`/loans/${id}/mark-matured/`, payload)).data,
  getDeadlines: async (params) => (await api.get("/loans/deadlines/", { params })).data,
};
