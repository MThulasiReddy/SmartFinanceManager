import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle,
  Edit3,
  FileDown,
  IndianRupee,
  MessageCircle,
  Pencil,
  RefreshCw,
  SlidersHorizontal,
  Trash2,
} from "lucide-react";

import { Badge, Card, CardContent } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { BottomSheet } from "@/components/ui/BottomSheet";
import { Field, Input, Select, Textarea } from "@/components/ui/Input";
import { RepaymentProgressBar } from "@/components/ui/RepaymentProgressBar";
import { CardSkeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { PaymentFormSheet } from "@/components/shared/PaymentFormSheet";
import { WhatsAppReminderSheet } from "@/components/shared/WhatsAppReminderSheet";
import { useAuth } from "@/hooks/useAuth";
import { extractErrorMessage } from "@/lib/api";
import { addMonthsISO, formatDate, formatDateNumeric, formatINR, getLoanStatusTone, todayISO } from "@/lib/format";
import { loanService } from "@/services/loanService";
import { paymentService } from "@/services/paymentService";
import { saveBlobFile } from "@/services/financeModulesService";

export default function LoanDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { isAdmin, isSuperuser } = useAuth();
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const [payOpen, setPayOpen] = useState(false);
  const [payScheduleItemId, setPayScheduleItemId] = useState("");
  const [waOpen, setWaOpen] = useState(false);
  const [editOpen, setEditOpen] = useState(false);
  const [adjOpen, setAdjOpen] = useState(false);
  const [classifyOpen, setClassifyOpen] = useState(false);
  const [correctPayment, setCorrectPayment] = useState(null);
  const [editPayment, setEditPayment] = useState(null);

  const [editPrincipal, setEditPrincipal] = useState("");
  const [editStartDate, setEditStartDate] = useState("");
  const [editStatus, setEditStatus] = useState("");
  const [editRate, setEditRate] = useState("");
  const [editTotalRepay, setEditTotalRepay] = useState("");
  const [editDueDate, setEditDueDate] = useState("");
  const [editNotes, setEditNotes] = useState("");
  const [editReason, setEditReason] = useState("");

  const [epDate, setEpDate] = useState("");
  const [epAmount, setEpAmount] = useState("");
  const [epMode, setEpMode] = useState("CASH");
  const [epCategory, setEpCategory] = useState("INTEREST");
  const [epMonthsLabel, setEpMonthsLabel] = useState("");
  const [epRef, setEpRef] = useState("");
  const [epNotes, setEpNotes] = useState("");

  const [clsType, setClsType] = useState("INTEREST_BASED");
  const [clsRate, setClsRate] = useState("");
  const [clsTotalRepay, setClsTotalRepay] = useState("");
  const [clsSchedule, setClsSchedule] = useState("WEEKLY");
  const [clsReason, setClsReason] = useState("");

  const [adjAmount, setAdjAmount] = useState("");
  const [adjDate, setAdjDate] = useState(todayISO());
  const [adjNotes, setAdjNotes] = useState("");

  const [corrReason, setCorrReason] = useState("");
  const [corrCreateNew, setCorrCreateNew] = useState(false);
  const [corrTotal, setCorrTotal] = useState("0");
  const [corrCategory, setCorrCategory] = useState("INTEREST");

  const [renewOpen, setRenewOpen] = useState(false);
  const [renewDurationMode, setRenewDurationMode] = useState("6");
  const [renewCustomMonths, setRenewCustomMonths] = useState("3");
  const [renewDate, setRenewDate] = useState(todayISO());
  const [renewMaturity, setRenewMaturity] = useState(addMonthsISO(todayISO(), 6));
  const [renewRate, setRenewRate] = useState("");
  const [renewPendingHandling, setRenewPendingHandling] = useState("CARRY_FORWARD");
  const [renewNotes, setRenewNotes] = useState("");
  const [renewIdempotencyKey, setRenewIdempotencyKey] = useState("");

  const { data, isLoading } = useQuery({
    queryKey: ["loan-details", id],
    queryFn: () => loanService.getDetails(id),
  });

  const invalidateAll = () => {
    queryClient.invalidateQueries({ queryKey: ["loan-details", id] });
    queryClient.invalidateQueries({ queryKey: ["loans"] });
    queryClient.invalidateQueries({ queryKey: ["dashboard"] });
    queryClient.invalidateQueries({ queryKey: ["deadlines"] });
    queryClient.invalidateQueries({ queryKey: ["payments"] });
    queryClient.invalidateQueries({ queryKey: ["transactions"] });
    queryClient.invalidateQueries({ queryKey: ["cashbook"] });
    if (data?.loan?.customer) {
      queryClient.invalidateQueries({ queryKey: ["customer-profile", data.loan.customer] });
    }
  };

  const editMutation = useMutation({
    mutationFn: () =>
      loanService.updateTerms(id, {
        ...(isSuperuser && editPrincipal !== "" ? { principal_amount: editPrincipal } : {}),
        ...(isSuperuser && editStartDate !== "" ? { loan_start_date: editStartDate } : {}),
        ...(isSuperuser && editStatus !== "" ? { status: editStatus } : {}),
        ...(isSuperuser ? { agreement_notes: editNotes } : {}),
        ...(loan?.loan_type === "INTEREST_BASED" && editRate !== ""
          ? {
              interest_rate: editRate,
            }
          : {}),
        ...(loan?.loan_type === "FINANCE" && editTotalRepay !== "" ? { total_repayment_amount: editTotalRepay } : {}),
        ...(editDueDate !== "" ? { due_date: editDueDate } : {}),
        ...(editReason.trim() ? { change_reason: editReason.trim() } : {}),
      }),
    onSuccess: () => {
      invalidateAll();
      showToast("Loan terms updated cleanly.");
      setEditOpen(false);
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  const deleteLoanMutation = useMutation({
    mutationFn: () => loanService.deleteLoan(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["loans"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      queryClient.invalidateQueries({ queryKey: ["deadlines"] });
      queryClient.invalidateQueries({ queryKey: ["payments"] });
      queryClient.invalidateQueries({ queryKey: ["transactions"] });
      queryClient.invalidateQueries({ queryKey: ["cashbook"] });
      queryClient.invalidateQueries({ queryKey: ["customers"] });
      if (data?.loan?.customer) {
        queryClient.invalidateQueries({ queryKey: ["customer-profile", data.loan.customer] });
      }
      showToast(`Loan ${data?.loan?.loan_code || ""} deleted.`);
      navigate("/loans", { replace: true });
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  const editPaymentMutation = useMutation({
    mutationFn: () =>
      paymentService.update(editPayment.id, {
        payment_date: epDate,
        total_amount: epAmount,
        payment_mode: epMode,
        ...(isInterestBased ? { payment_category: epCategory } : {}),
        for_months_label: epMonthsLabel,
        reference_number: epRef,
        notes: epNotes,
      }),
    onSuccess: () => {
      invalidateAll();
      showToast("Payment updated.");
      setEditPayment(null);
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  const deletePaymentMutation = useMutation({
    mutationFn: (paymentId) => paymentService.deletePayment(paymentId),
    onSuccess: () => {
      invalidateAll();
      showToast("Payment deleted.");
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  const classifyMutation = useMutation({
    mutationFn: () =>
      loanService.classifyLoan(id, {
        loan_type: clsType,
        ...(clsType === "INTEREST_BASED"
          ? {
              monthly_interest_amount: ((Number(loan.principal_amount) * Number(clsRate || 0)) / 100).toFixed(2),
            }
          : { total_repayment_amount: clsTotalRepay, repayment_schedule: clsSchedule }),
        reason: clsReason,
      }),
    onSuccess: () => {
      invalidateAll();
      showToast("Legacy loan classified successfully.");
      setClassifyOpen(false);
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  const adjMutation = useMutation({
    mutationFn: () =>
      loanService.addInterestAdjustment({
        loan: id,
        adjustment_date: adjDate,
        amount: adjAmount,
        notes: adjNotes,
      }),
    onSuccess: () => {
      invalidateAll();
      showToast("Interest adjustment recorded.");
      setAdjOpen(false);
      setAdjAmount("");
      setAdjNotes("");
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  const closeMutation = useMutation({
    mutationFn: (force) => loanService.closeLoan(id, { force_waive_remaining: force }),
    onSuccess: () => {
      invalidateAll();
      showToast("Loan completed / closed.");
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  const correctMutation = useMutation({
    mutationFn: () =>
      paymentService.correct(correctPayment.id, {
        reason: corrReason,
        create_corrected_payment: corrCreateNew,
        ...(corrCreateNew
          ? {
              total_amount: Number(corrTotal || 0).toFixed(2),
              payment_category: loan?.loan_type === "FINANCE" ? "INSTALLMENT" : corrCategory,
            }
          : {}),
      }),
    onSuccess: () => {
      invalidateAll();
      queryClient.invalidateQueries({ queryKey: ["payments"] });
      showToast("Payment reversed/corrected cleanly with audit trail.");
      setCorrectPayment(null);
      setCorrReason("");
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  const renewMutation = useMutation({
    mutationFn: () => {
      const extMonths =
        renewDurationMode === "CUSTOM"
          ? renewCustomMonths
            ? Number(renewCustomMonths)
            : null
          : Number(renewDurationMode);
      return loanService.renewLoan(id, {
        renewal_date: renewDate,
        ...(extMonths ? { extension_months: extMonths } : {}),
        new_maturity_date: renewMaturity,
        ...(renewRate !== "" ? { new_interest_rate: renewRate } : {}),
        pending_interest_handling: renewPendingHandling,
        notes: renewNotes,
        idempotency_key: renewIdempotencyKey,
      });
    },
    onSuccess: (res) => {
      invalidateAll();
      showToast(`Loan renewed (#${res.renewal?.renewal_number || 1}) until ${formatDate(res.loan?.due_date)}.`);
      setRenewOpen(false);
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  const markMaturedMutation = useMutation({
    mutationFn: () => loanService.markMatured(id, { reason: "Loan term matured awaiting settlement or renewal." }),
    onSuccess: () => {
      invalidateAll();
      showToast("Loan marked as Matured.");
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  if (isLoading) return <CardSkeleton count={4} />;
  if (!data?.loan) return <p className="text-sm text-red-600">Loan not found.</p>;

  const {
    loan,
    renewals = [],
    agreement_timeline = [],
    payments,
  } = data;

  const openRenewSheet = () => {
    const baseDate = todayISO();
    setRenewDate(baseDate);
    setRenewDurationMode("6");
    setRenewCustomMonths("3");
    setRenewMaturity(addMonthsISO(baseDate, 6));
    setRenewRate(loan.interest_rate ? String(Number(loan.interest_rate)) : "");
    setRenewPendingHandling("CARRY_FORWARD");
    setRenewNotes("");
    setRenewIdempotencyKey(`ren_${loan.id}_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`);
    setRenewOpen(true);
  };
  const fs = loan.financial_summary || {};
  const isClosedOrCancelled = ["CLOSED", "CANCELLED"].includes(loan.status);
  const isFinance = loan.loan_type === "FINANCE";
  const isInterestBased = loan.loan_type === "INTEREST_BASED";

  // Build repayment running balance maps chronologically for display
  let runningCollected = 0;
  let runningPrincipal = Number(fs.original_principal || 0);
  const financeProgressMap = {};
  const principalProgressMap = {};
  const chronological = [...payments].filter((p) => p.status === "CONFIRMED").reverse();
  if (isFinance) {
    const totalAgreed = Number(fs.total_repayment_amount || 0);
    for (const p of chronological) {
      runningCollected += Number(p.total_amount || 0);
      financeProgressMap[p.id] = Math.max(0, totalAgreed - runningCollected);
    }
  } else {
    for (const p of chronological) {
      runningPrincipal = Math.max(0, runningPrincipal - Number(p.principal_component || 0));
      principalProgressMap[p.id] = runningPrincipal;
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-2">
        <Button variant="ghost" size="sm" onClick={() => navigate("/loans")}>
          <ArrowLeft className="h-4 w-4" /> Loans
        </Button>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" onClick={() => setWaOpen(true)}>
            <MessageCircle className="h-4 w-4 text-emerald-600" /> Remind
          </Button>
          {(isSuperuser || (isAdmin && !isClosedOrCancelled)) && (
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                setEditPrincipal(loan.principal_amount ?? "");
                setEditStartDate(loan.loan_start_date ?? "");
                setEditStatus(loan.status ?? "ACTIVE");
                setEditNotes(loan.agreement_notes ?? "");
                setEditRate(loan.interest_rate ?? "");
                setEditTotalRepay(loan.total_repayment_amount ?? "");
                setEditDueDate(loan.due_date ?? "");
                setEditReason("");
                setEditOpen(true);
              }}
            >
              <Edit3 className="h-4 w-4" /> Edit Terms
            </Button>
          )}
          {isSuperuser && (
            <Button
              variant="outline"
              size="sm"
              className="border-red-200 text-red-600 hover:bg-red-50"
              loading={deleteLoanMutation.isPending}
              onClick={() => {
                if (!window.confirm(`Permanently delete loan ${loan.loan_code} and all its payments & ledger history? This cannot be undone.`)) return;
                deleteLoanMutation.mutate();
              }}
            >
              <Trash2 className="h-4 w-4" /> Delete Loan
            </Button>
          )}
        </div>
      </div>

      {/* Flagged Legacy Loan Review Banner */}
      {loan.needs_classification_review && (
        <Card className="border-amber-300 bg-amber-50">
          <CardContent className="p-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="space-y-1">
              <div className="flex items-center gap-2 text-sm font-bold text-amber-900">
                <AlertTriangle className="h-4 w-4 text-amber-700" /> Legacy Loan Arrangement Needs Manual Review
              </div>
              <p className="text-xs text-amber-800">{loan.classification_review_note}</p>
            </div>
            {isAdmin && (
              <Button
                size="sm"
                onClick={() => {
                  const defaultRate =
                    loan.interest_rate
                      ? String(loan.interest_rate)
                      : "3";
                  const defaultTot =
                    loan.fixed_interest_amount && loan.principal_amount
                      ? (Number(loan.principal_amount) + Number(loan.fixed_interest_amount)).toFixed(2)
                      : loan.principal_amount;
                  setClsType(loan.legacy_loan_type === "FIXED_FINANCE" ? "FINANCE" : "INTEREST_BASED");
                  setClsRate(defaultRate);
                  setClsTotalRepay(defaultTot);
                  setClsSchedule(loan.repayment_schedule || "WEEKLY");
                  setClsReason("");
                  setClassifyOpen(true);
                }}
              >
                Classify Loan
              </Button>
            )}
          </CardContent>
        </Card>
      )}

      {/* Loan Summary Header */}
      <Card>
        <CardContent className="p-4 space-y-3">
          <div className="flex items-start justify-between gap-2">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-xl font-extrabold text-slate-900">{loan.loan_code}</h1>
                {(loan.is_renewed || loan.renewal_count > 0) && (
                  <Badge className="border-indigo-200 bg-indigo-50 text-indigo-700">
                    <RefreshCw className="h-3 w-3" /> Renewed ×{loan.renewal_count}
                  </Badge>
                )}
                <Badge className={getLoanStatusTone(loan.status)}>{loan.status_display}</Badge>
              </div>
              <button
                type="button"
                onClick={() => navigate(`/customers/${loan.customer}`)}
                className="mt-1 text-sm font-semibold text-blue-600 hover:underline"
              >
                {loan.customer_name} ({loan.customer_code})
              </button>
              <p className="mt-0.5 text-xs text-slate-500">
                {loan.loan_type_display} • Start {formatDate(loan.loan_start_date)}
                {loan.original_due_date && loan.due_date && loan.original_due_date !== loan.due_date
                  ? ` • Orig Maturity ${formatDate(loan.original_due_date)}`
                  : ""}
                {loan.due_date ? ` • Maturity ${formatDate(loan.due_date)}` : ""}
                {isFinance ? ` • Schedule: ${loan.repayment_schedule}` : ""}
              </p>
            </div>
          </div>

          {isFinance ? (
            <div className="space-y-3">
              <RepaymentProgressBar
                collected={fs.total_collected}
                total={fs.total_repayment_amount}
              />
              <div className="grid grid-cols-2 gap-2.5 rounded-xl bg-slate-50 p-3 text-xs sm:grid-cols-6">
                <div><span className="text-slate-500">Principal Given</span><p className="mt-0.5 text-sm font-bold text-slate-900">{formatINR(fs.original_principal)}</p></div>
                <div><span className="text-slate-500">Agreed Profit</span><p className="mt-0.5 text-sm font-bold text-emerald-600">{formatINR(fs.agreed_interest_amount)}</p></div>
                <div><span className="text-slate-500">Total Repayment</span><p className="mt-0.5 text-sm font-bold text-slate-900">{formatINR(fs.total_repayment_amount)}</p></div>
                <div><span className="text-slate-500">Total Collected</span><p className="mt-0.5 text-sm font-bold text-emerald-700">{formatINR(fs.total_collected)}</p></div>
                <div><span className="text-slate-500">Pending Principal</span><p className="mt-0.5 text-sm font-bold text-blue-700">{formatINR(fs.outstanding_principal)}</p></div>
                <div><span className="text-slate-500">Remaining Payable</span><p className="mt-0.5 text-sm font-extrabold text-orange-600">{formatINR(fs.remaining_payable)}</p></div>
              </div>
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-2.5 rounded-xl bg-slate-50 p-3 text-xs sm:grid-cols-5">
              <div>
                <span className="text-slate-500">Original Principal</span>
                <p className="mt-0.5 text-sm font-bold text-slate-900">{formatINR(fs.original_principal)}</p>
                {Number(fs.principal_repaid || 0) > 0 && (
                  <p className="text-[10px] text-slate-500">Repaid: {formatINR(fs.principal_repaid)}</p>
                )}
              </div>
              <div>
                <span className="text-slate-500">Pending Principal</span>
                <p className="mt-0.5 text-sm font-extrabold text-blue-700">{formatINR(fs.outstanding_principal)}</p>
              </div>
              <div>
                <span className="text-slate-500">
                  Monthly Interest{loan.interest_rate ? ` (${Number(loan.interest_rate)}%)` : ""}
                </span>
                <p className="mt-0.5 text-sm font-bold text-emerald-600">{formatINR(fs.monthly_interest_amount)}</p>
                {Number(fs.principal_repaid || 0) > 0 && Number(fs.original_monthly_interest_amount || 0) > 0 && (
                  <p className="text-[10px] text-slate-500">Orig: {formatINR(fs.original_monthly_interest_amount)}/mo</p>
                )}
              </div>
              <div><span className="text-slate-500">Interest Collected</span><p className="mt-0.5 text-sm font-bold text-emerald-700">{formatINR(fs.interest_received)}</p></div>
              <div className="col-span-2 sm:col-span-1"><span className="text-slate-500">Pending Interest</span><p className="mt-0.5 text-sm font-extrabold text-emerald-600">{formatINR(fs.outstanding_interest)}</p></div>
            </div>
          )}

          {isInterestBased && (loan.status === "MATURED" || loan.status === "DUE_SOON") && isAdmin && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-purple-200 bg-purple-50 p-3 text-xs">
              <div>
                <p className="font-bold text-purple-900">
                  {loan.status === "MATURED"
                    ? "Loan term has reached maturity with pending principal."
                    : `Maturity approaching (${formatDate(loan.due_date)}).`}
                </p>
                <p className="text-purple-700">
                  You can renew/extend the duration under the same Loan ID {loan.loan_code} or collect remaining dues.
                </p>
              </div>
              <Button size="sm" onClick={openRenewSheet}>
                <RefreshCw className="h-3.5 w-3.5" /> Renew / Extend Loan
              </Button>
            </div>
          )}

          {isAdmin && !isClosedOrCancelled && (
            <div className="flex flex-wrap gap-2 pt-1">
              <Button
                variant="success"
                className="flex-1"
                onClick={() => {
                  setPayScheduleItemId("");
                  setPayOpen(true);
                }}
              >
                <IndianRupee className="h-4 w-4" /> Record Payment
              </Button>
              {isInterestBased && (
                <Button variant="outline" onClick={openRenewSheet}>
                  <RefreshCw className="h-4 w-4 text-blue-600" /> Renew / Extend Loan
                </Button>
              )}
              {isInterestBased && loan.due_date && loan.status !== "MATURED" && Number(fs.outstanding_principal || 0) > 0 && (
                <Button variant="outline" onClick={() => markMaturedMutation.mutate()} loading={markMaturedMutation.isPending}>
                  Mark Matured
                </Button>
              )}
              {isInterestBased && (
                <Button variant="outline" onClick={() => setAdjOpen(true)}>
                  <SlidersHorizontal className="h-4 w-4" /> Adjust Interest
                </Button>
              )}
              <Button
                variant="outline"
                onClick={() => {
                  const hasBal = Number(fs.remaining_payable || 0) > 0;
                  if (hasBal && !window.confirm("Balance still remains. Mark loan as Completed/Closed and waive remaining balance?")) return;
                  closeMutation.mutate(hasBal);
                }}
              >
                <CheckCircle className="h-4 w-4" /> {isFinance ? "Complete Loan" : "Close Loan"}
              </Button>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Loan Statement Table (Running Balance Ledger Format) */}
      <div className="space-y-2">
        <h2 className="text-sm font-bold text-slate-800">Loan Ledger Table</h2>
        <Card>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50 text-slate-600">
                  <th className="border-r border-slate-200 px-3 py-2.5 text-left font-bold">Date</th>
                  <th className="border-r border-slate-200 px-3 py-2.5 text-right font-bold">
                    {isFinance ? "Finance" : "Paid (Int. / Prin.)"}
                  </th>
                  <th className="border-r border-slate-200 px-3 py-2.5 text-right font-bold">
                    {isFinance ? "Total" : "Pending Principal"}
                  </th>
                  <th className="px-2.5 py-2.5 text-right font-bold">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 tabular-nums">
                <tr>
                  <td className="border-r border-slate-200 px-3 py-2.5 font-medium text-slate-900">
                    {formatDateNumeric(loan.loan_start_date)}
                  </td>
                  <td className="border-r border-slate-200 px-3 py-2.5 text-right text-slate-400">
                    {isFinance ? "" : "Disbursed"}
                  </td>
                  <td className="border-r border-slate-200 px-3 py-2.5 text-right font-extrabold text-slate-900">
                    {formatINR(isFinance ? fs.total_repayment_amount : fs.original_principal, false)}
                  </td>
                  <td className="px-2.5 py-2.5 text-right text-slate-400">-</td>
                </tr>
                {chronological.map((p) => {
                  const isPrin = Number(p.principal_component || 0) > 0;
                  const remBal = isFinance ? financeProgressMap[p.id] : principalProgressMap[p.id];
                  return (
                    <tr key={`row-${p.id}`} className="hover:bg-slate-50/70">
                      <td className="border-r border-slate-200 px-3 py-2.5 text-slate-800 whitespace-nowrap">
                        {formatDateNumeric(p.payment_date)}
                      </td>
                      <td className="border-r border-slate-200 px-3 py-2.5 text-right whitespace-nowrap">
                        <span className="font-bold text-emerald-600">
                          {formatINR(p.total_amount, false)}
                        </span>
                        {!isFinance && (
                          <span className="ml-1.5 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-600">
                            {isPrin ? "Principal" : p.for_months_label ? `Int: ${p.for_months_label}` : "Interest"}
                          </span>
                        )}
                      </td>
                      <td className="border-r border-slate-200 px-3 py-2.5 text-right font-bold text-slate-900 whitespace-nowrap">
                        {formatINR(remBal, false)}
                      </td>
                      <td className="px-2 py-1.5 text-right whitespace-nowrap">
                        <div className="inline-flex items-center justify-end gap-1">
                          <button
                            type="button"
                            title="Download Receipt PDF"
                            onClick={async () => {
                              const blob = await paymentService.downloadReceiptPdf(p.id);
                              saveBlobFile(blob, `${p.latest_receipt?.receipt_number || p.payment_reference}.pdf`);
                            }}
                            className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-1.5 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-50"
                          >
                            <FileDown className="h-3 w-3" /> Receipt
                          </button>
                          {isAdmin && p.status === "CONFIRMED" && (
                            <button
                              type="button"
                              onClick={() => {
                                setCorrectPayment(p);
                                setCorrTotal(p.total_amount);
                                setCorrCategory(Number(p.interest_component) > 0 ? "INTEREST" : "PRINCIPAL");
                                setCorrCreateNew(false);
                                setCorrReason("");
                              }}
                              className="rounded px-1.5 py-1 text-[11px] font-semibold text-slate-500 hover:bg-slate-100 hover:text-slate-800"
                            >
                              Correct
                            </button>
                          )}
                          {isSuperuser && (
                            <>
                              <button
                                type="button"
                                title="Edit Payment"
                                onClick={() => {
                                  setEditPayment(p);
                                  setEpDate(p.payment_date || todayISO());
                                  setEpAmount(p.total_amount || "");
                                  setEpMode(p.payment_mode || "CASH");
                                  setEpCategory(p.payment_category || "INTEREST");
                                  setEpMonthsLabel(p.for_months_label || "");
                                  setEpRef(p.reference_number || "");
                                  setEpNotes(p.notes || "");
                                }}
                                className="inline-flex items-center rounded border border-slate-200 bg-white p-1 text-slate-600 hover:bg-slate-100"
                              >
                                <Pencil className="h-3 w-3" />
                              </button>
                              <button
                                type="button"
                                title="Delete Payment"
                                onClick={() => {
                                  if (!window.confirm(`Permanently delete payment ${p.payment_reference} (₹${p.total_amount})?`)) return;
                                  deletePaymentMutation.mutate(p.id);
                                }}
                                className="inline-flex items-center rounded border border-red-200 bg-white p-1 text-red-600 hover:bg-red-50"
                              >
                                <Trash2 className="h-3 w-3" />
                              </button>
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </CardContent>
        </Card>
      </div>

      {/* Agreement & Renewal History Table */}
      {isInterestBased && agreement_timeline.length > 0 && (
        <div className="space-y-2">
          <h2 className="text-sm font-bold text-slate-800">
            Agreement &amp; Renewal History ({renewals.length} Renewal{renewals.length === 1 ? "" : "s"})
          </h2>
          <Card>
            <CardContent className="p-0 overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 bg-slate-50 text-slate-500">
                  <tr>
                    <th className="px-3 py-2.5 font-semibold">Agreement</th>
                    <th className="px-3 py-2.5 font-semibold">Period</th>
                    <th className="px-3 py-2.5 font-semibold">Duration</th>
                    <th className="px-3 py-2.5 font-semibold text-right">Monthly Int.</th>
                    <th className="px-3 py-2.5 font-semibold text-right">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {agreement_timeline.map((row, idx) => (
                    <tr key={idx}>
                      <td className="px-3 py-2.5 font-bold text-slate-900">{row.agreement}</td>
                      <td className="px-3 py-2.5 text-slate-600">{row.period}</td>
                      <td className="px-3 py-2.5 text-slate-700">{row.duration}</td>
                      <td className="px-3 py-2.5 text-right font-bold text-emerald-600">
                        {formatINR(row.monthly_interest)}
                        {row.interest_rate ? <span className="ml-1 text-[10px] text-slate-400">({Number(row.interest_rate)}%)</span> : null}
                      </td>
                      <td className="px-3 py-2.5 text-right">
                        <Badge className={getLoanStatusTone(row.status === "Expired" ? "CANCELLED" : row.status.toUpperCase().replace(" ", "_"))}>
                          {row.status}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </CardContent>
          </Card>

          {renewals.length > 0 && (
            <div className="space-y-2">
              {renewals.map((r) => (
                <Card key={r.id}>
                  <CardContent className="p-3 text-xs space-y-1">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <p className="font-bold text-slate-900">
                        Renewal #{r.renewal_number} • {r.extension_duration_label} ({formatDate(r.renewal_date)} → {formatDate(r.new_maturity_date)})
                      </p>
                      <span className="text-[11px] text-slate-500">By {r.created_by_username}</span>
                    </div>
                    <p className="text-slate-600">
                      Principal Carried Forward: <strong>{formatINR(r.principal_outstanding_at_renewal)}</strong> • Rate:{" "}
                      {r.previous_interest_rate ? `${Number(r.previous_interest_rate)}%` : "-"} →{" "}
                      {r.new_interest_rate ? `${Number(r.new_interest_rate)}%` : "-"} (
                      <span className="font-semibold text-emerald-600">{formatINR(r.new_monthly_interest_amount)}/mo</span>)
                      {Number(r.pending_interest_at_renewal || 0) > 0 && (
                        <> • Pending Int. at Renewal: <span className="font-semibold text-emerald-600">{formatINR(r.pending_interest_at_renewal)}</span> ({r.pending_interest_handling === "CARRY_FORWARD" ? "Carried separately" : "To settle separately"})</>
                      )}
                    </p>
                    {r.previous_maturity_date && (
                      <p className="text-[11px] text-slate-500">Previous Maturity: {formatDate(r.previous_maturity_date)}</p>
                    )}
                    {r.notes && <p className="text-slate-600 italic">“{r.notes}”</p>}
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </div>
      )}

      <PaymentFormSheet
        open={payOpen}
        onOpenChange={(o) => {
          setPayOpen(o);
          if (!o) setPayScheduleItemId("");
        }}
        defaultCustomerId={loan.customer}
        defaultLoanId={loan.id}
        defaultScheduleItemId={payScheduleItemId}
      />
      <WhatsAppReminderSheet open={waOpen} onOpenChange={setWaOpen} customerId={loan.customer} loanId={loan.id} defaultTemplate={loan.status === "OVERDUE" ? "OVERDUE_ALERT" : "UPCOMING_DUE"} />

      {/* Edit Terms BottomSheet */}
      <BottomSheet open={editOpen} onOpenChange={setEditOpen} title="Update Loan Terms" subtitle={isSuperuser ? "Full superuser edit mode" : "Past interest records remain locked and unchanged"}>
        <div className="space-y-4">
          {isSuperuser && (
            <>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <Field label="Principal Amount (₹)">
                  <Input prefix="₹" type="number" step="0.01" inputMode="decimal" value={editPrincipal} onChange={(e) => setEditPrincipal(e.target.value)} />
                </Field>
                <Field label="Start Date">
                  <Input type="date" value={editStartDate} onChange={(e) => setEditStartDate(e.target.value)} />
                </Field>
              </div>
              <Field label="Loan Status">
                <Select value={editStatus} onChange={(e) => setEditStatus(e.target.value)}>
                  <option value="ACTIVE">Active</option>
                  <option value="PARTIALLY_REPAID">Partially Repaid</option>
                  <option value="DUE_SOON">Due Soon</option>
                  <option value="MATURED">Matured</option>
                  <option value="RENEWED">Renewed</option>
                  <option value="OVERDUE">Overdue</option>
                  <option value="CLOSED">{isFinance ? "Completed" : "Closed"}</option>
                  <option value="CANCELLED">Cancelled</option>
                </Select>
              </Field>
            </>
          )}
          {isInterestBased && (
            <Field
              label="Custom Interest % (Per Month)"
              hint={`Current Monthly Interest (on ${formatINR(fs.outstanding_principal)} pending): ${formatINR((((Number(editPrincipal || fs.outstanding_principal || 0)) * Number(editRate || 0)) / 100).toFixed(2))}`}
            >
              <Input type="number" step="0.01" inputMode="decimal" value={editRate} onChange={(e) => setEditRate(e.target.value)} />
            </Field>
          )}
          {isFinance && (
            <Field label="Total Repayment Amount (₹)">
              <Input prefix="₹" type="number" step="0.01" inputMode="decimal" value={editTotalRepay} onChange={(e) => setEditTotalRepay(e.target.value)} />
            </Field>
          )}
          <Field label="Due Date">
            <Input type="date" value={editDueDate} onChange={(e) => setEditDueDate(e.target.value)} />
          </Field>
          {isSuperuser && (
            <Field label="Agreement Notes">
              <Textarea value={editNotes} onChange={(e) => setEditNotes(e.target.value)} placeholder="Agreement notes..." />
            </Field>
          )}
          <Field label={isSuperuser ? "Reason for Change (Optional)" : "Reason for Change"} required={!isSuperuser}>
            <Textarea value={editReason} onChange={(e) => setEditReason(e.target.value)} placeholder="Explain modification..." />
          </Field>
          <Button className="w-full" disabled={!isSuperuser && !editReason.trim()} loading={editMutation.isPending} onClick={() => editMutation.mutate()}>
            Save Updated Terms
          </Button>
        </div>
      </BottomSheet>

      {/* Edit Payment BottomSheet (Superuser) */}
      <BottomSheet
        open={Boolean(editPayment)}
        onOpenChange={(o) => !o && setEditPayment(null)}
        title={`Edit Payment (${editPayment?.payment_reference || ""})`}
      >
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <Field label="Amount (₹)" required>
              <Input prefix="₹" type="number" step="0.01" inputMode="decimal" value={epAmount} onChange={(e) => setEpAmount(e.target.value)} />
            </Field>
            <Field label="Payment Date" required>
              <Input type="date" value={epDate} onChange={(e) => setEpDate(e.target.value)} />
            </Field>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label="Payment Mode">
              <Select value={epMode} onChange={(e) => setEpMode(e.target.value)}>
                <option value="CASH">Cash</option>
                <option value="UPI">UPI</option>
                <option value="BANK_TRANSFER">Bank Transfer</option>
                <option value="CHEQUE">Cheque</option>
                <option value="OTHER">Other</option>
              </Select>
            </Field>
            {isInterestBased && (
              <Field label="Category">
                <Select value={epCategory} onChange={(e) => setEpCategory(e.target.value)}>
                  <option value="INTEREST">Interest Payment</option>
                  <option value="PRINCIPAL">Principal Repayment</option>
                </Select>
              </Field>
            )}
          </div>
          {isInterestBased && (
            <Field label="For Month Label">
              <Input value={epMonthsLabel} onChange={(e) => setEpMonthsLabel(e.target.value)} placeholder="e.g. Jan 2027" />
            </Field>
          )}
          <Field label="Reference / UTR">
            <Input value={epRef} onChange={(e) => setEpRef(e.target.value)} />
          </Field>
          <Field label="Notes">
            <Textarea value={epNotes} onChange={(e) => setEpNotes(e.target.value)} />
          </Field>
          <Button className="w-full" disabled={!epAmount || !epDate} loading={editPaymentMutation.isPending} onClick={() => editPaymentMutation.mutate()}>
            Save Payment Changes
          </Button>
        </div>
      </BottomSheet>

      {/* Legacy Classification BottomSheet */}
      <BottomSheet open={classifyOpen} onOpenChange={setClassifyOpen} title="Classify Legacy Loan" subtitle={`Original arrangement: ${loan.legacy_loan_type || loan.loan_type}`}>
        <div className="space-y-4">
          <Field label="Select Loan Type" required>
            <Select value={clsType} onChange={(e) => setClsType(e.target.value)}>
              <option value="INTEREST_BASED">Interest-Based Loan</option>
              <option value="FINANCE">Finance Loan (Fixed Total Repayment)</option>
            </Select>
          </Field>
          {clsType === "INTEREST_BASED" ? (
            <Field
              label="Custom Interest % (Per Month)"
              required
              hint={`Auto Monthly Interest: ${formatINR(((Number(loan.principal_amount || 0) * Number(clsRate || 0)) / 100).toFixed(2))}`}
            >
              <Input type="number" step="0.01" inputMode="decimal" value={clsRate} onChange={(e) => setClsRate(e.target.value)} placeholder="e.g. 3" />
            </Field>
          ) : (
            <>
              <Field label="Total Fixed Repayment Amount (₹)" required>
                <Input prefix="₹" type="number" step="0.01" inputMode="decimal" value={clsTotalRepay} onChange={(e) => setClsTotalRepay(e.target.value)} placeholder="e.g. 2200" />
              </Field>
              <Field label="Repayment Schedule">
                <Select value={clsSchedule} onChange={(e) => setClsSchedule(e.target.value)}>
                  <option value="DAILY">Daily</option>
                  <option value="WEEKLY">Weekly</option>
                  <option value="MONTHLY">Monthly</option>
                  <option value="CUSTOM">Custom</option>
                </Select>
              </Field>
            </>
          )}
          <Field label="Review Note">
            <Input value={clsReason} onChange={(e) => setClsReason(e.target.value)} placeholder="Optional confirmation note" />
          </Field>
          <Button className="w-full" loading={classifyMutation.isPending} onClick={() => classifyMutation.mutate()}>
            Confirm Classification
          </Button>
        </div>
      </BottomSheet>

      {/* Interest Adjustment BottomSheet */}
      <BottomSheet open={adjOpen} onOpenChange={setAdjOpen} title="Add Interest Adjustment">
        <div className="space-y-4">
          <Field label="Adjustment Amount (₹, negative to waive)" required>
            <Input prefix="₹" type="number" step="0.01" inputMode="decimal" value={adjAmount} onChange={(e) => setAdjAmount(e.target.value)} />
          </Field>
          <Field label="Adjustment Date" required>
            <Input type="date" value={adjDate} onChange={(e) => setAdjDate(e.target.value)} />
          </Field>
          <Field label="Reason" required>
            <Textarea value={adjNotes} onChange={(e) => setAdjNotes(e.target.value)} placeholder="Waiver or special interest adjustment reason..." />
          </Field>
          <Button className="w-full" disabled={!adjAmount || !adjNotes.trim()} loading={adjMutation.isPending} onClick={() => adjMutation.mutate()}>
            Save Adjustment
          </Button>
        </div>
      </BottomSheet>

      {/* Renew / Extend Interest-Based Loan Sheet */}
      <BottomSheet
        open={renewOpen}
        onOpenChange={setRenewOpen}
        title="Renew / Extend Loan"
        subtitle={`Retains Loan ID ${loan.loan_code} & complete transaction history`}
      >
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-2.5 rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs">
            <div>
              <span className="text-slate-500">Pending Principal (Read-Only)</span>
              <p className="mt-0.5 text-sm font-extrabold text-blue-700">{formatINR(fs.outstanding_principal)}</p>
            </div>
            <div>
              <span className="text-slate-500">Original Interest Rate</span>
              <p className="mt-0.5 text-sm font-bold text-slate-900">
                {loan.interest_rate ? `${Number(loan.interest_rate)}% / month` : formatINR(fs.original_monthly_interest_amount)}
              </p>
            </div>
            <div>
              <span className="text-slate-500">Current Pending Interest</span>
              <p className="mt-0.5 text-sm font-bold text-emerald-600">{formatINR(fs.outstanding_interest)}</p>
            </div>
            <div>
              <span className="text-slate-500">Previous Maturity Date</span>
              <p className="mt-0.5 text-sm font-semibold text-slate-800">{loan.due_date ? formatDate(loan.due_date) : "Open"}</p>
            </div>
          </div>

          <div className="space-y-1.5">
            <label className="block text-xs font-semibold uppercase tracking-wide text-slate-600">
              Extension Duration <span className="text-red-600">*</span>
            </label>
            <div className="grid grid-cols-3 gap-2">
              {[
                { key: "6", label: "6 Months" },
                { key: "12", label: "12 Months" },
                { key: "CUSTOM", label: "Custom" },
              ].map((opt) => (
                <button
                  key={opt.key}
                  type="button"
                  onClick={() => {
                    setRenewDurationMode(opt.key);
                    const m = opt.key === "CUSTOM" ? Number(renewCustomMonths || 0) : Number(opt.key);
                    if (m > 0 && renewDate) {
                      setRenewMaturity(addMonthsISO(renewDate, m));
                    }
                  }}
                  className={`rounded-xl border px-3 py-2.5 text-xs font-bold transition-colors ${
                    renewDurationMode === opt.key
                      ? "border-blue-600 bg-blue-50 text-blue-700 ring-1 ring-blue-600"
                      : "border-slate-200 bg-white text-slate-700"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          {renewDurationMode === "CUSTOM" && (
            <Field label="Custom Extension Months (Optional if setting date directly)">
              <Input
                type="number"
                min="1"
                value={renewCustomMonths}
                onChange={(e) => {
                  const val = e.target.value;
                  setRenewCustomMonths(val);
                  if (Number(val) > 0 && renewDate) {
                    setRenewMaturity(addMonthsISO(renewDate, Number(val)));
                  }
                }}
              />
            </Field>
          )}

          <div className="grid grid-cols-2 gap-3">
            <Field label="Renewal Date" required>
              <Input
                type="date"
                value={renewDate}
                onChange={(e) => {
                  const d = e.target.value;
                  setRenewDate(d);
                  const m = renewDurationMode === "CUSTOM" ? Number(renewCustomMonths || 0) : Number(renewDurationMode);
                  if (m > 0 && d) setRenewMaturity(addMonthsISO(d, m));
                }}
              />
            </Field>
            <Field label="New Maturity Date" required>
              <Input type="date" value={renewMaturity} onChange={(e) => setRenewMaturity(e.target.value)} />
            </Field>
          </div>

          <Field
            label="New Interest Rate (% Per Month)"
            hint="Defaults to original rate. Only change if lender explicitly agrees."
          >
            <Input
              type="number"
              step="0.01"
              inputMode="decimal"
              value={renewRate}
              onChange={(e) => setRenewRate(e.target.value)}
            />
          </Field>

          {Number(fs.outstanding_interest || 0) > 0 && (
            <Field
              label="Outstanding Interest Handling"
              hint="Unpaid interest is NEVER added to principal."
            >
              <Select value={renewPendingHandling} onChange={(e) => setRenewPendingHandling(e.target.value)}>
                <option value="CARRY_FORWARD">Carry Forward Separately (Collect Separately)</option>
                <option value="SETTLED_SEPARATELY">Borrower Settling Separately</option>
              </Select>
            </Field>
          )}

          {/* Agreement Comparison Preview */}
          {(() => {
            const effRate = renewRate !== "" ? Number(renewRate) : Number(loan.interest_rate || 0);
            const projMonthly = (Number(fs.outstanding_principal || 0) * effRate) / 100;
            return (
              <div className="rounded-xl border border-blue-200 bg-blue-50/60 p-3 text-xs space-y-1.5">
                <p className="font-bold uppercase tracking-wide text-blue-800">Renewal Summary (Existing → Proposed)</p>
                <div className="flex justify-between">
                  <span className="text-slate-600">Principal Carried Forward:</span>
                  <strong className="text-slate-900">{formatINR(fs.outstanding_principal)}</strong>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-600">Monthly Interest:</span>
                  <strong className="text-emerald-600">
                    {formatINR(fs.monthly_interest_amount)} → {formatINR(projMonthly)} ({effRate}%)
                  </strong>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-600">Maturity Date:</span>
                  <strong className="text-slate-900">
                    {loan.due_date ? formatDate(loan.due_date) : "Open"} → {formatDate(renewMaturity)}
                  </strong>
                </div>
              </div>
            );
          })()}

          <Field label="Agreement Notes / Remarks">
            <Textarea
              value={renewNotes}
              onChange={(e) => setRenewNotes(e.target.value)}
              placeholder="Extension terms agreed with customer..."
            />
          </Field>

          <div className="flex gap-2.5 pt-1">
            <Button variant="outline" className="flex-1" onClick={() => setRenewOpen(false)}>
              Cancel
            </Button>
            <Button
              className="flex-1"
              disabled={!renewDate || !renewMaturity || Number(fs.outstanding_principal || 0) <= 0}
              loading={renewMutation.isPending}
              onClick={() => renewMutation.mutate()}
            >
              Confirm Renewal
            </Button>
          </div>
        </div>
      </BottomSheet>

      {/* Payment Reversal / Correction Sheet */}
      <BottomSheet open={Boolean(correctPayment)} onOpenChange={(o) => !o && setCorrectPayment(null)} title="Reverse / Correct Payment" subtitle="Original payment and receipt remain preserved in audit history">
        <div className="space-y-4">
          <Field label="Reason for Reversal / Correction" required>
            <Textarea value={corrReason} onChange={(e) => setCorrReason(e.target.value)} placeholder="Why is this payment being corrected?" />
          </Field>
          <label className="flex items-center gap-2 text-sm text-slate-700">
            <input type="checkbox" checked={corrCreateNew} onChange={(e) => setCorrCreateNew(e.target.checked)} />
            Record corrected replacement amount immediately
          </label>
          {corrCreateNew && (
            <div className="space-y-3">
              {isInterestBased && (
                <Field label="Payment Category">
                  <Select value={corrCategory} onChange={(e) => setCorrCategory(e.target.value)}>
                    <option value="INTEREST">Interest Payment</option>
                    <option value="PRINCIPAL">Principal Repayment</option>
                  </Select>
                </Field>
              )}
              <Field label="Corrected Amount (₹)">
                <Input prefix="₹" type="number" step="0.01" value={corrTotal} onChange={(e) => setCorrTotal(e.target.value)} />
              </Field>
            </div>
          )}
          <Button variant="danger" className="w-full" disabled={!corrReason.trim()} loading={correctMutation.isPending} onClick={() => correctMutation.mutate()}>
            {corrCreateNew ? "Reverse & Record Correction" : "Reverse Payment"}
          </Button>
        </div>
      </BottomSheet>
    </div>
  );
}
