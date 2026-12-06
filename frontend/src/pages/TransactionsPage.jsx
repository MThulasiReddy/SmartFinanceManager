import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { ArrowLeftRight, FileDown, IndianRupee, Search } from "lucide-react";

import { Badge, Card, CardContent } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { Input, Select } from "@/components/ui/Input";
import { CardSkeleton, EmptyState } from "@/components/ui/Skeleton";
import { PaymentFormSheet } from "@/components/shared/PaymentFormSheet";
import { useAuth } from "@/hooks/useAuth";
import { useDebounce } from "@/hooks/useDebounce";
import { formatDate, formatINR } from "@/lib/format";
import { paymentService } from "@/services/paymentService";
import { saveBlobFile } from "@/services/financeModulesService";

export default function TransactionsPage() {
  const { isAdmin } = useAuth();
  const navigate = useNavigate();

  const [tab, setTab] = useState("payments");
  const [search, setSearch] = useState("");
  const debouncedSearch = useDebounce(search, 250);
  const [modeFilter, setModeFilter] = useState("");
  const [payOpen, setPayOpen] = useState(false);

  const paymentsQuery = useQuery({
    queryKey: ["payments", debouncedSearch, modeFilter],
    queryFn: () =>
      paymentService.list({
        search: debouncedSearch || undefined,
        payment_mode: modeFilter || undefined,
      }),
    enabled: tab === "payments",
  });

  const ledgerQuery = useQuery({
    queryKey: ["transactions", debouncedSearch, modeFilter],
    queryFn: () =>
      paymentService.listTransactions({
        search: debouncedSearch || undefined,
        payment_mode: modeFilter || undefined,
      }),
    enabled: tab === "ledger",
  });

  const payments = paymentsQuery.data?.results || [];
  const transactions = ledgerQuery.data?.results || [];
  const isLoading = tab === "payments" ? paymentsQuery.isLoading : ledgerQuery.isLoading;

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-extrabold text-slate-900">Transactions</h1>
          <p className="text-xs text-slate-500">Immutable repayments, receipts &amp; financial ledger</p>
        </div>
        {isAdmin && (
          <Button variant="success" onClick={() => setPayOpen(true)}>
            <IndianRupee className="h-4 w-4" /> Record
          </Button>
        )}
      </div>

      <div className="flex gap-2">
        <button
          type="button"
          onClick={() => setTab("payments")}
          className={`rounded-full px-4 py-2 text-xs font-semibold ${
            tab === "payments" ? "bg-slate-900 text-white" : "border border-slate-200 bg-white text-slate-600"
          }`}
        >
          Payments &amp; Receipts
        </button>
        <button
          type="button"
          onClick={() => setTab("ledger")}
          className={`rounded-full px-4 py-2 text-xs font-semibold ${
            tab === "ledger" ? "bg-slate-900 text-white" : "border border-slate-200 bg-white text-slate-600"
          }`}
        >
          Financial Ledger
        </button>
      </div>

      <Card>
        <CardContent className="p-3 grid grid-cols-1 gap-2 sm:grid-cols-3">
          <div className="relative sm:col-span-2">
            <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <Input
              placeholder="Search ref, customer, loan ID..."
              className="pl-10"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <Select className="h-12" value={modeFilter} onChange={(e) => setModeFilter(e.target.value)}>
            <option value="">All Modes</option>
            <option value="CASH">Cash</option>
            <option value="UPI">UPI</option>
            <option value="BANK_TRANSFER">Bank Transfer</option>
            <option value="CHEQUE">Cheque</option>
            <option value="OTHER">Other</option>
          </Select>
        </CardContent>
      </Card>

      {isLoading ? (
        <CardSkeleton count={5} />
      ) : tab === "payments" ? (
        payments.length === 0 ? (
          <EmptyState icon={ArrowLeftRight} title="No payments yet" description="Recorded loan repayments and receipts appear here." />
        ) : (
          <div className="space-y-2.5">
            {payments.map((p) => (
              <Card key={p.id}>
                <CardContent className="p-4 flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-base font-extrabold text-slate-900">{formatINR(p.total_amount)}</span>
                      <Badge className="border-blue-200 bg-blue-50 text-blue-700">{p.payment_category}</Badge>
                      {p.for_months_label && (
                        <Badge className="border-emerald-200 bg-emerald-50 text-emerald-700">For: {p.for_months_label}</Badge>
                      )}
                      <Badge className={p.status === "CONFIRMED" ? "border-emerald-200 bg-emerald-50 text-emerald-700" : "border-slate-200 bg-slate-100 text-slate-500"}>
                        {p.status}
                      </Badge>
                    </div>
                    <button
                      type="button"
                      onClick={() => navigate(`/customers/${p.customer}`)}
                      className="mt-0.5 text-sm font-semibold text-blue-600 hover:underline text-left"
                    >
                      {p.customer_name} • {p.loan_code}
                    </button>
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
                    <FileDown className="h-4 w-4" /> PDF
                  </Button>
                </CardContent>
              </Card>
            ))}
          </div>
        )
      ) : transactions.length === 0 ? (
        <EmptyState icon={ArrowLeftRight} title="No ledger transactions" description="Disbursements, repayments, and reversals are permanently logged here." />
      ) : (
        <div className="space-y-2">
          {transactions.map((t) => (
            <Card key={t.id}>
              <CardContent className="p-3.5 flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <p className="text-sm font-bold text-slate-900 truncate">{t.customer_name} • {t.loan_code}</p>
                  <p className="text-xs text-slate-600 truncate">{t.description}</p>
                  <p className="text-[11px] text-slate-400">{formatDate(t.transaction_date)} • {t.transaction_code} • {t.payment_mode || "-"}</p>
                </div>
                <div className="text-right shrink-0">
                  {Number(t.debit_amount) > 0 ? (
                    <span className="text-sm font-bold text-red-600">+{formatINR(t.debit_amount)} Dr</span>
                  ) : (
                    <span className="text-sm font-bold text-emerald-600">-{formatINR(t.credit_amount)} Cr</span>
                  )}
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      <PaymentFormSheet open={payOpen} onOpenChange={setPayOpen} />
    </div>
  );
}
