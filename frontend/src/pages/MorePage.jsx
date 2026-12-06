import React from "react";
import { useNavigate } from "react-router-dom";
import {
  Activity,
  BookOpen,
  Calculator,
  CalendarClock,
  ChevronRight,
  FileSpreadsheet,
  FileText,
  History,
  LogOut,
  ShieldCheck,
  UserCog,
} from "lucide-react";

import { Card, CardContent } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { useAuth } from "@/hooks/useAuth";

export default function MorePage() {
  const { user, isAdmin, logout } = useAuth();
  const navigate = useNavigate();

  const items = [
    { to: "/deadlines", label: "Upcoming Deadlines & Overdue", sub: "Today, 7-day, 30-day & WhatsApp reminders", icon: CalendarClock, color: "bg-orange-50 text-orange-600" },
    { to: "/calculator", label: "Interest Calculator", sub: "Estimate rough interest for any rate & duration", icon: Calculator, color: "bg-sky-50 text-sky-600" },
    { to: "/cashbook", label: "Daily Cashbook", sub: "Opening, inflows, disbursements & closing cash", icon: BookOpen, color: "bg-emerald-50 text-emerald-600" },
    { to: "/business-health", label: "Business Health Analytics", sub: "Exposure ranking, multi-loan alerts & efficiency", icon: Activity, color: "bg-blue-50 text-blue-600" },
    ...(isAdmin
      ? [
          { to: "/imports", label: "Import Existing Records", sub: "Migrate Excel workbooks with manual review", icon: FileSpreadsheet, color: "bg-indigo-50 text-indigo-600" },
        ]
      : []),
    { to: "/reports", label: "Reports & Exports", sub: "10 PDF & Excel reports", icon: FileText, color: "bg-slate-100 text-slate-700" },
    ...(isAdmin
      ? [
          { to: "/audit-logs", label: "Audit Trail", sub: "Immutable security & transaction change history", icon: History, color: "bg-slate-100 text-slate-700" },
        ]
      : []),
    { to: "/profile", label: "Profile, Security & Staff", sub: "Business thresholds, password change & roles", icon: UserCog, color: "bg-slate-100 text-slate-700" },
  ];

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="p-4 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-blue-600 text-white font-extrabold text-lg">
              {(user?.full_name || user?.username || "A")[0].toUpperCase()}
            </div>
            <div>
              <h1 className="text-base font-extrabold text-slate-900">{user?.full_name || user?.username}</h1>
              <p className="text-xs text-slate-500 flex items-center gap-1">
                <ShieldCheck className="h-3.5 w-3.5 text-blue-600" /> {user?.role} • {user?.business_name}
              </p>
            </div>
          </div>
          <Button variant="outline" size="sm" onClick={logout}>
            <LogOut className="h-4 w-4" /> Logout
          </Button>
        </CardContent>
      </Card>

      <div className="space-y-2">
        {items.map((item) => (
          <Card key={item.to} className="cursor-pointer hover:border-blue-300" onClick={() => navigate(item.to)}>
            <CardContent className="p-3.5 flex items-center justify-between gap-3">
              <div className="flex items-center gap-3 min-w-0">
                <div className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${item.color}`}>
                  <item.icon className="h-5 w-5" />
                </div>
                <div className="min-w-0">
                  <p className="text-sm font-bold text-slate-900 truncate">{item.label}</p>
                  <p className="text-xs text-slate-500 truncate">{item.sub}</p>
                </div>
              </div>
              <ChevronRight className="h-4 w-4 shrink-0 text-slate-400" />
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}
