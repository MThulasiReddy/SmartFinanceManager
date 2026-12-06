import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Lock, Pencil, ShieldCheck, Trash2, UserPlus } from "lucide-react";

import { Badge, Card, CardContent, CardHeader } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { BottomSheet } from "@/components/ui/BottomSheet";
import { Field, Input, Select } from "@/components/ui/Input";
import { useToast } from "@/components/ui/Toast";
import { useAuth } from "@/hooks/useAuth";
import { extractErrorMessage } from "@/lib/api";
import { authService } from "@/services/authService";

export default function ProfilePage() {
  const { user, isAdmin, isSuperuser, isCustomer, refreshProfile, logout } = useAuth();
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

  const [showAllUsers, setShowAllUsers] = useState(false);
  const [staffSheet, setStaffSheet] = useState(false);
  const [editingUser, setEditingUser] = useState(null);
  const [staffUsername, setStaffUsername] = useState("");
  const [staffFullName, setStaffFullName] = useState("");
  const [staffPhone, setStaffPhone] = useState("");
  const [staffEmail, setStaffEmail] = useState("");
  const [staffPassword, setStaffPassword] = useState("");
  const [staffRole, setStaffRole] = useState("ADMIN");
  const [staffActive, setStaffActive] = useState(true);
  const [staffSuperuserFlag, setStaffSuperuserFlag] = useState(true);

  const staffQuery = useQuery({
    queryKey: ["staff-users", showAllUsers],
    queryFn: () => authService.listStaff(isSuperuser && showAllUsers ? { all_users: "true" } : undefined),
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

  const openCreateUser = () => {
    setEditingUser(null);
    setStaffUsername("");
    setStaffFullName("");
    setStaffPhone("");
    setStaffEmail("");
    setStaffPassword("");
    setStaffRole("ADMIN");
    setStaffActive(true);
    setStaffSuperuserFlag(true);
    setStaffSheet(true);
  };

  const openEditUser = (u) => {
    setEditingUser(u);
    setStaffUsername(u.username || "");
    setStaffFullName(u.full_name || "");
    setStaffPhone(u.phone_number || "");
    setStaffEmail(u.email || "");
    setStaffPassword("");
    setStaffRole(u.role || "STAFF");
    setStaffActive(Boolean(u.is_active));
    setStaffSuperuserFlag(Boolean(u.is_superuser));
    setStaffSheet(true);
  };

  const staffMutation = useMutation({
    mutationFn: () => {
      const payload = {
        username: staffUsername,
        full_name: staffFullName,
        phone_number: staffPhone,
        email: staffEmail,
        role: staffRole,
        is_active: staffActive,
        ...(isSuperuser ? { is_superuser: staffSuperuserFlag } : {}),
        ...(staffPassword ? { password: staffPassword } : {}),
      };
      return editingUser
        ? authService.updateStaff(editingUser.id, payload)
        : authService.createStaff(payload);
    },
    onSuccess: async () => {
      queryClient.invalidateQueries({ queryKey: ["staff-users"] });
      if (editingUser && editingUser.id === user?.id) {
        await refreshProfile();
      }
      setStaffSheet(false);
      setEditingUser(null);
      setStaffUsername("");
      setStaffFullName("");
      setStaffPhone("");
      setStaffEmail("");
      setStaffPassword("");
      showToast(editingUser ? "User account updated." : "User account created.");
    },
    onError: (err) => showToast(extractErrorMessage(err), "error"),
  });

  const deleteStaffMutation = useMutation({
    mutationFn: (id) => authService.deleteStaff(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["staff-users"] });
      showToast("User account deleted.");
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
          <CardHeader className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-bold text-slate-900">Admins &amp; Staff Accounts</h2>
              <p className="text-xs text-slate-500">Add multiple Admins (full access) or Staff (read-only) with custom passwords</p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {isSuperuser && (
                <label className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs font-medium text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={showAllUsers}
                    onChange={(e) => setShowAllUsers(e.target.checked)}
                  />
                  Show All Users
                </label>
              )}
              <Button size="sm" onClick={openCreateUser}>
                <UserPlus className="h-3.5 w-3.5" /> Add Admin / Staff
              </Button>
            </div>
          </CardHeader>
          <CardContent className="pt-1 space-y-2">
            {(staffQuery.data?.results || []).map((u) => (
              <div key={u.id} className="flex items-center justify-between gap-2 rounded-xl border border-slate-100 bg-slate-50 p-3 text-xs">
                <div className="min-w-0">
                  <p className="font-bold text-slate-900 truncate">
                    {u.full_name || u.username} <span className="text-slate-400">(@{u.username})</span>
                  </p>
                  <p className="text-slate-500">
                    {u.is_active ? "Active" : "Disabled"}
                    {u.is_superuser ? " • Full Superuser" : ""}
                  </p>
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  {u.is_superuser && (
                    <Badge className="border-indigo-200 bg-indigo-50 text-indigo-700">
                      <ShieldCheck className="h-3 w-3" /> Superuser
                    </Badge>
                  )}
                  <Badge className={u.role === "ADMIN" ? "border-blue-200 bg-blue-50 text-blue-700" : "border-slate-200 bg-white text-slate-700"}>
                    {u.role}
                  </Badge>
                  {(isSuperuser || !u.is_superuser) && (
                    <button
                      type="button"
                      title="Edit User"
                      onClick={() => openEditUser(u)}
                      className="rounded-lg border border-slate-200 bg-white p-1.5 text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                    >
                      <Pencil className="h-3.5 w-3.5" />
                    </button>
                  )}
                  {u.id !== user?.id && (isSuperuser || !u.is_superuser) && (
                    <button
                      type="button"
                      title="Delete User"
                      onClick={() => {
                        if (!window.confirm(`Permanently delete user '@${u.username}'?`)) return;
                        deleteStaffMutation.mutate(u.id);
                      }}
                      className="rounded-lg border border-red-200 bg-white p-1.5 text-red-600 hover:bg-red-50"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      <BottomSheet
        open={staffSheet}
        onOpenChange={(open) => {
          setStaffSheet(open);
          if (!open) setEditingUser(null);
        }}
        title={editingUser ? `Edit User (@${editingUser.username})` : "Add Admin or Staff Account"}
      >
        <div className="space-y-3.5">
          <Field label="Username" required><Input autoCapitalize="none" value={staffUsername} onChange={(e) => setStaffUsername(e.target.value)} /></Field>
          <Field label="Full Name" required><Input value={staffFullName} onChange={(e) => setStaffFullName(e.target.value)} /></Field>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label="Mobile Number"><Input type="tel" value={staffPhone} onChange={(e) => setStaffPhone(e.target.value)} placeholder="Optional" /></Field>
            <Field label="Email"><Input type="email" value={staffEmail} onChange={(e) => setStaffEmail(e.target.value)} placeholder="Optional" /></Field>
          </div>
          <Field label="Role">
            <Select
              value={staffRole}
              onChange={(e) => {
                const nextRole = e.target.value;
                setStaffRole(nextRole);
                if (!editingUser) {
                  setStaffSuperuserFlag(nextRole === "ADMIN");
                }
              }}
            >
              <option value="ADMIN">Administrator (Full Access)</option>
              <option value="STAFF">Staff (Read-Only)</option>
              {isSuperuser && <option value="CUSTOMER">Customer Portal User</option>}
            </Select>
          </Field>
          <Field
            label={editingUser ? "New Password (Optional)" : "Password"}
            required={!editingUser}
            hint={editingUser ? "Leave blank to keep existing password" : "Simple customized passwords allowed"}
          >
            <Input type="text" value={staffPassword} onChange={(e) => setStaffPassword(e.target.value)} />
          </Field>
          {isSuperuser && (
            <div className="flex flex-wrap gap-4 rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs">
              <label className="flex items-center gap-2 font-semibold text-slate-800 cursor-pointer">
                <input
                  type="checkbox"
                  checked={staffSuperuserFlag}
                  onChange={(e) => setStaffSuperuserFlag(e.target.checked)}
                />
                Grant Full Superuser Rights
              </label>
              {editingUser && (
                <label className="flex items-center gap-2 font-semibold text-slate-800 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={staffActive}
                    onChange={(e) => setStaffActive(e.target.checked)}
                  />
                  Account Active
                </label>
              )}
            </div>
          )}
          <Button
            className="w-full"
            loading={staffMutation.isPending}
            disabled={!staffUsername || (!editingUser && !staffPassword)}
            onClick={() => staffMutation.mutate()}
          >
            {editingUser ? "Save User Changes" : "Create User"}
          </Button>
        </div>
      </BottomSheet>
    </div>
  );
}
