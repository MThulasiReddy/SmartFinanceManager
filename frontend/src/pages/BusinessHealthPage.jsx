import React from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { AlertCircle, Layers, TrendingUp } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { Badge, Card, CardContent, CardHeader } from "@/components/ui/Card";
import { CardSkeleton } from "@/components/ui/Skeleton";
import { formatINR, formatShortINR, getTrustScoreMeta } from "@/lib/format";
import { financeModulesService } from "@/services/financeModulesService";

export default function BusinessHealthPage() {
  const navigate = useNavigate();
  const { data, isLoading } = useQuery({
    queryKey: ["business-health"],
    queryFn: () => financeModulesService.getBusinessHealth(),
  });

  if (isLoading) return <CardSkeleton count={4} />;

  const metrics = data?.metrics || {};
  const ranking = data?.customer_exposure_ranking || [];
  const multiLoan = data?.multi_loan_customers || [];
  const portfolio = data?.portfolio_by_loan_type || [];

  const cards = [
    { label: "Outstanding Principal", val: formatINR(metrics.total_outstanding_principal), tone: "text-slate-900" },
    { label: "Interest Collected", val: formatINR(metrics.total_interest_collected), tone: "text-emerald-700" },
    { label: "Accrued Unpaid Interest", val: formatINR(metrics.accrued_unpaid_interest), tone: "text-emerald-600" },
    { label: "Overdue Principal", val: formatINR(metrics.overdue_principal), tone: "text-red-600" },
    { label: "Overdue Interest", val: formatINR(metrics.overdue_interest), tone: "text-red-600" },
    { label: "Cash Availability", val: formatINR(metrics.cash_availability), tone: "text-blue-700" },
    { label: "Collection Efficiency", val: `${metrics.monthly_collection_efficiency || 0}%`, tone: "text-emerald-700" },
    { label: "Monthly Disbursement", val: formatINR(metrics.monthly_disbursement), tone: "text-slate-900" },
  ];

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-extrabold text-slate-900">Business Health</h1>
        <p className="text-xs text-slate-500">Portfolio risk, overdue exposure, efficiency &amp; concentration</p>
      </div>

      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
        {cards.map((c) => (
          <Card key={c.label}>
            <CardContent className="p-3.5">
              <span className="text-[11px] font-semibold uppercase text-slate-500">{c.label}</span>
              <p className={`mt-1 text-base font-extrabold sm:text-lg ${c.tone}`}>{c.val}</p>
            </CardContent>
          </Card>
        ))}
      </div>

      {multiLoan.length > 0 && (
        <Card className="border-amber-200 bg-amber-50/40">
          <CardHeader>
            <h2 className="flex items-center gap-2 text-sm font-bold text-amber-900">
              <Layers className="h-4 w-4" /> Customers with Multiple Active Loans ({multiLoan.length})
            </h2>
          </CardHeader>
          <CardContent className="pt-0 space-y-2">
            {multiLoan.map((c) => (
              <div
                key={c.customer_id}
                onClick={() => navigate(`/customers/${c.customer_id}`)}
                className="flex cursor-pointer items-center justify-between rounded-xl border border-amber-200/80 bg-white p-3"
              >
                <div>
                  <p className="text-sm font-bold text-slate-900">{c.customer_name}</p>
                  <p className="text-xs text-slate-500">{c.active_loans_count} active loans • {c.overdue_loans_count} overdue</p>
                </div>
                <p className="text-sm font-extrabold text-slate-900">{formatINR(c.outstanding_principal)}</p>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <h2 className="flex items-center gap-2 text-sm font-bold text-slate-900">
            <TrendingUp className="h-4 w-4 text-blue-600" /> Outstanding Principal by Loan Type
          </h2>
        </CardHeader>
        <CardContent className="pt-2">
          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={portfolio} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="loan_type" tick={{ fontSize: 10, fill: "#64748B" }} />
                <YAxis tickFormatter={formatShortINR} tick={{ fontSize: 11, fill: "#64748B" }} />
                <Tooltip formatter={(val) => formatINR(val)} />
                <Bar dataKey="outstanding_principal" name="Outstanding" fill="#2563EB" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </CardContent>
      </Card>

      <div className="space-y-2">
        <h2 className="text-sm font-bold text-slate-800">Customer Exposure Ranking</h2>
        {ranking.map((item, idx) => {
          const tmeta = getTrustScoreMeta(item.trust_score);
          return (
            <Card key={item.customer_id} className="cursor-pointer hover:border-blue-300" onClick={() => navigate(`/customers/${item.customer_id}`)}>
              <CardContent className="p-3.5 flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-bold text-slate-400">#{idx + 1}</span>
                    <p className="truncate text-sm font-bold text-slate-900">{item.customer_name}</p>
                    {item.has_multiple_active_loans && (
                      <Badge className="border-amber-200 bg-amber-50 text-amber-800">
                        {item.active_loans_count} Loans
                      </Badge>
                    )}
                  </div>
                  <p className="text-xs text-slate-500">
                    Trust {item.trust_score} ({tmeta.label}) • Interest Due {formatINR(item.outstanding_interest)}
                  </p>
                </div>
                <div className="text-right shrink-0">
                  <p className="text-sm font-extrabold text-slate-900">{formatINR(item.outstanding_principal)}</p>
                  {item.overdue_loans_count > 0 && (
                    <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-red-600">
                      <AlertCircle className="h-3 w-3" /> {item.overdue_loans_count} overdue
                    </span>
                  )}
                </div>
              </CardContent>
            </Card>
          );
        })}
      </div>
    </div>
  );
}
