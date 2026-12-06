import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Trash2 } from "lucide-react";

import { Badge, Card, CardContent } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { BottomSheet } from "@/components/ui/BottomSheet";
import { Field, Input, Select } from "@/components/ui/Input";
import { CardSkeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { useAuth } from "@/hooks/useAuth";
import { extractErrorMessage } from "@/lib/api";
import { formatDate, formatINR, todayISO } from "@/lib/format";
import { financeModulesService } from "@/services/financeModulesService";

export default function CashbookPage() {
  const { isAdmin, isSuperuser } = useAuth();
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const [viewMode, setViewMode] = useState("daily");
  const [dateFrom, setDateFrom] = useState(todayISO());
  const [dateTo, setDateTo] = useState(todayISO());
  const [paymentMode, setPaymentMode] = useState("ALL");
  const [addOpen, setAddOpen] = useState(false);
  const [editingEntry, setEditingEntry] = useState(null);

  const [entryType, setEntryType] = useState("OPENING_BALANCE");
  const [entryDate, setEntryDate] = useState(todayISO());
  const [amount, setAmount] = useState("");
  const [mode, setMode] = useState("CASH");
  const [description, setDescription] = useState("");

  const { data, isLoading } = useQuery({
    queryKey: ["cashbook", viewMode, dateFrom, dateTo, paymentMode],
    queryFn: () =>
      financeModulesService.getCashbookSummary({
        view: viewMode,
        payment_mode: paymentMode,
        ...(viewMode === "custom" ? { date_from: dateFrom, date_to: dateTo } : viewMode === "daily" ? { date_from: dateFrom } : {}),
      }),
  });

  const addMutation = useMutation({
    mutationFn: () =>
      editingEntry
        ? financeModulesService.updateCashbookEntry(editingEntry.id, {
            entry_date: entryDate,
            amount,
            payment_mode: mode,
            description,
          })
        : financeModulesService.addCashbookEntry({
            entry_type: entryType,
            entry_date: entryDate,
            amount,
            payment_mode: mode,
            description,
          }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["cashbook"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      showToast(editingEntry ? "Cashbook entry updated." : "Cashbook entry added.");
      setAddOpen(false);
      setEditingEntry(null);
      setAmount("");
      setDescription("");
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  const deleteMutation = useMutation({
    mutationFn: (id) => financeModulesService.deleteCashbookEntry(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["cashbook"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      showToast("Cashbook entry deleted.");
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  const summary = data?.summary || {};
  const entries = data?.entries || [];

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-extrabold text-slate-900">Daily Cashbook</h1>
          <p className="text-xs text-slate-500">Separates principal recovery from interest income</p>
        </div>
        {isAdmin && (
          <Button
            onClick={() => {
              setEditingEntry(null);
              setEntryType("OPENING_BALANCE");
              setEntryDate(todayISO());
              setAmount("");
              setMode("CASH");
              setDescription("");
              setAddOpen(true);
            }}
          >
            <Plus className="h-4 w-4" /> Entry
          </Button>
        )}
      </div>

      <Card>
        <CardContent className="p-3 space-y-2.5">
          <div className="flex flex-wrap gap-1.5">
            {[
              { key: "daily", label: "Daily" },
              { key: "monthly", label: "This Month" },
              { key: "custom", label: "Custom Range" },
            ].map((v) => (
              <button
                key={v.key}
                type="button"
                onClick={() => setViewMode(v.key)}
                className={`rounded-full px-3.5 py-1.5 text-xs font-semibold ${
                  viewMode === v.key ? "bg-slate-900 text-white" : "border border-slate-200 bg-white text-slate-600"
                }`}
              >
                {v.label}
              </button>
            ))}
          </div>

          <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
            {viewMode === "daily" && (
              <Input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
            )}
            {viewMode === "custom" && (
              <>
                <Input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
                <Input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
              </>
            )}
            <Select className="h-12" value={paymentMode} onChange={(e) => setPaymentMode(e.target.value)}>
              <option value="ALL">All Payment Modes</option>
              <option value="CASH">Cash Only</option>
              <option value="UPI">UPI</option>
              <option value="BANK_TRANSFER">Bank Transfer</option>
              <option value="CHEQUE">Cheque</option>
            </Select>
          </div>
        </CardContent>
      </Card>

      {isLoading ? (
        <CardSkeleton count={3} />
      ) : (
        <>
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
            <Card><CardContent className="p-3.5"><span className="text-[11px] font-semibold text-slate-500">Opening Balance</span><p className="mt-1 text-base font-extrabold text-slate-900">{formatINR(summary.opening_cash)}</p></CardContent></Card>
            <Card><CardContent className="p-3.5"><span className="text-[11px] font-semibold text-slate-500">New Loans Given</span><p className="mt-1 text-base font-extrabold text-red-600">-{formatINR(summary.new_loans_given)}</p></CardContent></Card>
            <Card><CardContent className="p-3.5"><span className="text-[11px] font-semibold text-slate-500">Principal Received</span><p className="mt-1 text-base font-extrabold text-blue-700">+{formatINR(summary.principal_received)}</p></CardContent></Card>
            <Card><CardContent className="p-3.5"><span className="text-[11px] font-semibold text-slate-500">Interest Income</span><p className="mt-1 text-base font-extrabold text-emerald-700">+{formatINR(summary.interest_received)}</p></CardContent></Card>
          </div>

          <Card className="border-blue-200 bg-blue-50/40">
            <CardContent className="p-4 flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="text-xs font-semibold uppercase text-slate-600">Closing Cash Balance</p>
                <p className="text-2xl font-extrabold text-slate-900">{formatINR(summary.closing_cash)}</p>
              </div>
              <div className="text-xs text-slate-600 space-y-0.5 text-right">
                <p>Other In: {formatINR(summary.other_inflows)} | Out: {formatINR(summary.other_outflows)}</p>
                <p>Cash In: {formatINR(summary.mode_breakdown?.cash_inflow)} | Digital In: {formatINR(summary.mode_breakdown?.digital_inflow)}</p>
              </div>
            </CardContent>
          </Card>

          <div className="space-y-2">
            <h2 className="text-sm font-bold text-slate-800">Entries ({entries.length})</h2>
            {entries.map((e) => (
              <Card key={e.id}>
                <CardContent className="p-3.5 flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-sm font-bold text-slate-900 truncate">{e.description}</p>
                    <p className="text-xs text-slate-500">
                      {formatDate(e.entry_date)} • {e.entry_type_display} • {e.payment_mode_display}
                    </p>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <div className="text-right">
                      <p className={`text-sm font-extrabold ${e.flow_direction === "OUTFLOW" ? "text-red-600" : "text-emerald-600"}`}>
                        {e.flow_direction === "OUTFLOW" ? "-" : "+"}{formatINR(e.amount)}
                      </p>
                      {e.is_reversed && <Badge className="border-slate-200 bg-slate-100 text-slate-500">Reversed</Badge>}
                    </div>
                    {isSuperuser && (
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          title="Edit Entry"
                          onClick={() => {
                            setEditingEntry(e);
                            setEntryType(e.entry_type);
                            setEntryDate(e.entry_date);
                            setAmount(e.amount);
                            setMode(e.payment_mode || "CASH");
                            setDescription(e.description || "");
                            setAddOpen(true);
                          }}
                          className="rounded-lg border border-slate-200 bg-white p-1.5 text-slate-600 hover:bg-slate-100"
                        >
                          <Pencil className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          title="Delete Entry"
                          onClick={() => {
                            if (!window.confirm("Delete this cashbook entry permanently?")) return;
                            deleteMutation.mutate(e.id);
                          }}
                          className="rounded-lg border border-red-200 bg-white p-1.5 text-red-600 hover:bg-red-50"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    )}
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        </>
      )}

      <BottomSheet
        open={addOpen}
        onOpenChange={(o) => {
          setAddOpen(o);
          if (!o) setEditingEntry(null);
        }}
        title={editingEntry ? "Edit Cashbook Entry" : "Add Cashbook Entry"}
      >
        <div className="space-y-4">
          {!editingEntry && (
            <Field label="Entry Type">
              <Select value={entryType} onChange={(e) => setEntryType(e.target.value)}>
                <option value="OPENING_BALANCE">Opening Cash Balance</option>
                <option value="OTHER_INFLOW">Other Cash Inflow (Capital Added)</option>
                <option value="OTHER_OUTFLOW">Other Cash Outflow (Expense / Drawing)</option>
              </Select>
            </Field>
          )}
          <div className="grid grid-cols-2 gap-3">
            <Field label="Amount (₹)" required>
              <Input prefix="₹" type="number" step="0.01" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
            </Field>
            <Field label="Date" required>
              <Input type="date" value={entryDate} onChange={(e) => setEntryDate(e.target.value)} />
            </Field>
          </div>
          <Field label="Payment Mode">
            <Select value={mode} onChange={(e) => setMode(e.target.value)}>
              <option value="CASH">Cash</option>
              <option value="UPI">UPI</option>
              <option value="BANK_TRANSFER">Bank Transfer</option>
              <option value="CHEQUE">Cheque</option>
            </Select>
          </Field>
          <Field label="Description" required>
            <Input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="e.g. Opening cash in drawer" />
          </Field>
          <Button className="w-full" disabled={!amount || !description.trim()} loading={addMutation.isPending} onClick={() => addMutation.mutate()}>
            Save Cashbook Entry
          </Button>
        </div>
      </BottomSheet>
    </div>
  );
}
