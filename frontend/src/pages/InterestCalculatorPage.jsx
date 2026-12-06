import React, { useEffect, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Calculator, RefreshCw } from "lucide-react";

import { Card, CardContent } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select } from "@/components/ui/Input";
import { useToast } from "@/components/ui/Toast";
import { extractErrorMessage } from "@/lib/api";
import { formatINR } from "@/lib/format";
import { loanService } from "@/services/loanService";

export default function InterestCalculatorPage() {
  const { showToast } = useToast();

  const [loanType, setLoanType] = useState("INTEREST_BASED");
  const [principal, setPrincipal] = useState("100000");
  const [interestRate, setInterestRate] = useState("3");
  const [months, setMonths] = useState("6");
  const [totalRepayment, setTotalRepayment] = useState("12000");
  const [installmentsCount, setInstallmentsCount] = useState("6");
  const [result, setResult] = useState(null);

  const autoMonthlyInterest =
    loanType === "INTEREST_BASED" && Number(principal) > 0 && Number(interestRate) > 0
      ? ((Number(principal) * Number(interestRate)) / 100).toFixed(2)
      : "0.00";

  const previewMutation = useMutation({
    mutationFn: () =>
      loanService.previewInterest({
        loan_type: loanType,
        principal: principal || "0",
        interest_rate: loanType === "INTEREST_BASED" ? interestRate || "0" : null,
        total_repayment_amount: loanType === "FINANCE" ? totalRepayment || principal || "0" : null,
        duration_months: loanType === "INTEREST_BASED" ? months || "1" : null,
      }),
    onSuccess: (res) => setResult(res),
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  useEffect(() => {
    if (!principal || Number(principal) <= 0) {
      setResult(null);
      return;
    }
    const timer = setTimeout(() => {
      previewMutation.mutate();
    }, 200);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loanType, principal, interestRate, months, totalRepayment]);

  const perInstallmentEstimate =
    loanType === "FINANCE" && Number(installmentsCount) > 0
      ? Number(totalRepayment || 0) / Number(installmentsCount)
      : 0;

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-extrabold text-slate-900">Loan &amp; Interest Estimator</h1>
        <p className="text-xs text-slate-500">
          Rough estimate for Interest-Based Loans and Finance Loans
        </p>
      </div>

      {/* Live Result Card (Interest/Profit strictly green) */}
      <Card className="border-blue-200 bg-gradient-to-br from-blue-50/70 to-white">
        <CardContent className="p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-blue-700">
              <Calculator className="h-4 w-4" /> Estimated Returns
            </span>
            <Button size="sm" variant="ghost" loading={previewMutation.isPending} onClick={() => previewMutation.mutate()}>
              <RefreshCw className="h-3.5 w-3.5" /> Recalculate
            </Button>
          </div>
          <div className="grid grid-cols-3 gap-2 text-center sm:text-left">
            <div className="rounded-xl bg-white/90 p-3 border border-slate-100">
              <span className="text-[11px] font-semibold text-slate-500">Principal</span>
              <p className="mt-0.5 text-sm font-extrabold text-slate-900 sm:text-lg">
                {formatINR(result?.principal ?? principal)}
              </p>
            </div>
            <div className="rounded-xl bg-white/90 p-3 border border-emerald-100">
              <span className="text-[11px] font-semibold text-slate-500">
                {loanType === "FINANCE" ? "Agreed Profit" : `Est. Interest (${months}m)`}
              </span>
              <p className="mt-0.5 text-sm font-extrabold text-emerald-600 sm:text-lg">
                {formatINR(result?.calculated_interest ?? 0)}
              </p>
            </div>
            <div className="rounded-xl bg-white/90 p-3 border border-blue-200">
              <span className="text-[11px] font-semibold text-blue-700">Total Return</span>
              <p className="mt-0.5 text-sm font-extrabold text-blue-700 sm:text-lg">
                {formatINR(result?.total_amount ?? principal)}
              </p>
            </div>
          </div>
          {loanType === "INTEREST_BASED" && (
            <p className="text-xs text-slate-600">
              Monthly Interest ({interestRate || 0}%):{" "}
              <strong className="text-emerald-600">{formatINR(autoMonthlyInterest)} / month</strong>
            </p>
          )}
          {loanType === "FINANCE" && perInstallmentEstimate > 0 && (
            <p className="text-xs text-slate-600">
              Estimated per installment ({installmentsCount} payments):{" "}
              <strong className="text-slate-900">{formatINR(perInstallmentEstimate)}</strong>
            </p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardContent className="p-4 space-y-4">
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => {
                setLoanType("INTEREST_BASED");
                setPrincipal("100000");
                setInterestRate("3");
              }}
              className={`rounded-xl border p-3 text-left text-xs ${
                loanType === "INTEREST_BASED" ? "border-blue-600 bg-blue-50 ring-1 ring-blue-600" : "border-slate-200 bg-white"
              }`}
            >
              <p className="font-bold text-slate-900">Interest-Based Loan</p>
              <p className="text-[11px] text-slate-500">Monthly interest + principal</p>
            </button>
            <button
              type="button"
              onClick={() => {
                setLoanType("FINANCE");
                setPrincipal("10000");
                setTotalRepayment("12000");
              }}
              className={`rounded-xl border p-3 text-left text-xs ${
                loanType === "FINANCE" ? "border-blue-600 bg-blue-50 ring-1 ring-blue-600" : "border-slate-200 bg-white"
              }`}
            >
              <p className="font-bold text-slate-900">Finance Loan</p>
              <p className="text-[11px] text-slate-500">Fixed total repayment</p>
            </button>
          </div>

          <Field label="Principal Amount Given (₹)" required>
            <Input
              prefix="₹"
              type="number"
              step="500"
              inputMode="decimal"
              className="text-lg font-bold"
              value={principal}
              onChange={(e) => setPrincipal(e.target.value)}
            />
          </Field>

          {loanType === "INTEREST_BASED" ? (
            <div className="space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <Field label="Enter Custom Interest % (Per Month)">
                  <Input
                    type="number"
                    step="0.1"
                    inputMode="decimal"
                    value={interestRate}
                    onChange={(e) => setInterestRate(e.target.value)}
                  />
                </Field>
                <Field label="Estimated Months">
                  <Select value={months} onChange={(e) => setMonths(e.target.value)}>
                    <option value="1">1 Month</option>
                    <option value="2">2 Months</option>
                    <option value="3">3 Months</option>
                    <option value="6">6 Months</option>
                    <option value="12">12 Months</option>
                    <option value="24">24 Months</option>
                  </Select>
                </Field>
              </div>
              <div className="flex flex-wrap gap-1.5 text-xs">
                {["1", "2", "3", "5"].map((pct) => (
                  <button
                    key={pct}
                    type="button"
                    onClick={() => setInterestRate(pct)}
                    className={`rounded-full border px-3 py-1 font-semibold ${
                      interestRate === pct ? "border-blue-600 bg-blue-50 text-blue-700" : "border-slate-200 bg-slate-50 text-slate-700 hover:bg-blue-50"
                    }`}
                  >
                    {pct}% / month
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-3">
              <Field label="Total Repayment Amount (₹)">
                <Input
                  prefix="₹"
                  type="number"
                  step="100"
                  inputMode="decimal"
                  value={totalRepayment}
                  onChange={(e) => setTotalRepayment(e.target.value)}
                />
              </Field>
              <Field label="Number of Installments">
                <Input
                  type="number"
                  inputMode="numeric"
                  value={installmentsCount}
                  onChange={(e) => setInstallmentsCount(e.target.value)}
                />
              </Field>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
