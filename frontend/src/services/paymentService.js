import { api } from "@/lib/api";

export const paymentService = {
  list: async (params) => (await api.get("/payments/", { params })).data,
  create: async (payload) => (await api.post("/payments/", payload)).data,
  update: async (id, payload) => (await api.patch(`/payments/${id}/`, payload)).data,
  deletePayment: async (id) => (await api.delete(`/payments/${id}/`)).data,
  correct: async (id, payload) => (await api.post(`/payments/${id}/correct/`, payload)).data,
  downloadReceiptPdf: async (id, version) => {
    const res = await api.get(`/payments/${id}/receipt-pdf/`, {
      params: version ? { version } : {},
      responseType: "blob",
    });
    return res.data;
  },
  listTransactions: async (params) => (await api.get("/transactions/", { params })).data,
};
