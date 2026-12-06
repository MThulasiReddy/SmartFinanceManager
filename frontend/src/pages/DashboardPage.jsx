import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate, useOutletContext } from "react-router-dom";
import {
  AlertTriangle,
  ArrowDownLeft,
  ArrowUpRight,
  Calculator,
  CalendarClock,
  Clock3,
  IndianRupee,
  Landmark,
  PlusCircle,
  RefreshCw,
  UserPlus,
  Users,
  Wallet,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { Card, CardContent, CardHeader } from "@/components/ui/Card";
import { Input } from "@/components/ui/Input";
import { Skeleton } from "@/components/ui/Skeleton";
import { useAuth } from "@/hooks/useAuth";
import { formatINR, formatShortINR, todayISO } from "@/lib/format";
import { financeModulesService } from "@/services/financeModulesService";

const RANGE_OPTIONS = [
  { key: "this_month", label: "This Month" },
  { key: "last_month", label: "Last Month" },
  { key: "last_3_months", label: "3 Months" },
  { key: "last_6_months", label: "6 Months" },
  { key: "this_year", label: "This Year" },
  { key: "all_time", label: "All Time" },
  { key: "custom", label: "Custom" },
];

export default function DashboardPage() {
  const { isAdmin } = useAuth();
  const navigate = useNavigate();
  const { openAddCustomer, openNewLoan, openRecordPayment } = useOutletContext() || {};
  const [range, setRange] = useState("this_month");
  const [customFrom, setCustomFrom] = useState(todayISO());
  const [customTo, setCustomTo] = useState(todayISO());

  const { data, isLoading, isError } = useQuery({
    queryKey: ["dashboard", range, customFrom, customTo],
    queryFn: () =>
      financeModulesService.getDashboard({
        range,
        ...(range === "custom" ? { date_from: customFrom, date_to: customTo } : {}),
      }),
  });

  const cards = data?.cards || {};
  const monthlySeries = data?.charts?.monthly_series || [];
  const trustDist = data?.charts?.trust_score_distribution || [];
  const maturityList = data?.approaching_maturity_loans || [];
  const renewedList = data?.renewed_loans_list || [];

  const kpis = [
    {
      label: "Principal Outstanding",
      value: formatINR(cards.total_principal_outstanding),
      tone: "text-slate-900",
      icon: Landmark,
      bg: "bg-blue-50 text-blue-600",
    },
    {
      label: "Available Cash Balance",
      value: formatINR(cards.available_cash_balance),
      tone: "text-emerald-700",
      icon: Wallet,
      bg: "bg-emerald-50 text-emerald-600",
    },
    {
      label: "Today's Collections",
      value: formatINR(cards.todays_collections),
      tone: "text-emerald-700",
      icon: ArrowDownLeft,
      bg: "bg-emerald-50 text-emerald-600",
    },
    {
      label: "Outstanding Interest",
      value: formatINR(cards.outstanding_interest),
      tone: "text-emerald-600",
      icon: CalendarClock,
      bg: "bg-emerald-50 text-emerald-600",
    },
    {
      label: "Principal Disbursed",
      value: formatINR(cards.total_principal_disbursed),
      tone: "text-slate-900",
      icon: ArrowUpRight,
      bg: "bg-slate-100 text-slate-700",
    },
    {
      label: "Principal Returned",
      value: formatINR(cards.total_principal_returned),
      tone: "text-blue-700",
      icon: ArrowDownLeft,
      bg: "bg-blue-50 text-blue-600",
    },
    {
      label: "Interest Collected",
      value: formatINR(cards.total_interest_collected),
      tone: "text-emerald-700",
      icon: IndianRupee,
      bg: "bg-emerald-50 text-emerald-600",
    },
    {
      label: "Active Customers",
      value: cards.total_active_customers ?? 0,
      tone: "text-slate-900",
      icon: Users,
      bg: "bg-slate-100 text-slate-700",
    },
    {
      label: "Active Loans",
      value: cards.active_loans ?? 0,
      tone: "text-blue-700",
      icon: Landmark,
      bg: "bg-blue-50 text-blue-600",
    },
    {
      label: "Overdue Loans",
      value: cards.overdue_loans ?? 0,
      tone: Number(cards.overdue_loans) > 0 ? "text-red-600" : "text-slate-900",
      icon: AlertTriangle,
      bg: Number(cards.overdue_loans) > 0 ? "bg-red-50 text-red-600" : "bg-slate-100 text-slate-600",
      onClick: () => navigate("/loans?status=OVERDUE"),
    },
    {
      label: "Due Soon (Maturity)",
      value: cards.due_soon_loans ?? 0,
      tone: Number(cards.due_soon_loans) > 0 ? "text-amber-700" : "text-slate-900",
      icon: Clock3,
      bg: Number(cards.due_soon_loans) > 0 ? "bg-amber-50 text-amber-600" : "bg-slate-100 text-slate-600",
      onClick: () => navigate("/loans?status=DUE_SOON"),
    },
    {
      label: "Matured Loans",
      value: cards.matured_loans ?? 0,
      tone: Number(cards.matured_loans) > 0 ? "text-purple-700" : "text-slate-900",
      icon: CalendarClock,
      bg: Number(cards.matured_loans) > 0 ? "bg-purple-50 text-purple-600" : "bg-slate-100 text-slate-600",
      onClick: () => navigate("/loans?status=MATURED"),
    },
    {
      label: "Renewed Loans",
      value: cards.renewed_loans ?? 0,
      tone: Number(cards.renewed_loans) > 0 ? "text-indigo-700" : "text-slate-900",
      icon: RefreshCw,
      bg: Number(cards.renewed_loans) > 0 ? "bg-indigo-50 text-indigo-600" : "bg-slate-100 text-slate-600",
      onClick: () => navigate("/loans?status=RENEWED"),
    },
  ];

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-extrabold text-slate-900 sm:text-2xl">Financial Overview</h1>
          <p className="text-xs text-slate-500">Real-time ledger metrics across customers, loans &amp; cashbook</p>
        </div>
        <button
          type="button"
          onClick={() => navigate("/calculator")}
          className="inline-flex items-center gap-2 self-start rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 shadow-card hover:border-blue-300 hover:text-blue-700"
        >
          <Calculator className="h-4 w-4 text-blue-600" /> Interest Calculator
        </button>
      </div>

      {/* Prominent Mobile-First Quick Actions */}
      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
        {isAdmin && (
          <button
            type="button"
            onClick={openAddCustomer}
            className="flex items-center gap-2.5 rounded-2xl border border-slate-200 bg-white p-3.5 text-left shadow-card active:scale-[0.99] hover:border-blue-300"
          >
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
              <UserPlus className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <p className="text-sm font-bold text-slate-900">Add Customer</p>
              <p className="truncate text-[11px] text-slate-500">New borrower</p>
            </div>
          </button>
        )}

        {isAdmin && (
          <button
            type="button"
            onClick={openNewLoan}
            className="flex items-center gap-2.5 rounded-2xl border border-slate-200 bg-white p-3.5 text-left shadow-card active:scale-[0.99] hover:border-blue-300"
          >
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
              <PlusCircle className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <p className="text-sm font-bold text-slate-900">Give New Loan</p>
              <p className="truncate text-[11px] text-slate-500">Disburse funds</p>
            </div>
          </button>
        )}

        {isAdmin && (
          <button
            type="button"
            onClick={openRecordPayment}
            className="flex items-center gap-2.5 rounded-2xl border border-emerald-200 bg-emerald-50/70 p-3.5 text-left shadow-card active:scale-[0.99] hover:bg-emerald-50"
          >
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald-600 text-white">
              <IndianRupee className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <p className="text-sm font-bold text-emerald-950">Record Payment</p>
              <p className="truncate text-[11px] text-emerald-700">Collect &amp; receipt</p>
            </div>
          </button>
        )}

        <button
          type="button"
          onClick={() => navigate("/deadlines")}
          className="flex items-center gap-2.5 rounded-2xl border border-orange-200 bg-orange-50/60 p-3.5 text-left shadow-card active:scale-[0.99] hover:bg-orange-50"
        >
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-orange-600 text-white">
            <CalendarClock className="h-5 w-5" />
          </div>
          <div className="min-w-0">
            <p className="text-sm font-bold text-slate-900">Upcoming Dues</p>
            <p className="truncate text-[11px] text-orange-700">Due &amp; WhatsApp</p>
          </div>
        </button>
      </div>

      {/* Date Range Filters */}
      <div className="space-y-2">
        <div className="flex flex-wrap gap-1.5">
          {RANGE_OPTIONS.map((opt) => (
            <button
              key={opt.key}
              type="button"
              onClick={() => setRange(opt.key)}
              className={`rounded-full px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                range === opt.key
                  ? "bg-slate-900 text-white"
                  : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-100"
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>
        {range === "custom" && (
          <div className="grid grid-cols-2 gap-2 sm:max-w-md">
            <Input type="date" value={customFrom} onChange={(e) => setCustomFrom(e.target.value)} />
            <Input type="date" value={customTo} onChange={(e) => setCustomTo(e.target.value)} />
          </div>
        )}
      </div>

      {/* 10 Summary Cards */}
      {isLoading ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          {Array.from({ length: 10 }).map((_, i) => (
            <Skeleton key={i} className="h-24 w-full" />
          ))}
        </div>
      ) : isError ? (
        <Card>
          <CardContent>
            <p className="text-sm text-red-600">Unable to load dashboard metrics right now.</p>
          </CardContent>
        </Card>
      ) : (
        <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-5">
          {kpis.map((item) => (
            <Card
              key={item.label}
              className={item.onClick ? "cursor-pointer hover:border-blue-300" : ""}
              onClick={item.onClick}
            >
              <CardContent className="p-3.5 sm:p-4">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                    {item.label}
                  </span>
                  <div className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-lg ${item.bg}`}>
                    <item.icon className="h-3.5 w-3.5" />
                  </div>
                </div>
                <p className={`mt-2 text-lg font-extrabold tracking-tight sm:text-xl ${item.tone}`}>
                  {item.value}
                </p>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {/* Approaching Maturity, Matured & Renewed Loans Watchlist */}
      {(maturityList.length > 0 || renewedList.length > 0) && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {maturityList.length > 0 && (
            <Card className="border-purple-200 bg-purple-50/30">
              <CardHeader className="pb-2">
                <div className="flex items-center justify-between">
                  <h2 className="text-sm font-bold text-slate-900">
                    Approaching Maturity &amp; Matured ({maturityList.length})
                  </h2>
                  <button
                    type="button"
                    onClick={() => navigate("/loans?status=MATURED")}
                    className="text-xs font-semibold text-blue-600 hover:underline"
                  >
                    View All
                  </button>
                </div>
                <p className="text-xs text-slate-500">Customers due for settlement or loan extension</p>
              </CardHeader>
              <CardContent className="space-y-2 pt-1">
                {maturityList.slice(0, 5).map((item) => (
                  <div
                    key={item.loan_id}
                    onClick={() => navigate(`/loans/${item.loan_id}`)}
                    className="flex cursor-pointer items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white p-2.5 text-xs hover:border-blue-300"
                  >
                    <div className="min-w-0">
                      <p className="font-bold text-slate-900 truncate">
                        {item.customer_name} • {item.loan_code}
                      </p>
                      <p className="text-slate-500">
                        Maturity {item.due_date} • Pending Prin: {formatINR(item.outstanding_principal)}
                      </p>
                    </div>
                    <span
                      className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-bold ${
                        item.status === "MATURED"
                          ? "bg-purple-100 text-purple-800"
                          : "bg-amber-100 text-amber-800"
                      }`}
                    >
                      {item.status === "MATURED" ? "Matured • Renew" : `Due in ${item.days_to_maturity}d`}
                    </span>
                  </div>
                ))}
              </CardContent>
            </Card>
          )}

          {renewedList.length > 0 && (
            <Card className="border-indigo-200 bg-indigo-50/30">
              <CardHeader className="pb-2">
                <div className="flex items-center justify-between">
                  <h2 className="text-sm font-bold text-slate-900">
                    Renewed / Extended Loans ({renewedList.length})
                  </h2>
                  <button
                    type="button"
                    onClick={() => navigate("/loans?status=RENEWED")}
                    className="text-xs font-semibold text-blue-600 hover:underline"
                  >
                    View All
                  </button>
                </div>
                <p className="text-xs text-slate-500">Loans operating on extended duration agreements</p>
              </CardHeader>
              <CardContent className="space-y-2 pt-1">
                {renewedList.slice(0, 5).map((item) => (
                  <div
                    key={item.loan_id}
                    onClick={() => navigate(`/loans/${item.loan_id}`)}
                    className="flex cursor-pointer items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white p-2.5 text-xs hover:border-blue-300"
                  >
                    <div className="min-w-0">
                      <p className="font-bold text-slate-900 truncate">
                        {item.customer_name} • {item.loan_code} (×{item.renewal_count})
                      </p>
                      <p className="text-slate-500">
                        New Maturity {item.due_date || "-"} • Prin: {formatINR(item.outstanding_principal)}
                      </p>
                    </div>
                    <span className="shrink-0 font-bold text-emerald-600">
                      {formatINR(item.monthly_interest_amount)}/mo
                    </span>
                  </div>
                ))}
              </CardContent>
            </Card>
          )}
        </div>
      )}

      {/* Charts */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <h2 className="text-sm font-bold text-slate-900">Monthly Incoming vs Outgoing</h2>
            <p className="text-xs text-slate-500">Collections received vs loans disbursed</p>
          </CardHeader>
          <CardContent className="pt-2">
            <div className="h-60 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={monthlySeries} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="month" tick={{ fontSize: 11, fill: "#64748B" }} />
                  <YAxis tickFormatter={formatShortINR} tick={{ fontSize: 11, fill: "#64748B" }} />
                  <Tooltip formatter={(val) => formatINR(val)} />
                  <Legend wrapperStyle={{ fontSize: "12px" }} />
                  <Bar dataKey="incoming" name="Incoming" fill="#16A34A" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="outgoing" name="Disbursed" fill="#2563EB" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <h2 className="text-sm font-bold text-slate-900">Monthly Interest Collected</h2>
            <p className="text-xs text-slate-500">Realized business interest income</p>
          </CardHeader>
          <CardContent className="pt-2">
            <div className="h-60 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={monthlySeries} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="month" tick={{ fontSize: 11, fill: "#64748B" }} />
                  <YAxis tickFormatter={formatShortINR} tick={{ fontSize: 11, fill: "#64748B" }} />
                  <Tooltip formatter={(val) => formatINR(val)} />
                  <Bar dataKey="interest_collected" name="Interest Income" fill="#16A34A" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <h2 className="text-sm font-bold text-slate-900">Principal Outstanding Trend</h2>
            <p className="text-xs text-slate-500">Cumulative principal deployed across months</p>
          </CardHeader>
          <CardContent className="pt-2">
            <div className="h-60 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={monthlySeries} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="month" tick={{ fontSize: 11, fill: "#64748B" }} />
                  <YAxis tickFormatter={formatShortINR} tick={{ fontSize: 11, fill: "#64748B" }} />
                  <Tooltip formatter={(val) => formatINR(val)} />
                  <Line type="monotone" dataKey="principal_outstanding" name="Outstanding Principal" stroke="#2563EB" strokeWidth={2.5} dot={{ r: 3 }} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <h2 className="text-sm font-bold text-slate-900">Monthly Disbursements vs Repayments</h2>
            <p className="text-xs text-slate-500">Principal recovered vs new principal given</p>
          </CardHeader>
          <CardContent className="pt-2">
            <div className="h-60 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={monthlySeries} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="month" tick={{ fontSize: 11, fill: "#64748B" }} />
                  <YAxis tickFormatter={formatShortINR} tick={{ fontSize: 11, fill: "#64748B" }} />
                  <Tooltip formatter={(val) => formatINR(val)} />
                  <Legend wrapperStyle={{ fontSize: "12px" }} />
                  <Bar dataKey="disbursements" name="Disbursements" fill="#6366F1" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="principal_collected" name="Principal Returned" fill="#0EA5E9" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader>
            <h2 className="text-sm font-bold text-slate-900">Customer Trust Score Distribution</h2>
            <p className="text-xs text-slate-500">Internal reliability breakdown (0-100)</p>
          </CardHeader>
          <CardContent className="pt-2">
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={trustDist} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="category" tick={{ fontSize: 10, fill: "#64748B" }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#64748B" }} />
                  <Tooltip />
                  <Bar dataKey="count" name="Customers" radius={[6, 6, 0, 0]}>
                    {trustDist.map((entry) => (
                      <Cell key={entry.key} fill={entry.color} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
