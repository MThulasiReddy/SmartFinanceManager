import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, FileDown, FileSpreadsheet, Upload } from "lucide-react";

import { Badge, Card, CardContent, CardHeader } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { BottomSheet } from "@/components/ui/BottomSheet";
import { Field, Input, Select, Textarea } from "@/components/ui/Input";
import { CardSkeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { extractErrorMessage } from "@/lib/api";
import { formatDate, formatINR } from "@/lib/format";
import { financeModulesService, saveBlobFile } from "@/services/financeModulesService";

const CLASSIFICATIONS = [
  { value: "NEW_LOAN", label: "New Loan Disbursement" },
  { value: "ADDITIONAL_DISBURSEMENT", label: "Additional Disbursement" },
  { value: "PRINCIPAL_REPAYMENT", label: "Principal Repayment" },
  { value: "INTEREST_PAYMENT", label: "Interest Payment" },
  { value: "COMBINED_REPAYMENT", label: "Combined Principal & Interest" },
  { value: "BALANCE_UPDATE_ONLY", label: "Balance / Note Only" },
  { value: "SUMMARY_ROW", label: "Summary / Total Row" },
  { value: "MOBILE_ONLY", label: "Mobile Number Only" },
  { value: "AMBIGUOUS", label: "Ambiguous (Needs Review)" },
];

export default function ImportRecordsPage() {
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const [activeBatchId, setActiveBatchId] = useState(null);
  const [selectedSheet, setSelectedSheet] = useState("");
  const [statusFilter, setStatusFilter] = useState("NEEDS_REVIEW");
  const [editingRow, setEditingRow] = useState(null);
  const [summaryOpen, setSummaryOpen] = useState(false);

  const batchesQuery = useQuery({
    queryKey: ["import-batches"],
    queryFn: () => financeModulesService.listImportBatches(),
  });

  const batchDetailQuery = useQuery({
    queryKey: ["import-batch", activeBatchId],
    queryFn: () => financeModulesService.getImportBatch(activeBatchId),
    enabled: Boolean(activeBatchId),
  });

  const rowsQuery = useQuery({
    queryKey: ["import-rows", activeBatchId, selectedSheet, statusFilter],
    queryFn: () =>
      financeModulesService.getImportRows(activeBatchId, {
        sheet_name: selectedSheet || undefined,
        review_status: statusFilter || undefined,
        page_size: 100,
      }),
    enabled: Boolean(activeBatchId),
  });

  const summaryQuery = useQuery({
    queryKey: ["import-summary", activeBatchId],
    queryFn: () => financeModulesService.getImportSummary(activeBatchId),
    enabled: Boolean(activeBatchId) && summaryOpen,
  });

  const uploadMutation = useMutation({
    mutationFn: (file) => financeModulesService.uploadExcel(file),
    onSuccess: (batch) => {
      queryClient.invalidateQueries({ queryKey: ["import-batches"] });
      setActiveBatchId(batch.id);
      setSelectedSheet("");
      setStatusFilter("NEEDS_REVIEW");
      showToast(`Analyzed ${batch.file_name}: ${batch.sheet_count} sheets staged.`);
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  const loadRefMutation = useMutation({
    mutationFn: () => financeModulesService.loadReferenceBook(),
    onSuccess: (batch) => {
      queryClient.invalidateQueries({ queryKey: ["import-batches"] });
      setActiveBatchId(batch.id);
      setSelectedSheet("");
      setStatusFilter("NEEDS_REVIEW");
      showToast(`Book1.xlsx staged: ${batch.sheet_count} sheets, ${batch.needs_review_count} rows need review.`);
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  const updateRowMutation = useMutation({
    mutationFn: (row) =>
      financeModulesService.updateImportRow(row.id, {
        parsed_date: row.parsed_date || null,
        final_classification: row.final_classification,
        interpreted_principal: row.interpreted_principal || null,
        interpreted_interest: row.interpreted_interest || null,
        target_loan_group: row.target_loan_group,
        sub_borrower_note: row.sub_borrower_note,
        review_status: row.review_status,
        admin_notes: row.admin_notes,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["import-batch", activeBatchId] });
      queryClient.invalidateQueries({ queryKey: ["import-rows", activeBatchId] });
      showToast("Row classification saved.");
      setEditingRow(null);
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  const confirmImportMutation = useMutation({
    mutationFn: (skipUnresolved) => financeModulesService.confirmImport(activeBatchId, skipUnresolved),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["import-batch", activeBatchId] });
      queryClient.invalidateQueries({ queryKey: ["import-rows", activeBatchId] });
      queryClient.invalidateQueries({ queryKey: ["customers"] });
      queryClient.invalidateQueries({ queryKey: ["loans"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      setSummaryOpen(false);
      showToast(
        `Imported ${res.import_summary.customers_created} customers, ${res.import_summary.loans_created} loans, ${res.import_summary.payments_created} payments.`
      );
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  const batches = batchesQuery.data?.results || [];
  const activeBatch = batchDetailQuery.data;
  const rows = rowsQuery.data?.results || [];

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-extrabold text-slate-900">Import Existing Records</h1>
        <p className="text-xs text-slate-500">
          Review, classify ambiguous Excel entries, verify dates &amp; balances before importing
        </p>
      </div>

      {/* Upload / Load Reference Card */}
      <Card>
        <CardContent className="p-4 space-y-3">
          <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center sm:justify-between">
            <label className="inline-flex cursor-pointer items-center justify-center gap-2 rounded-xl bg-blue-600 px-4 py-3 text-sm font-semibold text-white hover:bg-blue-700">
              <Upload className="h-4 w-4" />
              <span>{uploadMutation.isPending ? "Analyzing Workbook..." : "Upload .xlsx Workbook"}</span>
              <input
                type="file"
                accept=".xlsx"
                className="hidden"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) uploadMutation.mutate(file);
                }}
              />
            </label>

            <Button
              variant="outline"
              loading={loadRefMutation.isPending}
              onClick={() => loadRefMutation.mutate()}
            >
              <FileSpreadsheet className="h-4 w-4 text-emerald-600" /> Load Reference Book1.xlsx
            </Button>
          </div>

          {batches.length > 0 && (
            <Field label="Select Staged Import Batch">
              <Select value={activeBatchId || ""} onChange={(e) => setActiveBatchId(e.target.value)}>
                <option value="">-- Choose Batch --</option>
                {batches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.file_name} ({b.status}) — {b.sheet_count} sheets • {b.needs_review_count} need review
                  </option>
                ))}
              </Select>
            </Field>
          )}
        </CardContent>
      </Card>

      {activeBatch && (
        <>
          {/* Batch Status Overview */}
          <Card>
            <CardContent className="p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-base font-bold text-slate-900">{activeBatch.file_name}</h2>
                  <p className="text-xs text-slate-500">
                    Status: <strong>{activeBatch.status}</strong> • {activeBatch.sheet_count} worksheets
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={async () => {
                      const blob = await financeModulesService.downloadImportErrorReport(activeBatch.id);
                      saveBlobFile(blob, `import_review_${activeBatch.file_name}`);
                    }}
                  >
                    <FileDown className="h-3.5 w-3.5" /> Error Report
                  </Button>
                  {activeBatch.status !== "IMPORTED" && (
                    <Button size="sm" variant="success" onClick={() => setSummaryOpen(true)}>
                      <CheckCircle2 className="h-3.5 w-3.5" /> Review Summary &amp; Import
                    </Button>
                  )}
                </div>
              </div>

              <div className="grid grid-cols-4 gap-2 text-center text-xs">
                <div className="rounded-xl bg-emerald-50 p-2"><span className="text-emerald-700">Confirmed</span><p className="font-extrabold text-emerald-900">{activeBatch.confirmed_count}</p></div>
                <div className="rounded-xl bg-orange-50 p-2"><span className="text-orange-700">Needs Review</span><p className="font-extrabold text-orange-900">{activeBatch.needs_review_count}</p></div>
                <div className="rounded-xl bg-slate-100 p-2"><span className="text-slate-600">Skipped</span><p className="font-extrabold text-slate-900">{activeBatch.skipped_count}</p></div>
                <div className="rounded-xl bg-blue-50 p-2"><span className="text-blue-700">Imported</span><p className="font-extrabold text-blue-900">{activeBatch.imported_count}</p></div>
              </div>

              {/* Filter by Sheet and Review Status */}
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <Select value={selectedSheet} onChange={(e) => setSelectedSheet(e.target.value)}>
                  <option value="">All Worksheets ({activeBatch.sheets?.length || 0})</option>
                  {(activeBatch.sheets || []).map((s) => (
                    <option key={s.id} value={s.sheet_name}>
                      {s.sheet_name} — {s.needs_review_count} review / {s.total_rows_count} rows
                    </option>
                  ))}
                </Select>
                <Select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
                  <option value="NEEDS_REVIEW">Needs Review Only</option>
                  <option value="CONFIRMED">Confirmed Ready</option>
                  <option value="SKIPPED">Skipped Rows</option>
                  <option value="IMPORTED">Imported Rows</option>
                  <option value="">All Non-Blank Rows</option>
                </Select>
              </div>
            </CardContent>
          </Card>

          {/* Sheet Warnings if a single sheet is selected */}
          {selectedSheet && (
            (() => {
              const sp = (activeBatch.sheets || []).find((s) => s.sheet_name === selectedSheet);
              if (!sp) return null;
              return (
                <Card className="border-amber-200 bg-amber-50/40">
                  <CardContent className="p-3.5 text-xs space-y-1">
                    <p className="font-bold text-slate-900">
                      Customer: {sp.detected_customer_name} • Mobiles:{" "}
                      {sp.detected_mobiles?.map((m) => m.raw).join(", ") || "None"}
                    </p>
                    {sp.warnings?.length > 0 && (
                      <p className="text-amber-800">Warnings: {sp.warnings.join(" | ")}</p>
                    )}
                  </CardContent>
                </Card>
              );
            })()
          )}

          {/* Row Review List */}
          {rowsQuery.isLoading ? (
            <CardSkeleton count={4} />
          ) : (
            <div className="space-y-2.5">
              {rows.map((row) => (
                <Card key={row.id} className={row.review_status === "NEEDS_REVIEW" ? "border-orange-300" : ""}>
                  <CardContent className="p-3.5 space-y-2">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <p className="text-sm font-bold text-slate-900">
                          {row.sheet_name} • Row {row.row_number} <span className="text-xs font-normal text-slate-500">({row.target_loan_group})</span>
                        </p>
                        <p className="text-xs text-slate-600">
                          Raw: Date=<strong>{row.raw_date_text || "-"}</strong> | Finance=<strong>{row.raw_finance || "-"}</strong> | Total=<strong>{row.raw_total || "-"}</strong> | Interest=<strong>{row.raw_interest || "-"}</strong>
                          {row.raw_mobile ? ` | Mob=${row.raw_mobile}` : ""}
                        </p>
                      </div>
                      <Badge
                        className={
                          row.review_status === "NEEDS_REVIEW"
                            ? "border-orange-200 bg-orange-50 text-orange-700"
                            : row.review_status === "CONFIRMED"
                            ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                            : row.review_status === "IMPORTED"
                            ? "border-blue-200 bg-blue-50 text-blue-700"
                            : "border-slate-200 bg-slate-100 text-slate-600"
                        }
                      >
                        {row.review_status}
                      </Badge>
                    </div>

                    {row.flags?.length > 0 && (
                      <div className="flex flex-wrap gap-1">
                        {row.flags.map((f) => (
                          <span key={f} className="inline-flex items-center gap-1 rounded-md bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-800 border border-amber-200">
                            <AlertTriangle className="h-2.5 w-2.5" /> {f}
                          </span>
                        ))}
                      </div>
                    )}

                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-slate-50 p-2.5 text-xs">
                      <div>
                        <span>Interpretation: <strong>{row.final_classification_display}</strong></span>
                        {row.interpreted_principal && <span> • P: {formatINR(row.interpreted_principal)}</span>}
                        {row.interpreted_interest && <span> • I: {formatINR(row.interpreted_interest)}</span>}
                        {row.parsed_date && <span> • {formatDate(row.parsed_date)}</span>}
                      </div>
                      {activeBatch.status !== "IMPORTED" && (
                        <div className="flex gap-1.5">
                          <Button size="sm" variant="outline" onClick={() => setEditingRow({ ...row })}>
                            Classify / Edit
                          </Button>
                          {row.review_status === "NEEDS_REVIEW" && (
                            <>
                              <Button
                                size="sm"
                                variant="success"
                                onClick={() => updateRowMutation.mutate({ ...row, review_status: "CONFIRMED" })}
                              >
                                Confirm
                              </Button>
                              <Button
                                size="sm"
                                variant="ghost"
                                onClick={() => updateRowMutation.mutate({ ...row, review_status: "SKIPPED" })}
                              >
                                Skip
                              </Button>
                            </>
                          )}
                        </div>
                      )}
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </>
      )}

      {/* Manual Classification Sheet */}
      <BottomSheet open={Boolean(editingRow)} onOpenChange={(o) => !o && setEditingRow(null)} title="Classify & Correct Row">
        {editingRow && (
          <div className="space-y-3.5">
            <div className="rounded-xl bg-slate-50 p-3 text-xs text-slate-700">
              <p><strong>{editingRow.sheet_name}</strong> (Row {editingRow.row_number})</p>
              <p>Raw Date: {editingRow.raw_date_text || "-"} | Finance: {editingRow.raw_finance || "-"} | Total: {editingRow.raw_total || "-"} | Interest: {editingRow.raw_interest || "-"}</p>
            </div>
            <Field label="Classification">
              <Select
                value={editingRow.final_classification}
                onChange={(e) => setEditingRow({ ...editingRow, final_classification: e.target.value })}
              >
                {CLASSIFICATIONS.map((c) => (
                  <option key={c.value} value={c.value}>{c.label}</option>
                ))}
              </Select>
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Corrected Date">
                <Input
                  type="date"
                  value={editingRow.parsed_date || ""}
                  onChange={(e) => setEditingRow({ ...editingRow, parsed_date: e.target.value })}
                />
              </Field>
              <Field label="Loan Group / Block">
                <Input
                  value={editingRow.target_loan_group || ""}
                  onChange={(e) => setEditingRow({ ...editingRow, target_loan_group: e.target.value })}
                />
              </Field>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Principal Amount (₹)">
                <Input
                  prefix="₹"
                  type="number"
                  step="0.01"
                  value={editingRow.interpreted_principal || ""}
                  onChange={(e) => setEditingRow({ ...editingRow, interpreted_principal: e.target.value })}
                />
              </Field>
              <Field label="Interest Amount (₹)">
                <Input
                  prefix="₹"
                  type="number"
                  step="0.01"
                  value={editingRow.interpreted_interest || ""}
                  onChange={(e) => setEditingRow({ ...editingRow, interpreted_interest: e.target.value })}
                />
              </Field>
            </div>
            <Field label="Review Status">
              <Select
                value={editingRow.review_status}
                onChange={(e) => setEditingRow({ ...editingRow, review_status: e.target.value })}
              >
                <option value="CONFIRMED">Confirmed (Ready to Import)</option>
                <option value="NEEDS_REVIEW">Needs Review</option>
                <option value="SKIPPED">Skip Row</option>
              </Select>
            </Field>
            <Field label="Admin Notes">
              <Textarea
                value={editingRow.admin_notes || ""}
                onChange={(e) => setEditingRow({ ...editingRow, admin_notes: e.target.value })}
              />
            </Field>
            <Button className="w-full" loading={updateRowMutation.isPending} onClick={() => updateRowMutation.mutate(editingRow)}>
              Save Row Classification
            </Button>
          </div>
        )}
      </BottomSheet>

      {/* Pre-Import Verification Summary Sheet */}
      <BottomSheet open={summaryOpen} onOpenChange={setSummaryOpen} title="Migration Summary & Confirmation">
        {summaryQuery.isLoading ? (
          <CardSkeleton count={2} />
        ) : summaryQuery.data ? (
          <div className="space-y-4 text-sm">
            <div className="grid grid-cols-2 gap-2.5 rounded-xl bg-slate-50 p-3 text-xs">
              <div><span className="text-slate-500">Loans to Create</span><p className="font-extrabold text-slate-900">{summaryQuery.data.confirmed_totals.loans_to_create}</p></div>
              <div><span className="text-slate-500">Payments to Create</span><p className="font-extrabold text-slate-900">{summaryQuery.data.confirmed_totals.payments_to_create}</p></div>
              <div><span className="text-slate-500">Principal Disbursed</span><p className="font-extrabold text-blue-700">{formatINR(summaryQuery.data.confirmed_totals.total_principal_to_import)}</p></div>
              <div><span className="text-slate-500">Interest Recorded</span><p className="font-extrabold text-emerald-700">{formatINR(summaryQuery.data.confirmed_totals.total_interest_collected_to_import)}</p></div>
            </div>

            {summaryQuery.data.counts.needs_review_rows > 0 && (
              <div className="rounded-xl border border-orange-200 bg-orange-50 p-3 text-xs text-orange-900">
                <strong>{summaryQuery.data.counts.needs_review_rows} row(s)</strong> still need review. You can resolve them first, or explicitly import only confirmed rows while skipping unresolved rows.
              </div>
            )}

            {summaryQuery.data.consistency_warnings?.length > 0 && (
              <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-900 space-y-1">
                <p className="font-bold">Consistency Warnings:</p>
                <ul className="list-disc pl-4 space-y-0.5">
                  {summaryQuery.data.consistency_warnings.slice(0, 8).map((w, i) => <li key={i}>{w}</li>)}
                </ul>
              </div>
            )}

            <div className="space-y-2">
              {summaryQuery.data.counts.needs_review_rows === 0 ? (
                <Button
                  variant="success"
                  className="w-full"
                  loading={confirmImportMutation.isPending}
                  onClick={() => confirmImportMutation.mutate(false)}
                >
                  Confirm &amp; Import All Verified Records
                </Button>
              ) : (
                <Button
                  variant="primary"
                  className="w-full"
                  loading={confirmImportMutation.isPending}
                  onClick={() => confirmImportMutation.mutate(true)}
                >
                  Import Confirmed Only (Skip {summaryQuery.data.counts.needs_review_rows} Unresolved)
                </Button>
              )}
            </div>
          </div>
        ) : null}
      </BottomSheet>
    </div>
  );
}
