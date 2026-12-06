import React, { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Calculator } from "lucide-react";
import { useNavigate } from "react-router-dom";

import { BottomSheet } from "@/components/ui/BottomSheet";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select, Textarea } from "@/components/ui/Input";
import { useToast } from "@/components/ui/Toast";
import { extractErrorMessage } from "@/lib/api";
import { addMonthsISO, formatINR, todayISO } from "@/lib/format";
import { customerService } from "@/services/customerService";
import { loanService } from "@/services/loanService";

const loanSchema = z
  .object({
    customer: z.string().min(1, "Select a customer"),
    loan_type: z.enum(["INTEREST_BASED", "FINANCE"]),
    principal_amount: z.string().refine((v) => Number(v) > 0, "Principal must be greater than zero"),
    interest_rate: z.string().optional(),
    total_repayment_amount: z.string().optional(),
    estimate_months: z.string().optional(),
    custom_duration_months: z.string().optional(),
    repayment_schedule: z.enum(["DAILY", "WEEKLY", "MONTHLY", "CUSTOM", "FLEXIBLE"]),
    custom_period_days: z.string().optional(),
    agreed_repayment_amount: z.string().optional(),
    loan_start_date: z.string().min(1, "Start date is required"),
    due_date: z.string().optional(),
    disbursement_mode: z.enum(["CASH", "UPI", "BANK_TRANSFER", "CHEQUE", "OTHER"]),
    agreement_notes: z.string().optional(),
  })
  .superRefine((v, ctx) => {
    const principal = Number(v.principal_amount || 0);
    if (v.loan_type === "INTEREST_BASED") {
      if (!v.interest_rate || Number(v.interest_rate) <= 0) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          message: "Enter custom interest % per month (e.g. 2 or 3)",
          path: ["interest_rate"],
        });
      } else if (v.loan_type === "INTEREST_BASED" && v.estimate_months === "CUSTOM") {
        if (!v.custom_duration_months || Number(v.custom_duration_months) < 1) {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            message: "Enter custom loan duration in months (at least 1)",
            path: ["custom_duration_months"],
          });
        }
      }
    } else if (v.loan_type === "FINANCE") {
      const tot = Number(v.total_repayment_amount || 0);
      if (!v.total_repayment_amount || tot < principal) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          message: "Total repayment must be at least the principal amount",
          path: ["total_repayment_amount"],
        });
      }
    }
  });

export function LoanFormSheet({ open, onOpenChange, defaultCustomerId = "", onSuccess }) {
  const { showToast } = useToast();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [exposureInfo, setExposureInfo] = useState(null);
  const [estimate, setEstimate] = useState(null);

  const { data: customersRes } = useQuery({
    queryKey: ["customers", "select-all"],
    queryFn: () => customerService.list({ page_size: 200, status: "ACTIVE" }),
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
    resolver: zodResolver(loanSchema),
    defaultValues: {
      customer: defaultCustomerId || "",
      loan_type: "INTEREST_BASED",
      principal_amount: "",
      interest_rate: "3",
      total_repayment_amount: "",
      estimate_months: "6",
      custom_duration_months: "6",
      repayment_schedule: "MONTHLY",
      custom_period_days: "15",
      agreed_repayment_amount: "",
      loan_start_date: todayISO(),
      due_date: addMonthsISO(todayISO(), 6),
      disbursement_mode: "CASH",
      agreement_notes: "",
    },
  });

  useEffect(() => {
    if (open) {
      reset({
        customer: defaultCustomerId || "",
        loan_type: "INTEREST_BASED",
        principal_amount: "",
        interest_rate: "3",
        total_repayment_amount: "",
        estimate_months: "6",
        custom_duration_months: "6",
        repayment_schedule: "MONTHLY",
        custom_period_days: "15",
        agreed_repayment_amount: "",
        loan_start_date: todayISO(),
        due_date: addMonthsISO(todayISO(), 6),
        disbursement_mode: "CASH",
        agreement_notes: "",
      });
      setEstimate(null);
    }
  }, [open, defaultCustomerId, reset]);

  const selectedCustomer = watch("customer");
  const loanType = watch("loan_type");
  const watchedPrincipal = watch("principal_amount");
  const watchedRate = watch("interest_rate");
  const watchedTotalRepay = watch("total_repayment_amount");
  const watchedMonths = watch("estimate_months");
  const watchedCustomMonths = watch("custom_duration_months");
  const watchedSchedule = watch("repayment_schedule");
  const watchedStart = watch("loan_start_date");
  const watchedDue = watch("due_date");

  const resolvedDurationMonths =
    loanType === "INTEREST_BASED"
      ? watchedMonths === "CUSTOM"
        ? Number(watchedCustomMonths || 0) > 0
          ? Number(watchedCustomMonths)
          : null
        : watchedMonths === "OPEN"
        ? null
        : Number(watchedMonths || 0) > 0
        ? Number(watchedMonths)
        : null
      : null;

  useEffect(() => {
    if (!open || loanType !== "INTEREST_BASED") return;
    if (watchedMonths === "OPEN") {
      setValue("due_date", "");
      return;
    }
    const m = watchedMonths === "CUSTOM" ? Number(watchedCustomMonths || 0) : Number(watchedMonths || 0);
    if (m > 0 && watchedStart) {
      setValue("due_date", addMonthsISO(watchedStart, m));
    }
  }, [open, loanType, watchedMonths, watchedCustomMonths, watchedStart, setValue]);

  const autoMonthlyInterest =
    loanType === "INTEREST_BASED" && Number(watchedPrincipal) > 0 && Number(watchedRate) > 0
      ? ((Number(watchedPrincipal) * Number(watchedRate)) / 100).toFixed(2)
      : "0.00";

  // Exposure check
  useEffect(() => {
    if (!open || !selectedCustomer) {
      setExposureInfo(null);
      return;
    }
    const timer = setTimeout(async () => {
      try {
        const res = await loanService.checkExposure(selectedCustomer, Number(watchedPrincipal) || 0);
        setExposureInfo(res);
      } catch {
        setExposureInfo(null);
      }
    }, 250);
    return () => clearTimeout(timer);
  }, [open, selectedCustomer, watchedPrincipal]);

  // Live Estimated Interest & Total Returns Preview
  useEffect(() => {
    if (!open || !watchedPrincipal || Number(watchedPrincipal) <= 0) {
      setEstimate(null);
      return;
    }
    const timer = setTimeout(async () => {
      try {
        const payload = {
          loan_type: loanType,
          principal: watchedPrincipal,
          interest_rate: loanType === "INTEREST_BASED" ? watchedRate || "0" : null,
          total_repayment_amount: loanType === "FINANCE" ? watchedTotalRepay || watchedPrincipal : null,
          duration_months:
            loanType === "INTEREST_BASED"
              ? watchedDue && watchedStart && watchedDue > watchedStart
                ? null
                : resolvedDurationMonths ? String(resolvedDurationMonths) : "1"
              : null,
          start_date: watchedStart || null,
          end_date: watchedDue && watchedDue > watchedStart ? watchedDue : null,
        };
        const res = await loanService.previewInterest(payload);
        setEstimate(res);
      } catch {
        setEstimate(null);
      }
    }, 200);
    return () => clearTimeout(timer);
  }, [open, loanType, watchedPrincipal, watchedRate, watchedTotalRepay, watchedMonths, watchedCustomMonths, resolvedDurationMonths, watchedStart, watchedDue]);

  const mutation = useMutation({
    mutationFn: async (v) => {
      const principalNum = Number(v.principal_amount || 0);
      const rateNum = Number(v.interest_rate || 0);
      const calcMonthly =
        v.loan_type === "INTEREST_BASED" && principalNum > 0 && rateNum > 0
          ? ((principalNum * rateNum) / 100).toFixed(2)
          : null;

      const durMonths =
        v.loan_type === "INTEREST_BASED"
          ? v.estimate_months === "CUSTOM"
            ? Number(v.custom_duration_months || 0) || null
            : v.estimate_months === "OPEN"
            ? null
            : Number(v.estimate_months || 0) || null
          : null;
      const calcDue =
        v.due_date ||
        (durMonths && v.loan_start_date ? addMonthsISO(v.loan_start_date, durMonths) : null);

      const payload = {
        customer: v.customer,
        loan_type: v.loan_type,
        principal_amount: v.principal_amount,
        interest_rate: v.loan_type === "INTEREST_BASED" ? v.interest_rate : null,
        monthly_interest_amount: calcMonthly,
        total_repayment_amount: v.loan_type === "FINANCE" ? v.total_repayment_amount : null,
        repayment_schedule: v.loan_type === "INTEREST_BASED" ? "MONTHLY" : v.repayment_schedule,
        custom_period_days:
          v.loan_type === "FINANCE" && v.repayment_schedule === "CUSTOM" && v.custom_period_days
            ? Number(v.custom_period_days)
            : null,
        agreed_repayment_amount: v.loan_type === "FINANCE" && v.agreed_repayment_amount ? v.agreed_repayment_amount : null,
        loan_start_date: v.loan_start_date,
        due_date: calcDue,
        duration_months: durMonths,
        disbursement_mode: v.disbursement_mode,
        agreement_notes: v.agreement_notes || "",
      };
      return loanService.create(payload);
    },
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ["loans"] });
      queryClient.invalidateQueries({ queryKey: ["customers"] });
      queryClient.invalidateQueries({ queryKey: ["customer-profile", created.customer] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      queryClient.invalidateQueries({ queryKey: ["deadlines"] });
      queryClient.invalidateQueries({ queryKey: ["cashbook"] });
      showToast(`${created.loan_type_display} (${created.loan_code}) created.`);
      onOpenChange(false);
      if (onSuccess) onSuccess(created);
      else navigate(`/loans/${created.id}`);
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  const customers = customersRes?.results || [];

  return (
    <BottomSheet
      open={open}
      onOpenChange={onOpenChange}
      title="Give New Loan"
      subtitle="Choose one of the two simple loan types"
    >
      <form onSubmit={handleSubmit((v) => mutation.mutate(v))} className="space-y-4">
        <Field label="Customer" required error={errors.customer?.message}>
          <Select {...register("customer")}>
            <option value="">-- Choose Customer --</option>
            {customers.map((c) => (
              <option key={c.id} value={c.id}>
                {c.full_name} ({c.customer_code}) {c.primary_mobile ? `- ${c.primary_mobile}` : ""}
              </option>
            ))}
          </Select>
        </Field>

        {exposureInfo?.has_warning && (
          <div className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900">
            <div className="flex items-center gap-2 font-bold text-amber-800">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              Customer Exposure Alert (Informational)
            </div>
            <ul className="mt-1.5 list-disc space-y-0.5 pl-5">
              {exposureInfo.warnings.map((w, i) => (
                <li key={i}>{w}</li>
              ))}
            </ul>
          </div>
        )}

        {/* Only Two Loan Type Selector */}
        <div className="space-y-1.5">
          <label className="block text-xs font-semibold uppercase tracking-wide text-slate-600">
            Loan Type <span className="text-red-600">*</span>
          </label>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <button
              type="button"
              onClick={() => {
                setValue("loan_type", "INTEREST_BASED");
                setValue("repayment_schedule", "MONTHLY");
              }}
              className={`rounded-xl border p-3 text-left transition-colors ${
                loanType === "INTEREST_BASED"
                  ? "border-blue-600 bg-blue-50/70 ring-1 ring-blue-600"
                  : "border-slate-200 bg-white hover:bg-slate-50"
              }`}
            >
              <p className="text-sm font-bold text-slate-900">Interest-Based Loan</p>
              <p className="mt-0.5 text-[11px] text-slate-500">
                Customer pays monthly interest; principal stays until repaid
              </p>
            </button>
            <button
              type="button"
              onClick={() => {
                setValue("loan_type", "FINANCE");
                setValue("repayment_schedule", "WEEKLY");
              }}
              className={`rounded-xl border p-3 text-left transition-colors ${
                loanType === "FINANCE"
                  ? "border-blue-600 bg-blue-50/70 ring-1 ring-blue-600"
                  : "border-slate-200 bg-white hover:bg-slate-50"
              }`}
            >
              <p className="text-sm font-bold text-slate-900">Finance Loan</p>
              <p className="mt-0.5 text-[11px] text-slate-500">
                Fixed total repayment agreed upfront; installments reduce balance
              </p>
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Principal Amount Given (₹)" required error={errors.principal_amount?.message}>
            <Input
              prefix="₹"
              type="number"
              step="0.01"
              inputMode="decimal"
              className="text-lg font-bold"
              placeholder={loanType === "INTEREST_BASED" ? "15000" : "10000"}
              {...register("principal_amount")}
            />
          </Field>
          <Field label="Disbursement Mode" required>
            <Select {...register("disbursement_mode")}>
              <option value="CASH">Cash</option>
              <option value="UPI">UPI</option>
              <option value="BANK_TRANSFER">Bank Transfer</option>
              <option value="CHEQUE">Cheque</option>
              <option value="OTHER">Other</option>
            </Select>
          </Field>
        </div>

        {/* Dynamic Fields Based on Selected Loan Type */}
        {loanType === "INTEREST_BASED" ? (
          <div className="space-y-3">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field
                label="Enter Custom Interest % (Per Month)"
                required
                error={errors.interest_rate?.message}
              >
                <Input
                  type="number"
                  step="0.01"
                  inputMode="decimal"
                  className="text-lg font-bold"
                  placeholder="e.g. 2 or 3"
                  {...register("interest_rate")}
                />
              </Field>
              <Field label="Loan Duration (Months)" hint="Sets exact loan months; can renew/extend later">
                <Select {...register("estimate_months")}>
                  <option value="1">1 Month</option>
                  <option value="3">3 Months</option>
                  <option value="6">6 Months</option>
                  <option value="12">12 Months</option>
                  <option value="CUSTOM">Custom Months</option>
                  <option value="OPEN">Open / Flexible</option>
                </Select>
              </Field>
            </div>
            {watchedMonths === "CUSTOM" && (
              <Field
                label="Enter Custom Months"
                required
                error={errors.custom_duration_months?.message}
                hint="Only these exact months will be created"
              >
                <Input
                  type="number"
                  min="1"
                  max="180"
                  inputMode="numeric"
                  placeholder="e.g. 6"
                  {...register("custom_duration_months")}
                />
              </Field>
            )}
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex flex-wrap items-center gap-1.5 text-slate-600">
                <span>Quick %:</span>
                {["1", "2", "3", "5"].map((pct) => (
                  <button
                    key={pct}
                    type="button"
                    onClick={() => setValue("interest_rate", pct, { shouldValidate: true })}
                    className={`rounded-full border px-2.5 py-1 font-semibold transition-colors ${
                      watchedRate === pct
                        ? "border-blue-600 bg-blue-50 text-blue-700"
                        : "border-slate-200 bg-slate-50 hover:bg-blue-50 hover:border-blue-300"
                    }`}
                  >
                    {pct}%
                  </button>
                ))}
              </div>
              <span className="font-semibold text-slate-600">
                Auto Monthly Interest:{" "}
                <strong className="text-emerald-600">{formatINR(autoMonthlyInterest)} / mo</strong>
              </span>
            </div>
          </div>
        ) : (
          <div className="space-y-3">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field
                label="Agreed Total Repayment (₹)"
                required
                hint="Includes principal + fixed profit/interest"
                error={errors.total_repayment_amount?.message}
              >
                <Input
                  prefix="₹"
                  type="number"
                  step="0.01"
                  inputMode="decimal"
                  className="text-lg font-bold"
                  placeholder="12000"
                  {...register("total_repayment_amount")}
                />
              </Field>
              <Field label="Repayment Schedule" required>
                <Select {...register("repayment_schedule")}>
                  <option value="DAILY">Daily</option>
                  <option value="WEEKLY">Weekly</option>
                  <option value="MONTHLY">Monthly</option>
                  <option value="CUSTOM">Custom Days</option>
                  <option value="FLEXIBLE">Flexible</option>
                </Select>
              </Field>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {watchedSchedule === "CUSTOM" && (
                <Field label="Every N Days">
                  <Input type="number" inputMode="numeric" {...register("custom_period_days")} />
                </Field>
              )}
              <Field label="Suggested Installment (₹)" hint="Optional — flexible installments allowed">
                <Input
                  prefix="₹"
                  type="number"
                  step="0.01"
                  inputMode="decimal"
                  placeholder="e.g. 2000"
                  {...register("agreed_repayment_amount")}
                />
              </Field>
            </div>
          </div>
        )}

        <div className="grid grid-cols-2 gap-3">
          <Field label="Start Date" required error={errors.loan_start_date?.message}>
            <Input type="date" {...register("loan_start_date")} />
          </Field>
          <Field label="Due Date (Optional)">
            <Input type="date" {...register("due_date")} />
          </Field>
        </div>

        {/* Live Estimated Interest & Total Return Box (Interest/Profit strictly in GREEN) */}
        {estimate && (
          <div className="rounded-2xl border border-blue-200 bg-blue-50/70 p-3.5 space-y-2">
            <div className="flex items-center justify-between text-xs font-bold uppercase tracking-wide text-blue-700">
              <span className="inline-flex items-center gap-1.5">
                <Calculator className="h-4 w-4" /> Estimated Returns Summary
              </span>
              {loanType === "INTEREST_BASED" && (
                <span className="text-emerald-600 normal-case">
                  {formatINR(estimate.monthly_interest)}/mo
                </span>
              )}
            </div>
            <div className="grid grid-cols-3 gap-2 text-xs">
              <div className="rounded-xl bg-white p-2.5 border border-blue-100">
                <span className="text-slate-500">Principal</span>
                <p className="mt-0.5 font-extrabold text-slate-900">{formatINR(estimate.principal)}</p>
              </div>
              <div className="rounded-xl bg-white p-2.5 border border-emerald-100">
                <span className="text-slate-500">
                  {loanType === "FINANCE" ? "Profit / Interest" : `Est. Interest (${estimate.months_estimated}m)`}
                </span>
                <p className="mt-0.5 font-extrabold text-emerald-600">{formatINR(estimate.calculated_interest)}</p>
              </div>
              <div className="rounded-xl bg-white p-2.5 border border-blue-200">
                <span className="text-blue-700 font-semibold">Total Return</span>
                <p className="mt-0.5 font-extrabold text-blue-700">{formatINR(estimate.total_amount)}</p>
              </div>
            </div>
          </div>
        )}

        <Field label="Notes">
          <Textarea placeholder="Remarks or agreement notes..." {...register("agreement_notes")} />
        </Field>

        <div className="flex gap-2.5 pt-2">
          <Button variant="outline" className="flex-1" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button type="submit" className="flex-1" loading={mutation.isPending}>
            Create Loan
          </Button>
        </div>
      </form>
    </BottomSheet>
  );
}
