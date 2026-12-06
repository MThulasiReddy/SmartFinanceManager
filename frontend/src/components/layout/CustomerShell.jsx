import React from "react";
import { NavLink, Outlet } from "react-router-dom";
import { Calculator, IndianRupee, Landmark, User } from "lucide-react";

import { useAuth } from "@/hooks/useAuth";

const CUSTOMER_NAV = [
  { to: "/", label: "My Dues", icon: Landmark, end: true },
  { to: "/calculator", label: "Calculator", icon: Calculator },
  { to: "/account", label: "Account", icon: User },
];

export function CustomerShell() {
  const { user } = useAuth();

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-slate-900">
      {/* Desktop Sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 flex-col border-r border-slate-200 bg-white lg:flex">
        <div className="flex h-16 items-center gap-3 border-b border-slate-100 px-5">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-600 text-white shadow-sm">
            <IndianRupee className="h-5 w-5" />
          </div>
          <div className="min-w-0">
            <p className="truncate text-sm font-bold text-slate-900">Smart Money Manager</p>
            <p className="truncate text-xs text-slate-500">Customer Portal</p>
          </div>
        </div>

        <nav className="flex-1 space-y-1 px-3 py-4">
          {CUSTOMER_NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors ${
                  isActive ? "bg-blue-50 text-blue-700 font-semibold" : "text-slate-600 hover:bg-slate-50"
                }`
              }
            >
              <item.icon className="h-4 w-4 shrink-0" />
              <span>{item.label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="border-t border-slate-100 p-4 text-xs text-slate-500">
          <p className="font-semibold text-slate-800">{user?.full_name}</p>
          <p>{user?.customer_code || user?.username}</p>
        </div>
      </aside>

      <div className="lg:pl-64">
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between border-b border-slate-200/80 bg-white/95 px-4 backdrop-blur-sm lg:hidden">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-600 text-white">
              <IndianRupee className="h-4 w-4" />
            </div>
            <div>
              <p className="text-sm font-bold text-slate-900 leading-tight">{user?.full_name || "My Account"}</p>
              <p className="text-[11px] text-slate-500 leading-tight">{user?.customer_code || "Customer Portal"}</p>
            </div>
          </div>
        </header>

        <main className="mx-auto max-w-4xl px-3.5 py-4 pb-safe-nav sm:px-6 sm:py-6">
          <Outlet />
        </main>
      </div>

      {/* Mobile Fixed Bottom Nav */}
      <nav
        aria-label="Customer Navigation"
        className="fixed inset-x-0 bottom-0 z-30 border-t border-slate-200 bg-white/95 backdrop-blur-sm lg:hidden"
        style={{ paddingBottom: "env(safe-area-inset-bottom, 0px)" }}
      >
        <div className="grid grid-cols-3">
          {CUSTOMER_NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `flex flex-col items-center justify-center gap-0.5 py-2 text-[11px] font-semibold ${
                  isActive ? "text-blue-600" : "text-slate-500"
                }`
              }
            >
              <item.icon className="h-5 w-5" />
              <span>{item.label}</span>
            </NavLink>
          ))}
        </div>
      </nav>
    </div>
  );
}
