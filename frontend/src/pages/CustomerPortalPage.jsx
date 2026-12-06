import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AlertCircle, CalendarClock, FileDown, ShieldCheck } from "lucide-react";

import { Badge, Card, CardContent } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { RepaymentProgressBar } from "@/components/ui/RepaymentProgressBar";
import { CardSkeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { extractErrorMessage } from "@/lib/api";
import { formatDate, formatINR, getLoanStatusTone, getTrustScoreMeta } from "@/lib/format";
import { customerService } from "@/services/customerService";
import { saveBlobFile } from "@/services/financeModulesService";

export default function CustomerPortalPage() {
  const { showToast } = useToast();
  const [tab, setTab] = useState("dues");

  const { data, isLoading, isError } = useQuery({
    queryKey: ["customer-portal-me"],
    queryFn: () => customerService.getPortalMe(),
  });

  if (isLoading) return <CardSkeleton count={4} />;
  if (isError || !data?.customer) {
    return (
      <Card>
        <CardContent className="p-4 text-sm text-red-600">
          Unable to load your profile dues. Please contact the administrator.
        </CardContent>
      </Card>
    );
  }

  const { customer, summary, active_loans, closed_loans, dues, repayment_history, ledger, trust_score } = data;
  const trustMeta = getTrustScoreMeta(trust_score?.score);

  const handleDownloadReceipt = async (payment) => {
    try {
      const blob = await customerService.downloadPortalReceiptPdf(payment.id);
      saveBlobFile(blob, `${payment.latest_receipt?.receipt_number || payment.payment_reference}.pdf`);
    } catch (err) {
      showToast(extractErrorMessage(err), "error");
    }
  };

  const handleExportLedger = async (fmt) => {
    try {
      const blob = await customerService.downloadPortalLedger(fmt);
      saveBlobFile(blob, `${customer.customer_code}_ledger.${fmt}`);
    } catch (err) {
      showToast(extractErrorMessage(err), "error");
    }
  };

  return (
    <div className="space-y-4">
      {/* Header Banner */}
      <Card>
        <CardContent className="p-4 flex items-start justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-xl font-extrabold text-slate-900">{customer.full_name}</h1>
              <Badge className="border-slate-200 bg-slate-100 text-slate-700">{customer.customer_code}</Badge>
            </div>
            <p className="mt-1 text-xs text-slate-500">
              Mobile: {customer.primary_mobile || "-"} • Joined {formatDate(customer.joining_date)}
            </p>
          </div>
          <Badge className={`${trustMeta.tone} shrink-0`}>
            <ShieldCheck className="h-3.5 w-3.5" /> Trust {trust_score?.score ?? 75}
          </Badge>
        </CardContent>
      </Card>

      {/* Customer Dues Summary Cards */}
      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
        <Card className="border-orange-200 bg-orange-50/50">
          <CardContent className="p-3.5">
            <span className="text-[11px] font-semibold uppercase text-orange-700">Total Amount Due</span>
            <p className="mt-1 text-lg font-extrabold text-orange-700">{formatINR(summary.total_amount_due)}</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-3.5">
            <span className="text-[11px] font-semibold uppercase text-slate-500">Pending Principal</span>
            <p className="mt-1 text-lg font-extrabold text-slate-900">{formatINR(summary.outstanding_principal)}</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-3.5">
            <span className="text-[11px] font-semibold uppercase text-slate-500">Interest Balance</span>
            <p className="mt-1 text-lg font-extrabold text-emerald-600">{formatINR(summary.outstanding_interest)}</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-3.5">
            <span className="text-[11px] font-semibold uppercase text-slate-500">Next Due Date</span>
            <p className="mt-1 text-base font-extrabold text-slate-900">
              {summary.nearest_deadline ? formatDate(summary.nearest_deadline) : "No Pending Due"}
            </p>
          </CardContent>
        </Card>
      </div>

      {/* Section Tabs */}
      <div className="flex gap-1.5 overflow-x-auto pb-1">
        {[
          { key: "dues", label: `Upcoming & Overdue Dues (${dues.length})` },
          { key: "loans", label: `My Loans (${active_loans.length + closed_loans.length})` },
          { key: "payments", label: `Receipts (${repayment_history.length})` },
          { key: "ledger", label: "My Ledger" },
        ].map((t) => (
          <button
            key={t.key}
            type="button"
            onClick={() => setTab(t.key)}
            className={`shrink-0 rounded-full px-4 py-2 text-xs font-semibold ${
              tab === t.key ? "bg-slate-900 text-white" : "border border-slate-200 bg-white text-slate-600"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "dues" && (
        <div className="space-y-2.5">
          {dues.length === 0 ? (
            <Card>
              <CardContent className="p-6 text-center text-sm text-slate-500">
                <CalendarClock className="mx-auto mb-2 h-8 w-8 text-emerald-500" />
                No scheduled pending or overdue installments right now.
              </CardContent>
            </Card>
          ) : (
            dues.map((d) => (
              <Card key={d.id} className={d.overdue_days > 0 ? "border-red-200 bg-red-50/30" : ""}>
                <CardContent className="p-4 flex items-center justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-bold text-slate-900">{d.loan_code}</span>
                      {d.installment_number && (
                        <span className="text-xs text-slate-500">
                          {d.month_label ? `${d.month_label} (#${d.installment_number})` : `Installment #${d.installment_number}`}
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-slate-600 mt-0.5">Due Date: {formatDate(d.due_date)}</p>
                  </div>
                  <div className="text-right">
                    <p className="text-base font-extrabold text-slate-900">{formatINR(d.expected_amount)}</p>
                    {d.status === "SKIPPED" || d.is_skipped ? (
                      <Badge className="border-amber-200 bg-amber-50 text-amber-800">
                        Skipped (Pay Later)
                      </Badge>
                    ) : d.overdue_days > 0 ? (
                      <Badge className="border-red-200 bg-red-50 text-red-700">
                        <AlertCircle className="h-3 w-3" /> {d.overdue_days}d Overdue
                      </Badge>
                    ) : (
                      <Badge className="border-orange-200 bg-orange-50 text-orange-700">
                        {d.days_remaining === 0 ? "Due Today" : `In ${d.days_remaining}d`}
                      </Badge>
                    )}
                  </div>
                </CardContent>
              </Card>
            ))
          )}
        </div>
      )}

      {tab === "loans" && (
        <div className="space-y-3">
          {active_loans.map((ln) => {
            const isFin = ln.loan_type === "FINANCE";
            const fs = ln.financial_summary || {};
            return (
              <Card key={ln.id}>
                <CardContent className="p-4 space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <div>
                      <span className="font-bold text-slate-900">{ln.loan_code}</span>
                      <span className="ml-2 text-xs text-slate-500">{ln.loan_type_display}</span>
                    </div>
                    <div className="flex flex-wrap items-center gap-1">
                      {(ln.is_renewed || ln.renewal_count > 0) && (
                        <Badge className="border-indigo-200 bg-indigo-50 text-indigo-700">
                          Renewed ×{ln.renewal_count}
                        </Badge>
                      )}
                      <Badge className={getLoanStatusTone(ln.status)}>{ln.status_display}</Badge>
                    </div>
                  </div>
                  <p className="text-xs text-slate-500">
                    Started {formatDate(ln.loan_start_date)}
                    {ln.due_date ? ` • Due ${formatDate(ln.due_date)}` : ""}
                  </p>
                  {isFin ? (
                    <div className="space-y-2">
                      <RepaymentProgressBar
                        collected={fs.total_collected}
                        total={fs.total_repayment_amount}
                        compact
                      />
                      <div className="grid grid-cols-2 gap-2 rounded-xl bg-slate-50 p-2.5 text-xs sm:grid-cols-4">
                        <div><span className="text-slate-500">Total Payable</span><p className="font-bold">{formatINR(fs.total_repayment_amount)}</p></div>
                        <div><span className="text-slate-500">Collected</span><p className="font-bold text-emerald-700">{formatINR(fs.total_collected)}</p></div>
                        <div><span className="text-slate-500">Remaining</span><p className="font-bold text-orange-600">{formatINR(fs.remaining_payable)}</p></div>
                        <div><span className="text-slate-500">Pending Principal</span><p className="font-bold text-blue-700">{formatINR(fs.outstanding_principal)}</p></div>
                      </div>
                    </div>
                  ) : (
                    <div className="grid grid-cols-2 gap-2 rounded-xl bg-slate-50 p-2.5 text-xs sm:grid-cols-4">
                      <div>
                        <span className="text-slate-500">Pending Principal</span>
                        <p className="font-bold text-slate-900">{formatINR(fs.outstanding_principal)}</p>
                        {Number(fs.principal_repaid || 0) > 0 && (
                          <p className="text-[10px] text-slate-400">Orig: {formatINR(fs.original_principal)}</p>
                        )}
                      </div>
                      <div><span className="text-slate-500">Monthly Int.</span><p className="font-bold text-emerald-600">{formatINR(fs.monthly_interest_amount)}</p></div>
                      <div><span className="text-slate-500">Int. Collected</span><p className="font-bold text-emerald-700">{formatINR(fs.interest_received)}</p></div>
                      <div><span className="text-slate-500">Pending Int.</span><p className="font-bold text-emerald-600">{formatINR(fs.outstanding_interest)}</p></div>
                    </div>
                  )}
                </CardContent>
              </Card>
            );
          })}
          {closed_loans.length > 0 && (
            <div className="space-y-2 pt-2">
              <h2 className="text-xs font-bold uppercase text-slate-500">Closed Loans ({closed_loans.length})</h2>
              {closed_loans.map((ln) => (
                <Card key={ln.id}>
                  <CardContent className="p-3.5 flex items-center justify-between text-xs">
                    <div>
                      <p className="font-bold text-slate-900">{ln.loan_code} • {formatINR(ln.principal_amount)}</p>
                      <p className="text-slate-500">Closed {formatDate(ln.closed_at)}</p>
                    </div>
                    <Badge className={getLoanStatusTone("CLOSED")}>Closed</Badge>
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </div>
      )}

      {tab === "payments" && (
        <div className="space-y-2.5">
          {repayment_history.length === 0 ? (
            <Card><CardContent className="p-4 text-sm text-slate-500">No payments recorded yet.</CardContent></Card>
          ) : (
            repayment_history.map((p) => (
              <Card key={p.id}>
                <CardContent className="p-3.5 flex items-center justify-between gap-2">
                  <div>
                    <p className="text-sm font-bold text-slate-900">
                      {formatINR(p.total_amount)} <span className="text-xs font-normal text-slate-500">({p.loan_code})</span>
                      {p.for_months_label && (
                        <span className="ml-1.5 rounded bg-emerald-50 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-700">
                          For: {p.for_months_label}
                        </span>
                      )}
                    </p>
                    <p className="text-xs text-slate-500">
                      {formatDate(p.payment_date)} • P: {formatINR(p.principal_component)} | I: {formatINR(p.interest_component)}
                    </p>
                  </div>
                  <Button size="sm" variant="outline" onClick={() => handleDownloadReceipt(p)}>
                    <FileDown className="h-3.5 w-3.5" /> Receipt
                  </Button>
                </CardContent>
              </Card>
            ))
          )}
        </div>
      )}

      {tab === "ledger" && (
        <div className="space-y-3">
          <div className="flex justify-end gap-2">
            <Button size="sm" variant="outline" onClick={() => handleExportLedger("pdf")}><FileDown className="h-3.5 w-3.5" /> PDF</Button>
            <Button size="sm" variant="outline" onClick={() => handleExportLedger("xlsx")}><FileDown className="h-3.5 w-3.5" /> Excel</Button>
          </div>
          <div className="space-y-2">
            {ledger.map((r) => (
              <Card key={r.id}>
                <CardContent className="p-3.5 flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-xs font-bold text-slate-900">{r.description}</p>
                    <p className="text-[11px] text-slate-500">{formatDate(r.date)} • {r.loan_code}</p>
                  </div>
                  <div className="text-right shrink-0">
                    {r.debit ? (
                      <p className="text-sm font-bold text-red-600">+{formatINR(r.debit)} Dr</p>
                    ) : (
                      <p className="text-sm font-bold text-emerald-600">-{formatINR(r.credit)} Cr</p>
                    )}
                    <p className="text-[11px] text-slate-500">Bal: {formatINR(r.running_balance)}</p>
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
