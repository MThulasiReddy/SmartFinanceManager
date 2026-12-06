import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { CalendarClock, IndianRupee, MessageCircle, SkipForward } from "lucide-react";

import { Badge, Card, CardContent } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { CardSkeleton, EmptyState } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { PaymentFormSheet } from "@/components/shared/PaymentFormSheet";
import { WhatsAppReminderSheet } from "@/components/shared/WhatsAppReminderSheet";
import { useAuth } from "@/hooks/useAuth";
import { extractErrorMessage } from "@/lib/api";
import { formatDate, formatINR } from "@/lib/format";
import { loanService } from "@/services/loanService";

const SECTIONS = [
  { key: "upcoming", label: "All Upcoming" },
  { key: "overdue", label: "Overdue" },
  { key: "today", label: "Today" },
  { key: "tomorrow", label: "Tomorrow" },
  { key: "next_7_days", label: "Next 7 Days" },
  { key: "next_30_days", label: "Next 30 Days" },
  { key: "skipped", label: "Skipped" },
  { key: "recently_collected", label: "Collected" },
];

export default function DeadlinesPage() {
  const { isAdmin } = useAuth();
  const navigate = useNavigate();
  const { showToast } = useToast();
  const queryClient = useQueryClient();
  const [section, setSection] = useState("upcoming");
  const [initializedTab, setInitializedTab] = useState(false);
  const [payCtx, setPayCtx] = useState(null);
  const [waCtx, setWaCtx] = useState(null);

  const skipMutation = useMutation({
    mutationFn: ({ loanId, scheduleItemId, skip }) =>
      loanService.skipScheduleItem(loanId, {
        schedule_item_id: scheduleItemId,
        skip,
        reason: skip ? "Skipped to collect with next month" : "",
      }),
    onSuccess: (res, vars) => {
      queryClient.invalidateQueries({ queryKey: ["deadlines"] });
      queryClient.invalidateQueries({ queryKey: ["loans"] });
      queryClient.invalidateQueries({ queryKey: ["loan-details", vars.loanId] });
      showToast(
        vars.skip
          ? `${res.schedule_item?.month_label || "Month"} skipped — moved to Skipped tab.`
          : `${res.schedule_item?.month_label || "Month"} restored to active dues.`
      );
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  const { data, isLoading } = useQuery({
    queryKey: ["deadlines"],
    queryFn: () => loanService.getDeadlines(),
  });

  useEffect(() => {
    if (!initializedTab && data?.counts) {
      if ((data.counts.overdue || 0) > 0) setSection("overdue");
      else setSection("upcoming");
      setInitializedTab(true);
    }
  }, [data, initializedTab]);

  const counts = data?.counts || {};
  const list = data?.[section] || [];

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-extrabold text-slate-900">Deadlines &amp; Overdue</h1>
        <p className="text-xs text-slate-500">Sorted by nearest due date • Settled dues are automatically hidden</p>
      </div>

      <div className="flex gap-1.5 overflow-x-auto pb-1">
        {SECTIONS.map((s) => (
          <button
            key={s.key}
            type="button"
            onClick={() => setSection(s.key)}
            className={`shrink-0 rounded-full px-3.5 py-2 text-xs font-semibold transition-colors ${
              section === s.key
                ? "bg-slate-900 text-white"
                : "border border-slate-200 bg-white text-slate-700"
            }`}
          >
            {s.label} ({counts[s.key] ?? 0})
          </button>
        ))}
      </div>

      {isLoading ? (
        <CardSkeleton count={4} />
      ) : list.length === 0 ? (
        <EmptyState
          icon={CalendarClock}
          title={`No items in ${SECTIONS.find((x) => x.key === section)?.label}`}
          description="You are all caught up for this window."
        />
      ) : section === "recently_collected" ? (
        <div className="space-y-2.5">
          {list.map((p) => (
            <Card key={p.payment_id}>
              <CardContent className="p-4 flex items-center justify-between">
                <div>
                  <p className="font-bold text-slate-900">{p.customer_name} • {p.loan_code}</p>
                  <p className="text-xs text-slate-500">Collected {formatDate(p.payment_date)} • {p.payment_mode}</p>
                </div>
                <p className="text-base font-extrabold text-emerald-600">{formatINR(p.amount)}</p>
              </CardContent>
            </Card>
          ))}
        </div>
      ) : (
        <div className="space-y-2.5">
          {list.map((item) => (
            <Card key={item.id}>
              <CardContent className="p-4 space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <button
                      type="button"
                      onClick={() => navigate(`/customers/${item.customer_id}`)}
                      className="text-base font-bold text-slate-900 hover:text-blue-600 text-left"
                    >
                      {item.customer_name}
                    </button>
                    <p className="text-xs text-slate-500">
                      Loan {item.loan_code}
                      {item.month_label ? ` • ${item.month_label}` : ""}
                      {" "}• Due {formatDate(item.due_date)}
                    </p>
                  </div>
                  <div className="text-right">
                    <p className="text-base font-extrabold text-slate-900">{formatINR(item.expected_amount)}</p>
                    {item.payment_status === "SKIPPED" ? (
                      <Badge className="border-amber-200 bg-amber-50 text-amber-800">Skipped (Pay Next Month)</Badge>
                    ) : item.overdue_days > 0 ? (
                      <Badge className="border-red-200 bg-red-50 text-red-700">{item.overdue_days}d overdue</Badge>
                    ) : (
                      <Badge className="border-blue-200 bg-blue-50 text-blue-700">
                        {item.days_remaining === 0 ? "Due Today" : `In ${item.days_remaining}d`}
                      </Badge>
                    )}
                  </div>
                </div>

                <div className="flex flex-wrap gap-2">
                  <Button
                    size="sm"
                    variant="outline"
                    className="flex-1"
                    onClick={() =>
                      setWaCtx({
                        customerId: item.customer_id,
                        loanId: item.loan_id,
                        scheduleItemId: item.schedule_item_id,
                        template: item.overdue_days > 0 ? "OVERDUE_ALERT" : "UPCOMING_DUE",
                      })
                    }
                  >
                    <MessageCircle className="h-4 w-4 text-emerald-600" /> Remind
                  </Button>
                  {isAdmin && item.schedule_item_id && (
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={skipMutation.isPending}
                      onClick={() =>
                        skipMutation.mutate({
                          loanId: item.loan_id,
                          scheduleItemId: item.schedule_item_id,
                          skip: !item.is_skipped,
                        })
                      }
                    >
                      <SkipForward className="h-4 w-4" /> {item.is_skipped ? "Unskip" : "Skip"}
                    </Button>
                  )}
                  {isAdmin && (
                    <Button
                      size="sm"
                      variant="success"
                      className="flex-1"
                      onClick={() =>
                        setPayCtx({
                          customerId: item.customer_id,
                          loanId: item.loan_id,
                          scheduleItemId: item.schedule_item_id || "",
                        })
                      }
                    >
                      <IndianRupee className="h-4 w-4" /> Collect
                    </Button>
                  )}
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      <PaymentFormSheet
        open={Boolean(payCtx)}
        onOpenChange={(o) => !o && setPayCtx(null)}
        defaultCustomerId={payCtx?.customerId || ""}
        defaultLoanId={payCtx?.loanId || ""}
        defaultScheduleItemId={payCtx?.scheduleItemId || ""}
      />
      <WhatsAppReminderSheet
        open={Boolean(waCtx)}
        onOpenChange={(o) => !o && setWaCtx(null)}
        customerId={waCtx?.customerId}
        loanId={waCtx?.loanId}
        scheduleItemId={waCtx?.scheduleItemId}
        defaultTemplate={waCtx?.template}
      />
    </div>
  );
}
