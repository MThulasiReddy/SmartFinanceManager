import React, { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { MessageCircle } from "lucide-react";

import { BottomSheet } from "@/components/ui/BottomSheet";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select, Textarea } from "@/components/ui/Input";
import { useToast } from "@/components/ui/Toast";
import { extractErrorMessage } from "@/lib/api";
import { financeModulesService } from "@/services/financeModulesService";

export function WhatsAppReminderSheet({
  open,
  onOpenChange,
  customerId,
  loanId = null,
  scheduleItemId = null,
  defaultTemplate = "UPCOMING_DUE",
}) {
  const { showToast } = useToast();
  const queryClient = useQueryClient();
  const [templateType, setTemplateType] = useState(defaultTemplate);
  const [mobile, setMobile] = useState("");
  const [messageText, setMessageText] = useState("");
  const [dueSnapshot, setDueSnapshot] = useState({ amount: "0.00", date: null });
  const [loadingPreview, setLoadingPreview] = useState(false);

  useEffect(() => {
    setTemplateType(defaultTemplate);
  }, [defaultTemplate, open]);

  useEffect(() => {
    if (!open || !customerId) return;
    setLoadingPreview(true);
    financeModulesService
      .previewReminder({
        customer: customerId,
        loan: loanId || undefined,
        schedule_item: scheduleItemId || undefined,
        template_type: templateType,
      })
      .then((res) => {
        setMobile(res.recipient_mobile || "");
        setMessageText(res.message_text || "");
        setDueSnapshot({ amount: res.due_amount || "0.00", date: res.due_date || null });
      })
      .catch((err) => showToast(extractErrorMessage(err), "error"))
      .finally(() => setLoadingPreview(false));
  }, [open, customerId, loanId, scheduleItemId, templateType, showToast]);

  const mutation = useMutation({
    mutationFn: () =>
      financeModulesService.sendReminderShare({
        customer: customerId,
        loan: loanId,
        schedule_item: scheduleItemId,
        template_type: templateType,
        recipient_mobile: mobile,
        message_text: messageText,
        due_amount_snapshot: dueSnapshot.amount,
        due_date_snapshot: dueSnapshot.date,
      }),
    onSuccess: (record) => {
      queryClient.invalidateQueries({ queryKey: ["customer-profile", customerId] });
      queryClient.invalidateQueries({ queryKey: ["reminders"] });
      showToast("Reminder sharing attempt logged. Opening WhatsApp...");
      if (record.whatsapp_url) {
        window.open(record.whatsapp_url, "_blank", "noopener,noreferrer");
      }
      onOpenChange(false);
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  return (
    <BottomSheet
      open={open}
      onOpenChange={onOpenChange}
      title="WhatsApp Payment Reminder"
      subtitle="Review or edit message before sharing. Recorded as sharing attempt (not delivery proof)."
    >
      <div className="space-y-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Template">
            <Select value={templateType} onChange={(e) => setTemplateType(e.target.value)}>
              <option value="UPCOMING_DUE">Upcoming Payment</option>
              <option value="OVERDUE_ALERT">Overdue Payment</option>
              <option value="CUSTOM">Custom Message</option>
            </Select>
          </Field>
          <Field label="Recipient Mobile" required>
            <Input
              type="tel"
              inputMode="numeric"
              value={mobile}
              onChange={(e) => setMobile(e.target.value)}
              placeholder="10-digit Indian mobile"
            />
          </Field>
        </div>

        <Field label="Message Text" required>
          <Textarea
            rows={6}
            value={messageText}
            disabled={loadingPreview}
            onChange={(e) => setMessageText(e.target.value)}
          />
        </Field>

        <p className="rounded-xl bg-slate-50 p-2.5 text-xs text-slate-600">
          Note: Opening WhatsApp click-to-chat initiates sharing from your phone; Smart Money Manager logs this as a sharing attempt.
        </p>

        <div className="flex gap-2.5">
          <Button variant="outline" className="flex-1" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button
            variant="success"
            className="flex-1"
            loading={mutation.isPending}
            disabled={loadingPreview || !mobile || !messageText}
            onClick={() => mutation.mutate()}
          >
            <MessageCircle className="h-4 w-4" /> Share via WhatsApp
          </Button>
        </div>
      </div>
    </BottomSheet>
  );
}
