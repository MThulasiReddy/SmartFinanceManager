import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft,
  Edit3,
  FileDown,
  IndianRupee,
  KeyRound,
  MessageCircle,
  Phone,
  PlusCircle,
  ShieldAlert,
  Trash2,
} from "lucide-react";

import { Badge, Card, CardContent } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { BottomSheet } from "@/components/ui/BottomSheet";
import { Field, Input, Select, Textarea } from "@/components/ui/Input";
import { RepaymentProgressBar } from "@/components/ui/RepaymentProgressBar";
import { CardSkeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { CustomerFormSheet } from "@/components/shared/CustomerFormSheet";
import { LoanFormSheet } from "@/components/shared/LoanFormSheet";
import { PaymentFormSheet } from "@/components/shared/PaymentFormSheet";
import { WhatsAppReminderSheet } from "@/components/shared/WhatsAppReminderSheet";
import { useAuth } from "@/hooks/useAuth";
import { extractErrorMessage } from "@/lib/api";
import { formatDate, formatINR, getLoanStatusTone, getTrustScoreMeta } from "@/lib/format";
import { customerService } from "@/services/customerService";
import { financeModulesService, saveBlobFile } from "@/services/financeModulesService";
import { paymentService } from "@/services/paymentService";

export default function CustomerDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { isAdmin, isSuperuser } = useAuth();
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const [tab, setTab] = useState("loans");
  const [editOpen, setEditOpen] = useState(false);
  const [loanOpen, setLoanOpen] = useState(false);
  const [payOpen, setPayOpen] = useState(false);
  const [waOpen, setWaOpen] = useState(false);
  const [trustAdjustOpen, setTrustAdjustOpen] = useState(false);
  const [adjDelta, setAdjDelta] = useState("0");
  const [adjReason, setAdjReason] = useState("");
  const [ledgerLoanFilter, setLedgerLoanFilter] = useState("");
  const [portalPwdOpen, setPortalPwdOpen] = useState(false);
  const [portalPwd, setPortalPwd] = useState("");

  const { data, isLoading } = useQuery({
    queryKey: ["customer-profile", id],
    queryFn: () => customerService.getProfile(id),
  });

  const adjustTrustMutation = useMutation({
    mutationFn: () =>
      financeModulesService.adjustTrustScore({
        customer: id,
        adjustment: Number(adjDelta),
        reason: adjReason,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["customer-profile", id] });
      showToast("Trust score adjustment recorded.");
      setTrustAdjustOpen(false);
      setAdjReason("");
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  const setPortalPwdMutation = useMutation({
    mutationFn: () => customerService.setPortalPassword(id, portalPwd),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["customer-profile", id] });
      showToast("Customer mobile login password updated.");
      setPortalPwdOpen(false);
      setPortalPwd("");
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  const deleteCustomerMutation = useMutation({
    mutationFn: () => customerService.deleteCustomer(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["customers"] });
      queryClient.invalidateQueries({ queryKey: ["loans"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      queryClient.invalidateQueries({ queryKey: ["deadlines"] });
      showToast("Customer deleted.");
      navigate("/customers", { replace: true });
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  if (isLoading) return <CardSkeleton count={4} />;
  if (!data?.customer) return <p className="text-sm text-red-600">Customer not found.</p>;

  const { customer, summary, active_loans, closed_loans, repayment_history, trust_score, trust_score_history, ledger, reminder_history } = data;
  const trustMeta = getTrustScoreMeta(trust_score?.score);

  const filteredLedger = (ledger || []).filter((r) => !ledgerLoanFilter || r.loan_id === ledgerLoanFilter);

  const handleExportLedger = async (fmt) => {
    try {
      const blob = await customerService.downloadLedger(id, fmt, ledgerLoanFilter ? { loan: ledgerLoanFilter } : {});
      saveBlobFile(blob, `${customer.customer_code}_ledger.${fmt}`);
    } catch (err) {
      showToast(extractErrorMessage(err), "error");
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-2">
        <Button variant="ghost" size="sm" onClick={() => navigate("/customers")}>
          <ArrowLeft className="h-4 w-4" /> Customers
        </Button>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" onClick={() => setWaOpen(true)}>
            <MessageCircle className="h-4 w-4 text-emerald-600" /> Remind
          </Button>
          {isAdmin && (
            <Button variant="outline" size="sm" onClick={() => setEditOpen(true)}>
              <Edit3 className="h-4 w-4" /> Edit
            </Button>
          )}
          {isSuperuser && (
            <Button
              variant="outline"
              size="sm"
              className="border-red-200 text-red-600 hover:bg-red-50"
              loading={deleteCustomerMutation.isPending}
              onClick={() => {
                if (!window.confirm(`Permanently delete customer '${customer.full_name}' (${customer.customer_code}) and all linked loans/history?`)) return;
                deleteCustomerMutation.mutate();
              }}
            >
              <Trash2 className="h-4 w-4" /> Delete
            </Button>
          )}
        </div>
      </div>

      {/* Customer Header Card */}
      <Card>
        <CardContent className="p-4 space-y-3">
          <div className="flex items-start justify-between gap-3">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-xl font-extrabold text-slate-900">{customer.full_name}</h1>
                <Badge className="border-slate-200 bg-slate-100 text-slate-700">{customer.customer_code}</Badge>
                <Badge className={customer.status === "ACTIVE" ? "border-emerald-200 bg-emerald-50 text-emerald-700" : "border-slate-200 bg-slate-100 text-slate-600"}>
                  {customer.status}
                </Badge>
              </div>
              <div className="mt-1.5 flex flex-wrap gap-3 text-xs text-slate-600">
                <span className="inline-flex items-center gap-1">
                  <Phone className="h-3.5 w-3.5" /> {customer.primary_mobile || "No primary mobile"}
                </span>
                {customer.address && <span>• {customer.address}</span>}
                <span>• Joined {formatDate(customer.joining_date)}</span>
              </div>
              {customer.contacts?.length > 1 && (
                <p className="mt-1 text-xs text-slate-500">
                  All Numbers: {customer.contacts.map((ct) => ct.mobile_number).join(", ")}
                </p>
              )}
              <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
                <Badge className={customer.has_portal_access ? "border-blue-200 bg-blue-50 text-blue-700" : "border-slate-200 bg-slate-100 text-slate-500"}>
                  {customer.has_portal_access ? `Portal Login: ${customer.portal_username}` : "Portal Login: Disabled"}
                </Badge>
                {isAdmin && (
                  <button
                    type="button"
                    onClick={() => setPortalPwdOpen(true)}
                    className="inline-flex items-center gap-1 font-semibold text-blue-600 hover:underline"
                  >
                    <KeyRound className="h-3.5 w-3.5" />
                    {customer.has_portal_access ? "Reset Login Password" : "Enable Customer Login"}
                  </button>
                )}
              </div>
            </div>
            <Badge className={`${trustMeta.tone} shrink-0 text-sm px-3 py-1`}>
              Trust {trust_score?.score ?? 75}/100
            </Badge>
          </div>

          {isAdmin && (
            <div className="grid grid-cols-2 gap-2.5 pt-1">
              <Button variant="outline" onClick={() => setLoanOpen(true)}>
                <PlusCircle className="h-4 w-4" /> Give Loan
              </Button>
              <Button variant="success" onClick={() => setPayOpen(true)}>
                <IndianRupee className="h-4 w-4" /> Record Payment
              </Button>
            </div>
          )}
        </CardContent>
      </Card>

      {/* 360 Summary Numbers */}
      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-5">
        <Card><CardContent className="p-3"><span className="text-[11px] font-semibold text-slate-500">Principal Given</span><p className="mt-1 text-base font-extrabold text-slate-900">{formatINR(summary.total_original_principal)}</p></CardContent></Card>
        <Card><CardContent className="p-3"><span className="text-[11px] font-semibold text-slate-500">Principal Repaid</span><p className="mt-1 text-base font-extrabold text-blue-700">{formatINR(summary.total_principal_repaid)}</p></CardContent></Card>
        <Card><CardContent className="p-3"><span className="text-[11px] font-semibold text-slate-500">Pending Principal</span><p className="mt-1 text-base font-extrabold text-slate-900">{formatINR(summary.outstanding_principal)}</p></CardContent></Card>
        <Card><CardContent className="p-3"><span className="text-[11px] font-semibold text-slate-500">Interest Collected</span><p className="mt-1 text-base font-extrabold text-emerald-700">{formatINR(summary.total_interest_collected)}</p></CardContent></Card>
        <Card className="col-span-2 sm:col-span-1"><CardContent className="p-3"><span className="text-[11px] font-semibold text-slate-500">Pending Interest</span><p className="mt-1 text-base font-extrabold text-emerald-600">{formatINR(summary.outstanding_interest)}</p></CardContent></Card>
      </div>

      {/* Tabs */}
      <div className="flex gap-1.5 overflow-x-auto pb-1">
        {[
          { key: "loans", label: `Loans (${active_loans.length + closed_loans.length})` },
          { key: "ledger", label: "Ledger" },
          { key: "payments", label: `Payments (${repayment_history.length})` },
          { key: "trust", label: "Trust & Reminders" },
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

      {tab === "loans" && (
        <div className="space-y-4">
          <div className="space-y-2.5">
            <h2 className="text-sm font-bold text-slate-800">Active Loans ({active_loans.length})</h2>
            {active_loans.length === 0 ? (
              <p className="rounded-xl border border-slate-200 bg-white p-4 text-sm text-slate-500">No active loans.</p>
            ) : (
              active_loans.map((ln) => {
                const isFin = ln.loan_type === "FINANCE";
                const fs = ln.financial_summary || {};
                return (
                  <Card key={ln.id} className="cursor-pointer hover:border-blue-300" onClick={() => navigate(`/loans/${ln.id}`)}>
                    <CardContent className="p-4">
                      <div className="flex items-center justify-between gap-2">
                        <div>
                          <span className="font-bold text-slate-900">{ln.loan_code}</span>
                          <span className="ml-2 text-xs text-slate-500">
                            {ln.loan_type_display}
                            {ln.due_date ? ` • Maturity ${formatDate(ln.due_date)}` : ""}
                          </span>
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
                      {isFin ? (
                        <div className="mt-2.5 space-y-2">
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
                        <div className="mt-2.5 grid grid-cols-2 gap-2 rounded-xl bg-slate-50 p-2.5 text-xs sm:grid-cols-4">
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
              })
            )}
          </div>

          {closed_loans.length > 0 && (
            <div className="space-y-2.5">
              <h2 className="text-sm font-bold text-slate-800">Closed Loans ({closed_loans.length})</h2>
              {closed_loans.map((ln) => (
                <Card key={ln.id} className="cursor-pointer opacity-85 hover:opacity-100" onClick={() => navigate(`/loans/${ln.id}`)}>
                  <CardContent className="p-3.5 flex items-center justify-between">
                    <div>
                      <p className="text-sm font-bold text-slate-900">{ln.loan_code} • {formatINR(ln.principal_amount)}</p>
                      <p className="text-xs text-slate-500">Started {formatDate(ln.loan_start_date)} • Closed {formatDate(ln.closed_at)}</p>
                    </div>
                    <Badge className={getLoanStatusTone("CLOSED")}>Closed</Badge>
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </div>
      )}

      {tab === "ledger" && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Select className="h-10 w-auto text-xs" value={ledgerLoanFilter} onChange={(e) => setLedgerLoanFilter(e.target.value)}>
              <option value="">All Customer Loans</option>
              {[...active_loans, ...closed_loans].map((ln) => (
                <option key={ln.id} value={ln.id}>{ln.loan_code}</option>
              ))}
            </Select>
            <div className="flex gap-2">
              <Button size="sm" variant="outline" onClick={() => handleExportLedger("pdf")}><FileDown className="h-3.5 w-3.5" /> PDF</Button>
              <Button size="sm" variant="outline" onClick={() => handleExportLedger("xlsx")}><FileDown className="h-3.5 w-3.5" /> Excel</Button>
            </div>
          </div>

          <div className="space-y-2">
            {filteredLedger.map((r) => (
              <Card key={r.id}>
                <CardContent className="p-3.5 flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-xs font-bold text-slate-900">{r.description}</p>
                    <p className="mt-0.5 text-[11px] text-slate-500">
                      {formatDate(r.date)} • {r.loan_code} • {r.payment_mode}
                    </p>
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

      {tab === "payments" && (
        <div className="space-y-2.5">
          {repayment_history.length === 0 ? (
            <p className="rounded-xl border border-slate-200 bg-white p-4 text-sm text-slate-500">No payments recorded yet.</p>
          ) : (
            repayment_history.map((p) => (
              <Card key={p.id}>
                <CardContent className="p-3.5 flex items-center justify-between gap-3">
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
                      {formatDate(p.payment_date)} • P: {formatINR(p.principal_component)} | I: {formatINR(p.interest_component)} • {p.payment_mode}
                    </p>
                  </div>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={async () => {
                      const blob = await paymentService.downloadReceiptPdf(p.id);
                      saveBlobFile(blob, `${p.latest_receipt?.receipt_number || p.payment_reference}.pdf`);
                    }}
                  >
                    <FileDown className="h-3.5 w-3.5" /> Receipt
                  </Button>
                </CardContent>
              </Card>
            ))
          )}
        </div>
      )}

      {tab === "trust" && (
        <div className="space-y-4">
          <Card>
            <CardContent className="p-4 space-y-3">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-xs font-semibold uppercase text-slate-500">Repayment Reliability Score</p>
                  <p className="text-2xl font-extrabold text-slate-900">{trust_score?.score ?? 75} / 100 <span className="text-sm font-semibold text-slate-600">({trustMeta.label})</span></p>
                </div>
                {isAdmin && (
                  <Button size="sm" variant="outline" onClick={() => setTrustAdjustOpen(true)}>
                    <ShieldAlert className="h-3.5 w-3.5" /> Adjust Score
                  </Button>
                )}
              </div>
              <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
                <div className={`h-full ${trustMeta.bar}`} style={{ width: `${trust_score?.score ?? 75}%` }} />
              </div>
              <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
                <div className="rounded-xl bg-slate-50 p-2.5"><span className="text-slate-500">On-Time Ratio</span><p className="font-bold">{trust_score?.on_time_ratio}%</p></div>
                <div className="rounded-xl bg-slate-50 p-2.5"><span className="text-slate-500">Closed Loans</span><p className="font-bold">{trust_score?.completed_loans_count}</p></div>
                <div className="rounded-xl bg-slate-50 p-2.5"><span className="text-slate-500">Partial Payments</span><p className="font-bold">{trust_score?.partial_payments_count}</p></div>
                <div className="rounded-xl bg-slate-50 p-2.5"><span className="text-slate-500">Missed</span><p className="font-bold">{trust_score?.missed_payments_count}</p></div>
              </div>
              {trust_score?.explanation?.notes && (
                <ul className="list-disc pl-5 text-xs text-slate-500 space-y-0.5">
                  {trust_score.explanation.notes.map((n, i) => <li key={i}>{n}</li>)}
                </ul>
              )}
            </CardContent>
          </Card>

          <div className="space-y-2">
            <h3 className="text-sm font-bold text-slate-800">Score History</h3>
            {(trust_score_history || []).map((h) => (
              <Card key={h.id}>
                <CardContent className="p-3 text-xs flex justify-between">
                  <div>
                    <p className="font-semibold text-slate-900">{h.previous_score} → {h.new_score} ({h.trigger_event})</p>
                    <p className="text-slate-500">{h.reason}</p>
                  </div>
                  <span className="text-slate-400">{formatDate(h.created_at)}</span>
                </CardContent>
              </Card>
            ))}
          </div>

          <div className="space-y-2">
            <h3 className="text-sm font-bold text-slate-800">Reminder History ({reminder_history?.length || 0})</h3>
            {(reminder_history || []).map((rm) => (
              <Card key={rm.id}>
                <CardContent className="p-3 text-xs space-y-1">
                  <div className="flex justify-between font-semibold text-slate-800">
                    <span>{rm.loan_code || "Account"} • {rm.recipient_mobile}</span>
                    <span>{formatDate(rm.created_at)}</span>
                  </div>
                  <p className="text-slate-600 whitespace-pre-line">{rm.message_text}</p>
                  <p className="text-[11px] text-amber-700">{rm.status} (Click-to-chat initiation)</p>
                </CardContent>
              </Card>
            ))}
          </div>
        </div>
      )}

      <CustomerFormSheet open={editOpen} onOpenChange={setEditOpen} customer={customer} />
      <LoanFormSheet open={loanOpen} onOpenChange={setLoanOpen} defaultCustomerId={customer.id} />
      <PaymentFormSheet open={payOpen} onOpenChange={setPayOpen} defaultCustomerId={customer.id} />
      <WhatsAppReminderSheet open={waOpen} onOpenChange={setWaOpen} customerId={customer.id} loanId={active_loans[0]?.id || null} />

      <BottomSheet open={trustAdjustOpen} onOpenChange={setTrustAdjustOpen} title="Manual Trust Score Adjustment">
        <div className="space-y-4">
          <Field label="Points Adjustment (-100 to +100)" required>
            <Input type="number" value={adjDelta} onChange={(e) => setAdjDelta(e.target.value)} />
          </Field>
          <Field label="Reason (Recorded in Audit History)" required>
            <Textarea value={adjReason} onChange={(e) => setAdjReason(e.target.value)} placeholder="Explain why score is adjusted..." />
          </Field>
          <Button
            className="w-full"
            loading={adjustTrustMutation.isPending}
            disabled={!adjReason.trim()}
            onClick={() => adjustTrustMutation.mutate()}
          >
            Save Trust Adjustment
          </Button>
        </div>
      </BottomSheet>

      <BottomSheet
        open={portalPwdOpen}
        onOpenChange={setPortalPwdOpen}
        title="Customer Portal Login Password"
        subtitle={`Customer logs in with mobile ${customer.primary_mobile || "(set mobile first)"} and this password`}
      >
        <div className="space-y-4">
          <Field label="Simple Password" required hint="Any simple password or PIN (e.g. 1234)">
            <Input
              type="text"
              value={portalPwd}
              onChange={(e) => setPortalPwd(e.target.value)}
              placeholder="Enter password for customer"
            />
          </Field>
          <Button
            className="w-full"
            loading={setPortalPwdMutation.isPending}
            disabled={!portalPwd.trim()}
            onClick={() => setPortalPwdMutation.mutate()}
          >
            Save Customer Login Password
          </Button>
        </div>
      </BottomSheet>
    </div>
  );
}
