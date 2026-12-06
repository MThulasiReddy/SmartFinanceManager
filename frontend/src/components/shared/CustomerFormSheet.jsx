import React, { useEffect } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";

import { BottomSheet } from "@/components/ui/BottomSheet";
import { Button } from "@/components/ui/Button";
import { Field, Input, Select, Textarea } from "@/components/ui/Input";
import { useToast } from "@/components/ui/Toast";
import { extractErrorMessage } from "@/lib/api";
import { todayISO } from "@/lib/format";
import { customerService } from "@/services/customerService";

const customerSchema = z
  .object({
    full_name: z.string().min(2, "Full name is required"),
    primary_mobile: z
      .string()
      .optional()
      .refine((v) => !v || /^[6-9]\d{9}$/.test(v.replace(/\D/g, "").slice(-10)), "Enter valid 10-digit Indian mobile"),
    portal_password: z.string().optional(),
    alt_mobiles_text: z.string().optional(),
    address: z.string().optional(),
    joining_date: z.string().min(1, "Joining date is required"),
    status: z.enum(["ACTIVE", "INACTIVE", "BLOCKED"]),
    notes: z.string().optional(),
  })
  .refine(
    (v) => !v.portal_password?.trim() || Boolean(v.primary_mobile?.trim()),
    { message: "Primary mobile is required to set a customer login password", path: ["primary_mobile"] }
  );

export function CustomerFormSheet({ open, onOpenChange, customer = null, onSuccess }) {
  const { showToast } = useToast();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const isEdit = Boolean(customer);

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm({
    resolver: zodResolver(customerSchema),
    defaultValues: {
      full_name: "",
      primary_mobile: "",
      portal_password: "",
      alt_mobiles_text: "",
      address: "",
      joining_date: todayISO(),
      status: "ACTIVE",
      notes: "",
    },
  });

  useEffect(() => {
    if (open) {
      if (customer) {
        const alts = (customer.contacts || [])
          .filter((c) => !c.is_primary)
          .map((c) => c.mobile_number)
          .join(", ");
        reset({
          full_name: customer.full_name || "",
          primary_mobile: customer.primary_mobile || "",
          portal_password: "",
          alt_mobiles_text: alts,
          address: customer.address || "",
          joining_date: customer.joining_date || todayISO(),
          status: customer.status || "ACTIVE",
          notes: customer.notes || "",
        });
      } else {
        reset({
          full_name: "",
          primary_mobile: "",
          portal_password: "",
          alt_mobiles_text: "",
          address: "",
          joining_date: todayISO(),
          status: "ACTIVE",
          notes: "",
        });
      }
    }
  }, [open, customer, reset]);

  const mutation = useMutation({
    mutationFn: async (values) => {
      const alternative_mobiles = (values.alt_mobiles_text || "")
        .split(/[,\n]/)
        .map((s) => s.trim())
        .filter(Boolean);
      const payload = {
        full_name: values.full_name.trim(),
        primary_mobile: values.primary_mobile?.trim() || "",
        ...(values.portal_password?.trim() ? { portal_password: values.portal_password.trim() } : {}),
        address: values.address || "",
        joining_date: values.joining_date,
        status: values.status,
        notes: values.notes || "",
        alternative_mobiles,
      };
      return isEdit ? customerService.update(customer.id, payload) : customerService.create(payload);
    },
    onSuccess: (saved) => {
      queryClient.invalidateQueries({ queryKey: ["customers"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      if (isEdit) {
        queryClient.invalidateQueries({ queryKey: ["customer-profile", customer.id] });
      }
      showToast(isEdit ? "Customer details updated." : `Customer ${saved.customer_code} added.`);
      onOpenChange(false);
      if (onSuccess) onSuccess(saved);
      else if (!isEdit) navigate(`/customers/${saved.id}`);
    },
    onError: (err) => {
      showToast(extractErrorMessage(err), "error");
    },
  });

  return (
    <BottomSheet
      open={open}
      onOpenChange={onOpenChange}
      title={isEdit ? "Edit Customer" : "Add New Customer"}
      subtitle={isEdit ? `Updating ${customer.customer_code}` : "Customer ID will be auto-generated"}
    >
      <form onSubmit={handleSubmit((v) => mutation.mutate(v))} className="space-y-4">
        <Field label="Full Name" required error={errors.full_name?.message}>
          <Input placeholder="e.g. Srinivasulu Reddy" {...register("full_name")} />
        </Field>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Primary Mobile (Login ID)" error={errors.primary_mobile?.message}>
            <Input
              type="tel"
              inputMode="numeric"
              placeholder="10-digit mobile"
              {...register("primary_mobile")}
            />
          </Field>
          <Field
            label={isEdit ? "New Customer Password (Optional)" : "Customer Login Password"}
            hint="Simple password (e.g. 1234) so customer can check their own dues"
            error={errors.portal_password?.message}
          >
            <Input
              type="text"
              placeholder={isEdit ? "Leave blank to keep unchanged" : "Set simple password (optional)"}
              {...register("portal_password")}
            />
          </Field>
        </div>

        <Field label="Joining Date" required error={errors.joining_date?.message}>
          <Input type="date" {...register("joining_date")} />
        </Field>

        <Field
          label="Alternative Mobile Numbers"
          hint="Comma separated if customer has more than one number"
          error={errors.alt_mobiles_text?.message}
        >
          <Input type="tel" placeholder="e.g. 9876543210, 9123456789" {...register("alt_mobiles_text")} />
        </Field>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Status" error={errors.status?.message}>
            <Select {...register("status")}>
              <option value="ACTIVE">Active</option>
              <option value="INACTIVE">Inactive</option>
              <option value="BLOCKED">Blocked</option>
            </Select>
          </Field>
          <Field label="Address" error={errors.address?.message}>
            <Input placeholder="Village / Area / City" {...register("address")} />
          </Field>
        </div>

        <Field label="Notes" error={errors.notes?.message}>
          <Textarea placeholder="Reference person, occupation, or remarks..." {...register("notes")} />
        </Field>

        <div className="flex gap-2.5 pt-2">
          <Button variant="outline" className="flex-1" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button type="submit" className="flex-1" loading={mutation.isPending}>
            {isEdit ? "Save Changes" : "Create Customer"}
          </Button>
        </div>
      </form>
    </BottomSheet>
  );
}
