import { api } from "@/lib/api";

export const financeModulesService = {
  getDashboard: async (params) => (await api.get("/analytics/dashboard/", { params })).data,
  getBusinessHealth: async () => (await api.get("/analytics/business-health/")).data,
  getCashbookSummary: async (params) => (await api.get("/cashbook/summary/", { params })).data,
  addCashbookEntry: async (payload) => (await api.post("/cashbook/", payload)).data,
  updateCashbookEntry: async (id, payload) => (await api.patch(`/cashbook/${id}/`, payload)).data,
  deleteCashbookEntry: async (id) => (await api.delete(`/cashbook/${id}/`)).data,
  previewReminder: async (params) => (await api.get("/reminders/preview/", { params })).data,
  sendReminderShare: async (payload) => (await api.post("/reminders/", payload)).data,
  listReminders: async (params) => (await api.get("/reminders/", { params })).data,
  listTrustScores: async (params) => (await api.get("/trust-scores/", { params })).data,
  adjustTrustScore: async (payload) => (await api.post("/trust-scores/adjust/", payload)).data,
  getReportCatalog: async () => (await api.get("/reports/")).data,
  getReportPreview: async (reportType, params) => (await api.get(`/reports/${reportType}/`, { params })).data,
  downloadReport: async (reportType, exportFormat, params = {}) => {
    const res = await api.get(`/reports/${reportType}/`, {
      params: { ...params, export_format: exportFormat },
      responseType: "blob",
    });
    return res.data;
  },
  listAuditLogs: async (params) => (await api.get("/audit-logs/", { params })).data,
  // Excel Historical Import
  listImportBatches: async () => (await api.get("/imports/batches/")).data,
  getImportBatch: async (id) => (await api.get(`/imports/batches/${id}/`)).data,
  uploadExcel: async (file) => {
    const form = new FormData();
    form.append("file", file);
    return (await api.post("/imports/batches/upload/", form)).data;
  },
  loadReferenceBook: async () => (await api.post("/imports/batches/load-reference/")).data,
  getImportRows: async (batchId, params) => (await api.get(`/imports/batches/${batchId}/rows/`, { params })).data,
  updateImportRow: async (rowId, payload) => (await api.patch(`/imports/rows/${rowId}/`, payload)).data,
  bulkUpdateImportRows: async (batchId, rows) =>
    (await api.post(`/imports/batches/${batchId}/bulk-update-rows/`, { rows })).data,
  updateImportSheet: async (sheetId, payload) => (await api.patch(`/imports/sheets/${sheetId}/`, payload)).data,
  updateBatchMapping: async (batchId, payload) => (await api.patch(`/imports/batches/${batchId}/mapping/`, payload)).data,
  getImportSummary: async (batchId) => (await api.get(`/imports/batches/${batchId}/summary/`)).data,
  confirmImport: async (batchId, skipUnresolved = false) =>
    (await api.post(`/imports/batches/${batchId}/confirm-import/`, { skip_unresolved: skipUnresolved })).data,
  downloadImportErrorReport: async (batchId) => {
    const res = await api.get(`/imports/batches/${batchId}/error-report/`, { responseType: "blob" });
    return res.data;
  },
};

export function saveBlobFile(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
