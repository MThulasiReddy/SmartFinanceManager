import React, { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Activity,
  ArrowLeftRight,
  BookOpen,
  Calculator,
  CalendarClock,
  Download,
  FileSpreadsheet,
  FileText,
  Home,
  IndianRupee,
  Landmark,
  Menu,
  PlusCircle,
  ShieldCheck,
  UserPlus,
  Users,
} from "lucide-react";

import { useAuth } from "@/hooks/useAuth";
import { Button } from "@/components/ui/Button";
import { CustomerFormSheet } from "@/components/shared/CustomerFormSheet";
import { LoanFormSheet } from "@/components/shared/LoanFormSheet";
import { PaymentFormSheet } from "@/components/shared/PaymentFormSheet";

const MOBILE_NAV = [
  { to: "/", label: "Home", icon: Home, end: true },
  { to: "/customers", label: "Customers", icon: Users },
  { to: "/loans", label: "Loans", icon: Landmark },
  { to: "/transactions", label: "Transactions", icon: ArrowLeftRight },
  { to: "/more", label: "More", icon: Menu },
];

const DESKTOP_NAV = [
  { to: "/", label: "Dashboard", icon: Home, end: true },
  { to: "/customers", label: "Customers", icon: Users },
  { to: "/loans", label: "Loans", icon: Landmark },
  { to: "/transactions", label: "Transactions & Payments", icon: ArrowLeftRight },
  { to: "/deadlines", label: "Deadlines & Overdue", icon: CalendarClock },
  { to: "/calculator", label: "Interest Calculator", icon: Calculator },
  { to: "/cashbook", label: "Daily Cashbook", icon: BookOpen },
  { to: "/business-health", label: "Business Health", icon: Activity },
  { to: "/imports", label: "Import Existing Records", icon: FileSpreadsheet },
  { to: "/reports", label: "Reports & Exports", icon: FileText },
  { to: "/more", label: "Profile & Audit Logs", icon: ShieldCheck },
];

export function AppShell() {
  const { user, isAdmin } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [customerSheetOpen, setCustomerSheetOpen] = useState(false);
  const [loanSheetOpen, setLoanSheetOpen] = useState(false);
  const [paymentSheetOpen, setPaymentSheetOpen] = useState(false);
  const [installPrompt, setInstallPrompt] = useState(null);

  useEffect(() => {
    const handler = (e) => {
      e.preventDefault();
      setInstallPrompt(e);
    };
    window.addEventListener("beforeinstallprompt", handler);
    return () => window.removeEventListener("beforeinstallprompt", handler);
  }, []);

  const handleInstallPwa = async () => {
    if (!installPrompt) return;
    await installPrompt.prompt();
    setInstallPrompt(null);
  };

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-slate-900">
      {/* Desktop Sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 flex-col border-r border-slate-200 bg-white lg:flex">
        <div className="flex h-16 items-center gap-3 border-b border-slate-100 px-5">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-600 text-white shadow-sm">
            <IndianRupee className="h-5 w-5" />
          </div>
          <div className="min-w-0">
            <p className="truncate text-sm font-bold text-slate-900">{user?.business_name || "Smart Money Manager"}</p>
            <p className="truncate text-xs text-slate-500">{user?.full_name || user?.username}</p>
          </div>
        </div>

        <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4">
          {DESKTOP_NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors ${
                  isActive
                    ? "bg-blue-50 text-blue-700 font-semibold"
                    : "text-slate-600 hover:bg-slate-50 hover:text-slate-900"
                }`
              }
            >
              <item.icon className="h-4 w-4 shrink-0" />
              <span className="truncate">{item.label}</span>
            </NavLink>
          ))}
        </nav>

        {isAdmin && (
          <div className="border-t border-slate-100 p-3 space-y-2">
            <Button className="w-full justify-start" size="sm" onClick={() => setPaymentSheetOpen(true)}>
              <IndianRupee className="h-4 w-4" /> Record Payment
            </Button>
            <div className="grid grid-cols-2 gap-2">
              <Button variant="outline" size="sm" onClick={() => setLoanSheetOpen(true)}>
                <PlusCircle className="h-3.5 w-3.5" /> New Loan
              </Button>
              <Button variant="outline" size="sm" onClick={() => setCustomerSheetOpen(true)}>
                <UserPlus className="h-3.5 w-3.5" /> Customer
              </Button>
            </div>
          </div>
        )}
      </aside>

      {/* Main Content Area */}
      <div className="lg:pl-64">
        {/* Mobile Top Header */}
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between border-b border-slate-200/80 bg-white/95 px-4 backdrop-blur-sm lg:hidden">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-blue-600 text-white">
              <IndianRupee className="h-4 w-4" />
            </div>
            <span className="truncate text-base font-bold text-slate-900">
              {user?.business_name || "Smart Money Manager"}
            </span>
          </div>
          <div className="flex items-center gap-2">
            {installPrompt && (
              <Button size="sm" variant="outline" onClick={handleInstallPwa}>
                <Download className="h-3.5 w-3.5" /> Install
              </Button>
            )}
            <Button size="sm" variant="outline" onClick={() => navigate("/deadlines")}>
              <CalendarClock className="h-3.5 w-3.5 text-orange-600" /> Dues
            </Button>
            {isAdmin && (
              <Button size="sm" onClick={() => setPaymentSheetOpen(true)}>
                + Pay
              </Button>
            )}
          </div>
        </header>

        <main className="mx-auto max-w-6xl px-3.5 py-4 pb-safe-nav sm:px-6 sm:py-6">
          <Outlet
            context={{
              openAddCustomer: () => setCustomerSheetOpen(true),
              openNewLoan: () => setLoanSheetOpen(true),
              openRecordPayment: () => setPaymentSheetOpen(true),
            }}
          />
        </main>
      </div>

      {/* Mobile Fixed Bottom Navigation */}
      <nav
        aria-label="Mobile Navigation"
        className="fixed inset-x-0 bottom-0 z-30 border-t border-slate-200 bg-white/95 backdrop-blur-sm lg:hidden"
        style={{ paddingBottom: "env(safe-area-inset-bottom, 0px)" }}
      >
        <div className="grid grid-cols-5">
          {MOBILE_NAV.map((item) => {
            const activeMoreRoutes = ["/deadlines", "/calculator", "/cashbook", "/business-health", "/imports", "/reports", "/audit-logs", "/profile"];
            const isMoreActive = item.to === "/more" && activeMoreRoutes.some((p) => location.pathname.startsWith(p));
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `flex flex-col items-center justify-center gap-0.5 py-2 text-[11px] font-semibold transition-colors ${
                    isActive || isMoreActive ? "text-blue-600" : "text-slate-500 hover:text-slate-800"
                  }`
                }
              >
                <item.icon className="h-5 w-5" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </div>
      </nav>

      {/* Global Quick Action Sheets */}
      <CustomerFormSheet open={customerSheetOpen} onOpenChange={setCustomerSheetOpen} />
      <LoanFormSheet open={loanSheetOpen} onOpenChange={setLoanSheetOpen} />
      <PaymentFormSheet open={paymentSheetOpen} onOpenChange={setPaymentSheetOpen} />
    </div>
  );
}
