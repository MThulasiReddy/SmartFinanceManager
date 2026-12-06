import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { FileDown, FileSpreadsheet } from "lucide-react";

import { Card, CardContent } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select } from "@/components/ui/Input";
import { CardSkeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { extractErrorMessage } from "@/lib/api";
import { customerService } from "@/services/customerService";
import { financeModulesService, saveBlobFile } from "@/services/financeModulesService";

const REPORTS = [
  { key: "customer", label: "Customer Report" },
  { key: "loan", label: "Loan Report" },
  { key: "payment", label: "Payment Report" },
  { key: "interest_collection", label: "Interest Collection Report" },
  { key: "finance_repayment", label: "Finance Repayment Report" },
  { key: "outstanding_principal", label: "Outstanding Principal Report" },
  { key: "renewal_maturity", label: "Renewal & Maturity Report" },
  { key: "overdue", label: "Overdue Report" },
  { key: "daily_cashbook", label: "Daily Cashbook Report" },
  { key: "monthly_business", label: "Monthly Business Report" },
  { key: "customer_ledger", label: "Customer Ledger Report" },
  { key: "trust_score", label: "Trust Score Report" },
];

export default function ReportsPage() {
  const { showToast } = useToast();
  const [reportType, setReportType] = useState("outstanding_principal");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [customerId, setCustomerId] = useState("");

  const customersQuery = useQuery({
    queryKey: ["customers", "select-all"],
    queryFn: () => customerService.list({ page_size: 200 }),
  });

  const params = {
    date_from: dateFrom || undefined,
    date_to: dateTo || undefined,
    customer: customerId || undefined,
  };

  const reportQuery = useQuery({
    queryKey: ["report", reportType, dateFrom, dateTo, customerId],
    queryFn: () => financeModulesService.getReportPreview(reportType, params),
  });

  const handleDownload = async (fmt) => {
    try {
      const blob = await financeModulesService.downloadReport(reportType, fmt, params);
      saveBlobFile(blob, `${reportType}_report.${fmt}`);
    } catch (err) {
      showToast(extractErrorMessage(err), "error");
    }
  };

  const dataset = reportQuery.data;

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-extrabold text-slate-900">Reports &amp; Exports</h1>
        <p className="text-xs text-slate-500">Professional PDF and Excel exports filtered by date &amp; customer</p>
      </div>

      <Card>
        <CardContent className="p-4 space-y-3">
          <Field label="Report Type">
            <Select value={reportType} onChange={(e) => setReportType(e.target.value)}>
              {REPORTS.map((r) => (
                <option key={r.key} value={r.key}>{r.label}</option>
              ))}
            </Select>
          </Field>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <Field label="From Date">
              <Input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
            </Field>
            <Field label="To Date">
              <Input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
            </Field>
            <Field label="Customer (Optional)">
              <Select value={customerId} onChange={(e) => setCustomerId(e.target.value)}>
                <option value="">All Customers</option>
                {(customersQuery.data?.results || []).map((c) => (
                  <option key={c.id} value={c.id}>{c.full_name} ({c.customer_code})</option>
                ))}
              </Select>
            </Field>
          </div>

          <div className="flex gap-2.5 pt-1">
            <Button className="flex-1" onClick={() => handleDownload("pdf")}>
              <FileDown className="h-4 w-4" /> Download PDF
            </Button>
            <Button variant="outline" className="flex-1" onClick={() => handleDownload("xlsx")}>
              <FileSpreadsheet className="h-4 w-4 text-emerald-600" /> Export Excel
            </Button>
          </div>
        </CardContent>
      </Card>

      {reportQuery.isLoading ? (
        <CardSkeleton count={3} />
      ) : dataset ? (
        <Card>
          <CardContent className="p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-bold text-slate-900">{dataset.title}</h2>
              <span className="text-xs text-slate-500">{dataset.rows.length} rows</span>
            </div>

            {dataset.summary && Object.keys(dataset.summary).length > 0 && (
              <div className="flex flex-wrap gap-2 rounded-xl bg-slate-50 p-3 text-xs">
                {Object.entries(dataset.summary).map(([k, v]) => (
                  <span key={k} className="rounded-lg border border-slate-200 bg-white px-2.5 py-1">
                    <span className="text-slate-500">{k}: </span>
                    <strong className="text-slate-900">{v}</strong>
                  </span>
                ))}
              </div>
            )}

            {/* Mobile-friendly card rows + responsive desktop table */}
            <div className="space-y-2 md:hidden">
              {dataset.rows.slice(0, 50).map((row, rIdx) => (
                <div key={rIdx} className="rounded-xl border border-slate-200 p-3 text-xs space-y-1">
                  {dataset.columns.map((col, cIdx) => (
                    <div key={col} className="flex justify-between gap-2">
                      <span className="text-slate-500">{col}</span>
                      <span className="font-semibold text-slate-900 text-right">{row[cIdx]}</span>
                    </div>
                  ))}
                </div>
              ))}
            </div>

            <div className="hidden overflow-x-auto md:block">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-500">
                    {dataset.columns.map((col) => (
                      <th key={col} className="py-2 pr-3 font-semibold">{col}</th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {dataset.rows.slice(0, 100).map((row, idx) => (
                    <tr key={idx}>
                      {row.map((cell, cIdx) => (
                        <td key={cIdx} className="py-2 pr-3 text-slate-800">{cell}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
