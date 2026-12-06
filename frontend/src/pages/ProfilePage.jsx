import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Lock, UserPlus } from "lucide-react";

import { Badge, Card, CardContent, CardHeader } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { BottomSheet } from "@/components/ui/BottomSheet";
import { Field, Input, Select } from "@/components/ui/Input";
import { useToast } from "@/components/ui/Toast";
import { useAuth } from "@/hooks/useAuth";
import { extractErrorMessage } from "@/lib/api";
import { authService } from "@/services/authService";

export default function ProfilePage() {
  const { user, isAdmin, isCustomer, refreshProfile, logout } = useAuth();
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const [fullName, setFullName] = useState(user?.full_name || "");
  const [businessName, setBusinessName] = useState(user?.business_name || "Smart Money Manager");
  const [phone, setPhone] = useState(user?.phone_number || "");
  const [exposureThreshold, setExposureThreshold] = useState(user?.high_exposure_threshold || "200000");
  const [maxLoansWarn, setMaxLoansWarn] = useState(String(user?.max_active_loans_warning || 3));

  const [currPwd, setCurrPwd] = useState("");
  const [newPwd, setNewPwd] = useState("");
  const [confPwd, setConfPwd] = useState("");

  const [staffSheet, setStaffSheet] = useState(false);
  const [staffUsername, setStaffUsername] = useState("");
  const [staffFullName, setStaffFullName] = useState("");
  const [staffPassword, setStaffPassword] = useState("");
  const [staffRole, setStaffRole] = useState("ADMIN");

  const staffQuery = useQuery({
    queryKey: ["staff-users"],
    queryFn: () => authService.listStaff(),
    enabled: isAdmin,
  });

  const profileMutation = useMutation({
    mutationFn: () =>
      authService.updateProfile({
        full_name: fullName,
        business_name: businessName,
        phone_number: phone,
        high_exposure_threshold: exposureThreshold,
        max_active_loans_warning: Number(maxLoansWarn),
      }),
    onSuccess: async () => {
      await refreshProfile();
      showToast("Business & profile settings saved.");
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  const passwordMutation = useMutation({
    mutationFn: () =>
      authService.changePassword({
        current_password: currPwd,
        new_password: newPwd,
        confirm_password: confPwd,
      }),
    onSuccess: () => {
      setCurrPwd("");
      setNewPwd("");
      setConfPwd("");
      showToast("Password changed successfully.");
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  const staffMutation = useMutation({
    mutationFn: () =>
      authService.createStaff({
        username: staffUsername,
        full_name: staffFullName,
        password: staffPassword,
        role: staffRole,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["staff-users"] });
      setStaffSheet(false);
      setStaffUsername("");
      setStaffFullName("");
      setStaffPassword("");
      showToast("User account created.");
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-extrabold text-slate-900">Profile &amp; Security</h1>
          <p className="text-xs text-slate-500">Account settings, exposure thresholds &amp; access control</p>
        </div>
        <Button variant="outline" size="sm" onClick={logout}>Sign Out</Button>
      </div>

      {!isCustomer && (
        <Card>
          <CardHeader><h2 className="text-sm font-bold text-slate-900">Business &amp; Profile Settings</h2></CardHeader>
          <CardContent className="space-y-3 pt-1">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="Business Name"><Input value={businessName} onChange={(e) => setBusinessName(e.target.value)} /></Field>
              <Field label="Full Name"><Input value={fullName} onChange={(e) => setFullName(e.target.value)} /></Field>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <Field label="Phone"><Input type="tel" value={phone} onChange={(e) => setPhone(e.target.value)} /></Field>
              <Field label="High Exposure Alert (₹)"><Input prefix="₹" type="number" value={exposureThreshold} onChange={(e) => setExposureThreshold(e.target.value)} /></Field>
              <Field label="Active Loans Alert Count"><Input type="number" value={maxLoansWarn} onChange={(e) => setMaxLoansWarn(e.target.value)} /></Field>
            </div>
            <Button loading={profileMutation.isPending} onClick={() => profileMutation.mutate()}>Save Profile Settings</Button>
          </CardContent>
        </Card>
      )}

      {isCustomer && (
        <Card>
          <CardContent className="p-4 space-y-1 text-sm">
            <p className="font-bold text-slate-900">{user?.full_name}</p>
            <p className="text-xs text-slate-500">Customer ID: {user?.customer_code || "-"} • Login Mobile: {user?.username}</p>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader><h2 className="text-sm font-bold text-slate-900 flex items-center gap-2"><Lock className="h-4 w-4" /> Change Password</h2></CardHeader>
        <CardContent className="space-y-3 pt-1">
          <Field label="Current Password"><Input type="password" value={currPwd} onChange={(e) => setCurrPwd(e.target.value)} /></Field>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label="New Simple Password"><Input type="password" value={newPwd} onChange={(e) => setNewPwd(e.target.value)} /></Field>
            <Field label="Confirm New Password"><Input type="password" value={confPwd} onChange={(e) => setConfPwd(e.target.value)} /></Field>
          </div>
          <Button
            variant="outline"
            loading={passwordMutation.isPending}
            disabled={!currPwd || !newPwd || !confPwd}
            onClick={() => passwordMutation.mutate()}
          >
            Update Password
          </Button>
        </CardContent>
      </Card>

      {isAdmin && (
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <div>
              <h2 className="text-sm font-bold text-slate-900">Admins &amp; Staff Accounts</h2>
              <p className="text-xs text-slate-500">Add multiple Admins (full access) or Staff (read-only) with custom passwords</p>
            </div>
            <Button size="sm" onClick={() => setStaffSheet(true)}>
              <UserPlus className="h-3.5 w-3.5" /> Add Admin / Staff
            </Button>
          </CardHeader>
          <CardContent className="pt-1 space-y-2">
            {(staffQuery.data?.results || []).map((u) => (
              <div key={u.id} className="flex items-center justify-between rounded-xl border border-slate-100 bg-slate-50 p-3 text-xs">
                <div>
                  <p className="font-bold text-slate-900">{u.full_name || u.username} <span className="text-slate-400">(@{u.username})</span></p>
                  <p className="text-slate-500">{u.is_active ? "Active" : "Disabled"}</p>
                </div>
                <Badge className={u.role === "ADMIN" ? "border-blue-200 bg-blue-50 text-blue-700" : "border-slate-200 bg-white text-slate-700"}>
                  {u.role}
                </Badge>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      <BottomSheet open={staffSheet} onOpenChange={setStaffSheet} title="Add Admin or Staff Account">
        <div className="space-y-3.5">
          <Field label="Username" required><Input autoCapitalize="none" value={staffUsername} onChange={(e) => setStaffUsername(e.target.value)} /></Field>
          <Field label="Full Name" required><Input value={staffFullName} onChange={(e) => setStaffFullName(e.target.value)} /></Field>
          <Field label="Role">
            <Select value={staffRole} onChange={(e) => setStaffRole(e.target.value)}>
              <option value="ADMIN">Administrator (Full Access)</option>
              <option value="STAFF">Staff (Read-Only)</option>
            </Select>
          </Field>
          <Field label="Password" required hint="Simple customized passwords allowed"><Input type="text" value={staffPassword} onChange={(e) => setStaffPassword(e.target.value)} /></Field>
          <Button className="w-full" loading={staffMutation.isPending} disabled={!staffUsername || !staffPassword} onClick={() => staffMutation.mutate()}>
            Create User
          </Button>
        </div>
      </BottomSheet>
    </div>
  );
}
