import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";
import { AlertTriangle, ChevronRight, Landmark, PlusCircle, RefreshCw, Search } from "lucide-react";

import { Badge, Card, CardContent } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { Input, Select } from "@/components/ui/Input";
import { RepaymentProgressBar } from "@/components/ui/RepaymentProgressBar";
import { CardSkeleton, EmptyState } from "@/components/ui/Skeleton";
import { LoanFormSheet } from "@/components/shared/LoanFormSheet";
import { useAuth } from "@/hooks/useAuth";
import { useDebounce } from "@/hooks/useDebounce";
import { formatDate, formatINR, getLoanStatusTone } from "@/lib/format";
import { loanService } from "@/services/loanService";

export default function LoansPage() {
  const { isAdmin } = useAuth();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const [search, setSearch] = useState("");
  const debouncedSearch = useDebounce(search, 250);
  const [statusFilter, setStatusFilter] = useState(searchParams.get("status") || "");
  const [typeFilter, setTypeFilter] = useState("");
  const [page, setPage] = useState(1);
  const [createOpen, setCreateOpen] = useState(false);

  const { data, isLoading } = useQuery({
    queryKey: ["loans", debouncedSearch, statusFilter, typeFilter, page],
    queryFn: () =>
      loanService.list({
        search: debouncedSearch || undefined,
        status: statusFilter || undefined,
        ...(typeFilter === "REVIEW"
          ? { needs_classification_review: "true" }
          : { loan_type: typeFilter || undefined }),
        page,
      }),
  });

  const loans = data?.results || [];

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-extrabold text-slate-900">Loans</h1>
          <p className="text-xs text-slate-500">{data?.count ?? loans.length} loan accounts</p>
        </div>
        {isAdmin && (
          <Button onClick={() => setCreateOpen(true)}>
            <PlusCircle className="h-4 w-4" /> New Loan
          </Button>
        )}
      </div>

      <Card>
        <CardContent className="p-3 space-y-2.5">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <Input
              placeholder="Search Loan ID (LN0001), customer name, mobile..."
              className="pl-10"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <Select
              className="h-10 text-xs"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All Statuses</option>
              <option value="ACTIVE">Active</option>
              <option value="DUE_SOON">Due Soon (Maturity)</option>
              <option value="MATURED">Matured</option>
              <option value="RENEWED">Renewed</option>
              <option value="PARTIALLY_REPAID">Partially Repaid</option>
              <option value="OVERDUE">Overdue</option>
              <option value="CLOSED">Closed / Completed</option>
              <option value="CANCELLED">Cancelled</option>
            </Select>
            <Select
              className="h-10 text-xs"
              value={typeFilter}
              onChange={(e) => {
                setTypeFilter(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All Loan Types</option>
              <option value="INTEREST_BASED">Interest-Based Loan</option>
              <option value="FINANCE">Finance Loan (Fixed Total)</option>
              <option value="REVIEW">Needs Legacy Review</option>
            </Select>
          </div>
        </CardContent>
      </Card>

      {isLoading ? (
        <CardSkeleton count={5} />
      ) : loans.length === 0 ? (
        <EmptyState
          icon={Landmark}
          title="No loans found"
          description="Create a new Interest-Based or Finance loan."
          action={
            isAdmin ? (
              <Button onClick={() => setCreateOpen(true)}>
                <PlusCircle className="h-4 w-4" /> Give New Loan
              </Button>
            ) : null
          }
        />
      ) : (
        <div className="space-y-2.5">
          {loans.map((ln) => {
            const fs = ln.financial_summary || {};
            const isFin = ln.loan_type === "FINANCE";
            return (
              <Card
                key={ln.id}
                className={`cursor-pointer hover:border-blue-300 active:bg-slate-50 ${
                  ln.needs_classification_review ? "border-amber-300" : ""
                }`}
                onClick={() => navigate(`/loans/${ln.id}`)}
              >
                <CardContent className="p-4">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-bold text-slate-900">{ln.loan_code}</span>
                        <span className="truncate text-sm font-semibold text-slate-700">• {ln.customer_name}</span>
                        {ln.needs_classification_review && (
                          <Badge className="border-amber-300 bg-amber-50 text-amber-800">
                            <AlertTriangle className="h-3 w-3" /> Review Legacy
                          </Badge>
                        )}
                      </div>
                      <p className="mt-0.5 text-xs text-slate-500">
                        {ln.loan_type_display} • Started {formatDate(ln.loan_start_date)}
                        {ln.due_date ? ` • Maturity ${formatDate(ln.due_date)}` : ""}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center justify-end gap-1.5">
                      {(ln.is_renewed || ln.renewal_count > 0) && (
                        <Badge className="border-indigo-200 bg-indigo-50 text-indigo-700">
                          <RefreshCw className="h-3 w-3" /> Renewed ×{ln.renewal_count}
                        </Badge>
                      )}
                      <Badge className={getLoanStatusTone(ln.status)}>{ln.status_display}</Badge>
                      <ChevronRight className="h-4 w-4 text-slate-400" />
                    </div>
                  </div>

                  {isFin ? (
                    <div className="mt-3 space-y-2.5">
                      <RepaymentProgressBar
                        collected={fs.total_collected}
                        total={fs.total_repayment_amount}
                        compact
                      />
                      <div className="grid grid-cols-2 gap-2 rounded-xl bg-slate-50 p-2.5 text-xs sm:grid-cols-4">
                        <div>
                          <span className="text-slate-500">Total Payable</span>
                          <p className="mt-0.5 font-bold text-slate-900">{formatINR(fs.total_repayment_amount)}</p>
                        </div>
                        <div>
                          <span className="text-slate-500">Collected</span>
                          <p className="mt-0.5 font-bold text-emerald-700">{formatINR(fs.total_collected)}</p>
                        </div>
                        <div>
                          <span className="text-slate-500">Remaining</span>
                          <p className="mt-0.5 font-bold text-orange-600">{formatINR(fs.remaining_payable)}</p>
                        </div>
                        <div>
                          <span className="text-slate-500">Pending Principal</span>
                          <p className="mt-0.5 font-bold text-blue-700">{formatINR(fs.outstanding_principal)}</p>
                        </div>
                      </div>
                    </div>
                  ) : (
                    <div className="mt-3 grid grid-cols-2 gap-2 rounded-xl bg-slate-50 p-2.5 text-xs sm:grid-cols-4">
                      <div>
                        <span className="text-slate-500">Pending Principal</span>
                        <p className="mt-0.5 font-bold text-slate-900">{formatINR(fs.outstanding_principal)}</p>
                        {Number(fs.principal_repaid || 0) > 0 && (
                          <p className="text-[10px] text-slate-400">Orig: {formatINR(fs.original_principal)}</p>
                        )}
                      </div>
                      <div>
                        <span className="text-slate-500">Monthly Int.</span>
                        <p className="mt-0.5 font-bold text-emerald-600">
                          {Number(fs.monthly_interest_amount) > 0
                            ? formatINR(fs.monthly_interest_amount)
                            : Number(fs.outstanding_principal) === 0
                            ? formatINR(0)
                            : ln.interest_rate
                            ? `${ln.interest_rate}%`
                            : "-"}
                        </p>
                      </div>
                      <div>
                        <span className="text-slate-500">Int. Collected</span>
                        <p className="mt-0.5 font-bold text-emerald-700">{formatINR(fs.interest_received)}</p>
                      </div>
                      <div>
                        <span className="text-slate-500">Pending Int.</span>
                        <p className="mt-0.5 font-bold text-emerald-600">{formatINR(fs.outstanding_interest)}</p>
                      </div>
                    </div>
                  )}
                </CardContent>
              </Card>
            );
          })}

          {(data?.previous || data?.next) && (
            <div className="flex items-center justify-between pt-2">
              <Button variant="outline" size="sm" disabled={!data?.previous} onClick={() => setPage((p) => Math.max(1, p - 1))}>
                Previous
              </Button>
              <span className="text-xs font-medium text-slate-500">Page {page}</span>
              <Button variant="outline" size="sm" disabled={!data?.next} onClick={() => setPage((p) => p + 1)}>
                Next
              </Button>
            </div>
          )}
        </div>
      )}

      <LoanFormSheet open={createOpen} onOpenChange={setCreateOpen} />
    </div>
  );
}
