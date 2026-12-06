import React, { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, Check, CheckCircle2, FileDown, SkipForward } from "lucide-react";

import { BottomSheet } from "@/components/ui/BottomSheet";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select, Textarea } from "@/components/ui/Input";
import { useToast } from "@/components/ui/Toast";
import { extractErrorMessage } from "@/lib/api";
import { formatINR, todayISO } from "@/lib/format";
import { customerService } from "@/services/customerService";
import { loanService } from "@/services/loanService";
import { paymentService } from "@/services/paymentService";
import { saveBlobFile } from "@/services/financeModulesService";

const paymentSchema = z.object({
  customer: z.string().min(1, "Select customer"),
  loan: z.string().min(1, "Choose which loan receives this payment"),
  payment_date: z.string().min(1, "Payment date is required"),
  payment_category: z.enum(["INTEREST", "PRINCIPAL", "INSTALLMENT"]).default("INTEREST"),
  total_amount: z.string().refine((v) => Number(v) > 0, "Amount must be greater than zero"),
  principal_component: z.string().optional(),
  interest_component: z.string().optional(),
  payment_mode: z.enum(["CASH", "UPI", "BANK_TRANSFER", "CHEQUE", "OTHER"]),
  reference_number: z.string().optional(),
  notes: z.string().optional(),
});

export function PaymentFormSheet({
  open,
  onOpenChange,
  defaultCustomerId = "",
  defaultLoanId = "",
  defaultScheduleItemId = "",
  onSuccess,
}) {
  const { showToast } = useToast();
  const queryClient = useQueryClient();
  const [idempotencyKey, setIdempotencyKey] = useState("");
  const [recordedPayment, setRecordedPayment] = useState(null);
  const [selectedScheduleIds, setSelectedScheduleIds] = useState([]);
  const [showAllMonths, setShowAllMonths] = useState(false);

  const { data: customersRes } = useQuery({
    queryKey: ["customers", "select-all"],
    queryFn: () => customerService.list({ page_size: 200 }),
    enabled: open,
  });

  const {
    register,
    handleSubmit,
    watch,
    setValue,
    reset,
    formState: { errors },
  } = useForm({
    resolver: zodResolver(paymentSchema),
    defaultValues: {
      customer: defaultCustomerId || "",
      loan: defaultLoanId || "",
      payment_date: todayISO(),
      payment_category: "INTEREST",
      total_amount: "",
      principal_component: "0",
      interest_component: "0",
      payment_mode: "CASH",
      reference_number: "",
      notes: "",
    },
  });

  useEffect(() => {
    if (open) {
      setIdempotencyKey(`pay_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`);
      setRecordedPayment(null);
      setSelectedScheduleIds(defaultScheduleItemId ? [defaultScheduleItemId] : []);
      setShowAllMonths(false);
      reset({
        customer: defaultCustomerId || "",
        loan: defaultLoanId || "",
        payment_date: todayISO(),
        payment_category: "INTEREST",
        total_amount: "",
        principal_component: "0",
        interest_component: "0",
        payment_mode: "CASH",
        reference_number: "",
        notes: "",
      });
    }
  }, [open, defaultCustomerId, defaultLoanId, defaultScheduleItemId, reset]);

  const selectedCustomer = watch("customer");
  const selectedLoanId = watch("loan");
  const paymentCategory = watch("payment_category");
  const totalAmt = watch("total_amount");

  const { data: loansRes } = useQuery({
    queryKey: ["loans", "by-customer", selectedCustomer],
    queryFn: () => loanService.list({ customer: selectedCustomer, page_size: 100 }),
    enabled: open && Boolean(selectedCustomer),
  });

  const customerLoans = (loansRes?.results || []).filter((l) => !["CLOSED", "CANCELLED"].includes(l.status));
  const selectedLoan =
    customerLoans.find((l) => l.id === selectedLoanId) ||
    (loansRes?.results || []).find((l) => l.id === selectedLoanId);

  const isInterestBased = selectedLoan?.loan_type === "INTEREST_BASED";
  const isFinance = selectedLoan?.loan_type === "FINANCE";
  const isLegacy = selectedLoan && !isInterestBased && !isFinance;

  const { data: loanDetailsRes } = useQuery({
    queryKey: ["loan-details", selectedLoanId],
    queryFn: () => loanService.getDetails(selectedLoanId),
    enabled: open && Boolean(selectedLoanId) && Boolean(isInterestBased),
  });

  const unpaidInterestMonths = (loanDetailsRes?.schedule_items || []).filter(
    (item) =>
      !["PAID", "WAIVED"].includes(item.status) &&
      Number(item.remaining_amount || 0) > 0 &&
      Number(item.expected_interest || 0) > 0
  );

  useEffect(() => {
    if (!open || !isInterestBased) return;
    if (defaultScheduleItemId) {
      const target = unpaidInterestMonths.find((it) => it.id === defaultScheduleItemId);
      if (target) {
        setSelectedScheduleIds([target.id]);
        if (paymentCategory === "INTEREST") {
          setValue("total_amount", Number(target.remaining_amount || 0).toFixed(2));
        }
        return;
      }
    }
    if (unpaidInterestMonths.length > 0) {
      setSelectedScheduleIds((prev) => {
        const validPrev = prev.filter((id) => unpaidInterestMonths.some((it) => it.id === id));
        if (validPrev.length > 0) return validPrev;
        const firstActive = unpaidInterestMonths.find((it) => !it.is_skipped && it.status !== "SKIPPED") || unpaidInterestMonths[0];
        if (firstActive && paymentCategory === "INTEREST") {
          setValue("total_amount", Number(firstActive.remaining_amount || 0).toFixed(2));
        }
        return firstActive ? [firstActive.id] : [];
      });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, selectedLoanId, isInterestBased, loanDetailsRes?.loan?.id, unpaidInterestMonths.length]);

  const toggleScheduleMonth = (itemId) => {
    setSelectedScheduleIds((prev) => {
      const next = prev.includes(itemId) ? prev.filter((x) => x !== itemId) : [...prev, itemId];
      const totalSelected = unpaidInterestMonths
        .filter((it) => next.includes(it.id))
        .reduce((acc, it) => acc + Number(it.remaining_amount || 0), 0);
      if (totalSelected > 0) {
        setValue("total_amount", totalSelected.toFixed(2));
      } else {
        setValue("total_amount", "");
      }
      return next;
    });
  };

  const skipMonthMutation = useMutation({
    mutationFn: ({ schedule_item_id, skip }) =>
      loanService.skipScheduleItem(selectedLoanId, {
        schedule_item_id,
        skip,
        reason: skip ? "Skipped to pay with next month" : "",
      }),
    onSuccess: (res, vars) => {
      queryClient.invalidateQueries({ queryKey: ["loan-details", selectedLoanId] });
      queryClient.invalidateQueries({ queryKey: ["loans"] });
      queryClient.invalidateQueries({ queryKey: ["deadlines"] });
      if (selectedCustomer) {
        queryClient.invalidateQueries({ queryKey: ["customer-profile", selectedCustomer] });
      }
      if (vars.skip) {
        const remainingPool = unpaidInterestMonths.filter(
          (it) => it.id !== vars.schedule_item_id && !it.is_skipped && it.status !== "SKIPPED"
        );
        const nextMonth = remainingPool[0];
        if (nextMonth) {
          setSelectedScheduleIds([nextMonth.id]);
          setValue("total_amount", Number(nextMonth.remaining_amount || 0).toFixed(2));
        } else {
          setSelectedScheduleIds((prev) => prev.filter((x) => x !== vars.schedule_item_id));
        }
        showToast(`${res.schedule_item?.month_label || "Month"} skipped — pay next month or both together later.`);
      } else {
        showToast(`${res.schedule_item?.month_label || "Month"} restored to active dues.`);
      }
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  useEffect(() => {
    if (!selectedLoan) return;
    if (selectedLoan.loan_type === "FINANCE") {
      setValue("payment_category", "INSTALLMENT");
      if (selectedLoan.agreed_repayment_amount && !totalAmt) {
        const rem = Number(selectedLoan.financial_summary?.remaining_payable || 0);
        const sug = Math.min(rem, Number(selectedLoan.agreed_repayment_amount));
        if (sug > 0) setValue("total_amount", sug.toFixed(2));
      }
    } else if (selectedLoan.loan_type === "INTEREST_BASED") {
      if (paymentCategory === "INSTALLMENT") {
        setValue("payment_category", "INTEREST");
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedLoanId, selectedLoan?.loan_type]);

  const fs = selectedLoan?.financial_summary || {};
  const financeOverpayment = isFinance && Number(totalAmt || 0) > Number(fs.remaining_payable || 0);
  const principalOverpayment =
    isInterestBased &&
    paymentCategory === "PRINCIPAL" &&
    Number(totalAmt || 0) > Number(fs.outstanding_principal || 0);

  const mutation = useMutation({
    mutationFn: (v) => {
      if (isFinance) {
        return paymentService.create({
          customer: v.customer,
          loan: v.loan,
          payment_date: v.payment_date,
          payment_category: "INSTALLMENT",
          total_amount: v.total_amount,
          payment_mode: v.payment_mode,
          reference_number: v.reference_number || "",
          notes: v.notes || "",
          idempotency_key: idempotencyKey,
        });
      }
      if (isInterestBased) {
        const chosenMonths = unpaidInterestMonths.filter((it) => selectedScheduleIds.includes(it.id));
        const monthsLabel =
          v.payment_category === "INTEREST"
            ? chosenMonths.map((it) => it.month_label).filter(Boolean).join(", ")
            : "";
        return paymentService.create({
          customer: v.customer,
          loan: v.loan,
          payment_date: v.payment_date,
          payment_category: v.payment_category,
          total_amount: v.total_amount,
          principal_component: v.payment_category === "PRINCIPAL" ? v.total_amount : "0",
          interest_component: v.payment_category === "INTEREST" ? v.total_amount : "0",
          other_charges_component: "0",
          target_schedule_items: v.payment_category === "INTEREST" ? chosenMonths.map((it) => it.id) : [],
          for_months_label: monthsLabel,
          payment_mode: v.payment_mode,
          reference_number: v.reference_number || "",
          notes: v.notes || "",
          idempotency_key: idempotencyKey,
        });
      }
      // Legacy unreviewed fallback
      const p = Number(v.principal_component || 0);
      const i = Number(v.interest_component || 0);
      return paymentService.create({
        customer: v.customer,
        loan: v.loan,
        payment_date: v.payment_date,
        total_amount: (p + i > 0 ? p + i : Number(v.total_amount || 0)).toFixed(2),
        principal_component: v.principal_component || "0",
        interest_component: v.interest_component || "0",
        other_charges_component: "0",
        payment_mode: v.payment_mode,
        reference_number: v.reference_number || "",
        notes: v.notes || "",
        idempotency_key: idempotencyKey,
      });
    },
    onSuccess: (payment) => {
      queryClient.invalidateQueries({ queryKey: ["payments"] });
      queryClient.invalidateQueries({ queryKey: ["loans"] });
      queryClient.invalidateQueries({ queryKey: ["loan-details", payment.loan] });
      queryClient.invalidateQueries({ queryKey: ["customers"] });
      queryClient.invalidateQueries({ queryKey: ["customer-profile", payment.customer] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      queryClient.invalidateQueries({ queryKey: ["deadlines"] });
      queryClient.invalidateQueries({ queryKey: ["cashbook"] });
      queryClient.invalidateQueries({ queryKey: ["transactions"] });
      showToast(`Payment ${payment.payment_reference} recorded.`);
      setRecordedPayment(payment);
      if (onSuccess) onSuccess(payment);
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  const handleDownloadReceipt = async () => {
    if (!recordedPayment) return;
    try {
      const blob = await paymentService.downloadReceiptPdf(recordedPayment.id);
      const rcptNum = recordedPayment.latest_receipt?.receipt_number || recordedPayment.payment_reference;
      saveBlobFile(blob, `${rcptNum}.pdf`);
    } catch (err) {
      showToast(extractErrorMessage(err), "error");
    }
  };

  const customers = customersRes?.results || [];
  const receiptSnap = recordedPayment?.latest_receipt?.snapshot_data || {};

  return (
    <BottomSheet
      open={open}
      onOpenChange={onOpenChange}
      title={recordedPayment ? "Payment Recorded" : "Record Payment"}
      subtitle={
        recordedPayment
          ? `Receipt ${recordedPayment.latest_receipt?.receipt_number || ""}`
          : "Select customer and exact loan account"
      }
    >
      {recordedPayment ? (
        <div className="space-y-4">
          <div className="rounded-2xl border border-emerald-200 bg-emerald-50 p-4 text-center">
            <CheckCircle2 className="mx-auto h-10 w-10 text-emerald-600" />
            <p className="mt-2 text-xs font-semibold uppercase tracking-wide text-emerald-700">
              {recordedPayment.payment_category} Confirmed
            </p>
            <p className="mt-1 text-2xl font-extrabold text-emerald-900">{formatINR(recordedPayment.total_amount)}</p>
            <p className="mt-1 text-xs text-emerald-800">
              {recordedPayment.customer_name} • {recordedPayment.loan_code}
            </p>
            {(recordedPayment.for_months_label || receiptSnap.for_months_label) && (
              <p className="mt-1 text-xs font-semibold text-emerald-700">
                For Month(s): {recordedPayment.for_months_label || receiptSnap.for_months_label}
              </p>
            )}
          </div>
          {recordedPayment.loan_type === "FINANCE" ? (
            <div className="grid grid-cols-2 gap-3 rounded-xl border border-slate-200 bg-slate-50 p-3 text-sm">
              <div>
                <span className="text-xs text-slate-500">Total Collected</span>
                <p className="font-bold text-slate-900">{formatINR(receiptSnap.total_collected)}</p>
              </div>
              <div>
                <span className="text-xs text-slate-500">Remaining Payable</span>
                <p className="font-bold text-orange-600">{formatINR(receiptSnap.remaining_payable)}</p>
              </div>
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-3 rounded-xl border border-slate-200 bg-slate-50 p-3 text-sm sm:grid-cols-3">
              <div>
                <span className="text-xs text-slate-500">Pending Principal</span>
                <p className="font-bold text-slate-900">{formatINR(receiptSnap.remaining_principal)}</p>
              </div>
              {receiptSnap.loan_type === "INTEREST_BASED" && receiptSnap.monthly_interest_amount !== undefined && (
                <div>
                  <span className="text-xs text-slate-500">Current Monthly Int.</span>
                  <p className="font-bold text-emerald-600">{formatINR(receiptSnap.monthly_interest_amount)}</p>
                </div>
              )}
              <div>
                <span className="text-xs text-slate-500">Pending Interest</span>
                <p className="font-bold text-emerald-600">{formatINR(receiptSnap.remaining_interest)}</p>
              </div>
            </div>
          )}
          <div className="flex gap-2.5">
            <Button variant="outline" className="flex-1" onClick={handleDownloadReceipt}>
              <FileDown className="h-4 w-4" /> PDF Receipt
            </Button>
            <Button className="flex-1" onClick={() => onOpenChange(false)}>
              Done
            </Button>
          </div>
        </div>
      ) : (
        <form onSubmit={handleSubmit((v) => mutation.mutate(v))} className="space-y-4">
          <Field label="Customer" required error={errors.customer?.message}>
            <Select
              {...register("customer")}
              onChange={(e) => {
                setValue("customer", e.target.value);
                setValue("loan", "");
                setValue("total_amount", "");
              }}
            >
              <option value="">-- Choose Customer --</option>
              {customers.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.full_name} ({c.customer_code})
                </option>
              ))}
            </Select>
          </Field>

          <Field
            label="Select Active Loan"
            required
            error={errors.loan?.message}
            hint={customerLoans.length > 1 ? `Customer has ${customerLoans.length} active loans. Pick the exact loan.` : undefined}
          >
            <Select {...register("loan")}>
              <option value="">-- Choose Loan --</option>
              {customerLoans.map((ln) => (
                <option key={ln.id} value={ln.id}>
                  {ln.loan_code} ({ln.loan_type === "FINANCE" ? "Finance" : "Interest"}) •{" "}
                  {ln.loan_type === "FINANCE"
                    ? `Rem: ${formatINR(ln.financial_summary?.remaining_payable)}`
                    : `Prin: ${formatINR(ln.financial_summary?.outstanding_principal)}`}
                </option>
              ))}
            </Select>
          </Field>

          {/* INTEREST-BASED LOAN PAYMENT OPTIONS (Strictly Separate Interest vs Principal) */}
          {isInterestBased && (
            <div className="space-y-3">
              <div className="rounded-xl border border-blue-100 bg-blue-50/70 p-3 text-xs space-y-1">
                <div className="flex justify-between">
                  <span className="text-slate-600">Pending Principal:</span>
                  <strong className="text-slate-900">
                    {formatINR(fs.outstanding_principal)}
                    {Number(fs.principal_repaid || 0) > 0 && (
                      <span className="ml-1 font-normal text-slate-500">(Orig: {formatINR(fs.original_principal)})</span>
                    )}
                  </strong>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-600">
                    Current Monthly Interest{selectedLoan.interest_rate ? ` (${Number(selectedLoan.interest_rate)}%)` : ""}:
                  </span>
                  <strong className="text-emerald-600">{formatINR(fs.monthly_interest_amount)} / month</strong>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-600">Pending Interest Due:</span>
                  <strong className="text-emerald-600">{formatINR(fs.outstanding_interest)}</strong>
                </div>
              </div>

              <div className="space-y-1.5">
                <label className="block text-xs font-semibold uppercase tracking-wide text-slate-600">
                  Payment Category <span className="text-red-600">*</span>
                </label>
                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      setValue("payment_category", "INTEREST");
                      if (unpaidInterestMonths.length > 0 && selectedScheduleIds.length === 0) {
                        const first = unpaidInterestMonths.find((it) => !it.is_skipped) || unpaidInterestMonths[0];
                        setSelectedScheduleIds([first.id]);
                        setValue("total_amount", Number(first.remaining_amount || 0).toFixed(2));
                      } else if (selectedScheduleIds.length > 0) {
                        const sum = unpaidInterestMonths
                          .filter((it) => selectedScheduleIds.includes(it.id))
                          .reduce((acc, it) => acc + Number(it.remaining_amount || 0), 0);
                        if (sum > 0) setValue("total_amount", sum.toFixed(2));
                      } else {
                        const sugg = Number(fs.outstanding_interest) > 0 ? fs.outstanding_interest : fs.monthly_interest_amount;
                        if (Number(sugg) > 0) setValue("total_amount", Number(sugg).toFixed(2));
                      }
                    }}
                    className={`rounded-xl border p-3 text-left text-xs transition-colors ${
                      paymentCategory === "INTEREST"
                        ? "border-blue-600 bg-blue-50 ring-1 ring-blue-600"
                        : "border-slate-200 bg-white"
                    }`}
                  >
                    <p className="font-bold text-slate-900">Interest Payment</p>
                    <p className="text-[11px] text-slate-500">Does NOT reduce principal</p>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setValue("payment_category", "PRINCIPAL");
                      setValue("total_amount", "");
                    }}
                    className={`rounded-xl border p-3 text-left text-xs transition-colors ${
                      paymentCategory === "PRINCIPAL"
                        ? "border-emerald-600 bg-emerald-50 ring-1 ring-emerald-600"
                        : "border-slate-200 bg-white"
                    }`}
                  >
                    <p className="font-bold text-slate-900">Principal Repayment</p>
                    <p className="text-[11px] text-slate-500">Reduces principal balance</p>
                  </button>
                </div>
              </div>

              {paymentCategory === "INTEREST" && unpaidInterestMonths.length > 0 && (
                <div className="space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <label className="block text-xs font-semibold uppercase tracking-wide text-slate-600">
                      Which Month(s) Paying For?
                    </label>
                    {selectedScheduleIds.length > 0 && (
                      <span className="rounded-full bg-blue-50 px-2.5 py-0.5 text-[11px] font-bold text-blue-700">
                        {selectedScheduleIds.length} month{selectedScheduleIds.length > 1 ? "s" : ""} selected
                      </span>
                    )}
                  </div>
                  <p className="text-[11px] text-slate-500">
                    Select 1 or multiple months (pay skipped + next month together), or skip this month to pay next month.
                  </p>
                  <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                    {(showAllMonths ? unpaidInterestMonths : unpaidInterestMonths.slice(0, 6)).map((item) => {
                      const isChecked = selectedScheduleIds.includes(item.id);
                      const isSkipped = Boolean(item.is_skipped || item.status === "SKIPPED");
                      return (
                        <div
                          key={item.id}
                          onClick={() => toggleScheduleMonth(item.id)}
                          className={`cursor-pointer rounded-xl border p-2.5 text-xs transition-colors ${
                            isChecked
                              ? "border-blue-600 bg-blue-50 ring-1 ring-blue-600"
                              : isSkipped
                              ? "border-amber-200 bg-amber-50/50 hover:border-amber-300"
                              : "border-slate-200 bg-white hover:border-slate-300"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-1.5">
                            <div className="flex items-center gap-1.5 min-w-0">
                              <span
                                className={`flex h-4 w-4 shrink-0 items-center justify-center rounded border ${
                                  isChecked
                                    ? "border-blue-600 bg-blue-600 text-white"
                                    : "border-slate-300 bg-white"
                                }`}
                              >
                                {isChecked && <Check className="h-3 w-3" />}
                              </span>
                              <span className="font-bold text-slate-900 truncate">
                                #{item.installment_number} {item.month_label}
                              </span>
                            </div>
                            <span
                              className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-bold ${
                                isSkipped
                                  ? "bg-amber-100 text-amber-800"
                                  : item.status === "OVERDUE"
                                  ? "bg-red-100 text-red-700"
                                  : item.status === "PARTIAL"
                                  ? "bg-orange-100 text-orange-700"
                                  : "bg-slate-100 text-slate-600"
                              }`}
                            >
                              {isSkipped ? "Skipped" : item.status}
                            </span>
                          </div>
                          <div className="mt-1.5 flex items-center justify-between gap-2 pl-5">
                            <span className="font-bold text-emerald-600">{formatINR(item.remaining_amount)}</span>
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                skipMonthMutation.mutate({ schedule_item_id: item.id, skip: !isSkipped });
                              }}
                              disabled={skipMonthMutation.isPending}
                              className="inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[10px] font-semibold text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                            >
                              <SkipForward className="h-2.5 w-2.5" />
                              {isSkipped ? "Unskip" : "Skip"}
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                  {unpaidInterestMonths.length > 6 && (
                    <button
                      type="button"
                      onClick={() => setShowAllMonths((v) => !v)}
                      className="text-xs font-semibold text-blue-600 hover:underline"
                    >
                      {showAllMonths ? "Show fewer months" : `Show all ${unpaidInterestMonths.length} unpaid months`}
                    </button>
                  )}
                </div>
              )}

              <div className="flex flex-wrap gap-1.5">
                {paymentCategory === "INTEREST" ? (
                  <>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => setValue("total_amount", Number(fs.monthly_interest_amount || 0).toFixed(2))}
                    >
                      1 Month ({formatINR(fs.monthly_interest_amount)})
                    </Button>
                    {Number(fs.outstanding_interest || 0) > 0 && (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => setValue("total_amount", Number(fs.outstanding_interest).toFixed(2))}
                      >
                        Pending ({formatINR(fs.outstanding_interest)})
                      </Button>
                    )}
                  </>
                ) : (
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => setValue("total_amount", Number(fs.outstanding_principal || 0).toFixed(2))}
                  >
                    Full Principal ({formatINR(fs.outstanding_principal)})
                  </Button>
                )}
              </div>

              <Field
                label={paymentCategory === "INTEREST" ? "Interest Amount Received (₹)" : "Principal Amount Repaid (₹)"}
                required
                error={errors.total_amount?.message}
              >
                <Input
                  prefix="₹"
                  type="number"
                  step="0.01"
                  inputMode="decimal"
                  className="text-lg font-bold text-emerald-700"
                  {...register("total_amount")}
                />
              </Field>
              {principalOverpayment && (
                <p className="flex items-center gap-1.5 text-xs font-semibold text-red-600">
                  <AlertCircle className="h-4 w-4" /> Cannot exceed pending principal ({formatINR(fs.outstanding_principal)}).
                </p>
              )}
              {paymentCategory === "PRINCIPAL" && Number(totalAmt || 0) > 0 && !principalOverpayment && (() => {
                const newPrin = Math.max(0, Number(fs.outstanding_principal || 0) - Number(totalAmt || 0));
                const ratePct = selectedLoan.interest_rate
                  ? Number(selectedLoan.interest_rate)
                  : Number(fs.original_principal || 0) > 0
                  ? (Number(fs.original_monthly_interest_amount || 0) / Number(fs.original_principal)) * 100
                  : 0;
                const newMonthly = (newPrin * ratePct) / 100;
                return (
                  <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-3 text-xs space-y-1">
                    <div className="flex justify-between">
                      <span className="text-emerald-800">New Pending Principal:</span>
                      <strong className="text-slate-900">{formatINR(newPrin)}</strong>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-emerald-800">
                        Future Monthly Interest{ratePct > 0 ? ` (${Number(ratePct.toFixed(2))}%)` : ""}:
                      </span>
                      <strong className="text-emerald-700">{formatINR(newMonthly)} / month</strong>
                    </div>
                    <p className="text-[11px] text-emerald-700 pt-0.5">
                      Past collected interest and dues already accrued remain unchanged.
                    </p>
                  </div>
                );
              })()}
            </div>
          )}

          {/* FINANCE LOAN PAYMENT OPTIONS (Installment Reducing Remaining Payable) */}
          {isFinance && (
            <div className="space-y-3">
              <div className="rounded-xl border border-blue-100 bg-blue-50/70 p-3 text-xs space-y-1">
                <div className="flex justify-between">
                  <span className="text-slate-600">Total Agreed Repayment:</span>
                  <strong className="text-slate-900">{formatINR(fs.total_repayment_amount)}</strong>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-600">Total Collected So Far:</span>
                  <strong className="text-emerald-700">{formatINR(fs.total_collected)}</strong>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-600">Remaining Payable:</span>
                  <strong className="text-orange-600">{formatINR(fs.remaining_payable)}</strong>
                </div>
              </div>

              <div className="flex flex-wrap gap-1.5">
                {selectedLoan.agreed_repayment_amount && (
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() =>
                      setValue(
                        "total_amount",
                        Math.min(Number(fs.remaining_payable || 0), Number(selectedLoan.agreed_repayment_amount)).toFixed(2)
                      )
                    }
                  >
                    Installment ({formatINR(selectedLoan.agreed_repayment_amount)})
                  </Button>
                )}
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => setValue("total_amount", Number(fs.remaining_payable || 0).toFixed(2))}
                >
                  Full Remaining ({formatINR(fs.remaining_payable)})
                </Button>
              </div>

              <Field label="Installment Amount Received (₹)" required error={errors.total_amount?.message}>
                <Input
                  prefix="₹"
                  type="number"
                  step="0.01"
                  inputMode="decimal"
                  className="text-lg font-bold text-emerald-700"
                  {...register("total_amount")}
                />
              </Field>
              {financeOverpayment && (
                <p className="flex items-center gap-1.5 text-xs font-semibold text-red-600">
                  <AlertCircle className="h-4 w-4" /> Installment cannot exceed remaining payable ({formatINR(fs.remaining_payable)}).
                </p>
              )}
            </div>
          )}

          {/* LEGACY UNREVIEWED LOAN FALLBACK */}
          {isLegacy && (
            <div className="space-y-3">
              <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                Legacy loan ({selectedLoan.loan_type_display}). Outstanding Principal:{" "}
                <strong>{formatINR(fs.outstanding_principal)}</strong> | Interest: <strong>{formatINR(fs.outstanding_interest)}</strong>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <Field label="Principal (₹)">
                  <Input prefix="₹" type="number" step="0.01" inputMode="decimal" {...register("principal_component")} />
                </Field>
                <Field label="Interest (₹)">
                  <Input prefix="₹" type="number" step="0.01" inputMode="decimal" {...register("interest_component")} />
                </Field>
              </div>
              <Field label="Total Received (₹)" required>
                <Input prefix="₹" type="number" step="0.01" inputMode="decimal" {...register("total_amount")} />
              </Field>
            </div>
          )}

          <div className="grid grid-cols-2 gap-3">
            <Field label="Payment Date" required error={errors.payment_date?.message}>
              <Input type="date" {...register("payment_date")} />
            </Field>
            <Field label="Payment Mode" required>
              <Select {...register("payment_mode")}>
                <option value="CASH">Cash</option>
                <option value="UPI">UPI</option>
                <option value="BANK_TRANSFER">Bank Transfer</option>
                <option value="CHEQUE">Cheque</option>
                <option value="OTHER">Other</option>
              </Select>
            </Field>
          </div>

          <Field label="Reference / UTR Number">
            <Input placeholder="Optional UPI Ref / Cheque #" {...register("reference_number")} />
          </Field>

          <Field label="Notes">
            <Textarea placeholder="Remarks..." {...register("notes")} />
          </Field>

          <div className="flex gap-2.5 pt-2">
            <Button variant="outline" className="flex-1" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button
              type="submit"
              variant="success"
              className="flex-1"
              disabled={financeOverpayment || principalOverpayment}
              loading={mutation.isPending}
            >
              Confirm Payment
            </Button>
          </div>
        </form>
      )}
    </BottomSheet>
  );
}
