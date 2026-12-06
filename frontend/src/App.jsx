import React, { Suspense, lazy } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { AppShell } from "@/components/layout/AppShell";
import { CustomerShell } from "@/components/layout/CustomerShell";
import { CardSkeleton } from "@/components/ui/Skeleton";
import { ToastProvider } from "@/components/ui/Toast";
import { AuthProvider, useAuth } from "@/hooks/useAuth";

const LoginPage = lazy(() => import("@/pages/LoginPage"));
const DashboardPage = lazy(() => import("@/pages/DashboardPage"));
const CustomersPage = lazy(() => import("@/pages/CustomersPage"));
const CustomerDetailPage = lazy(() => import("@/pages/CustomerDetailPage"));
const LoansPage = lazy(() => import("@/pages/LoansPage"));
const LoanDetailPage = lazy(() => import("@/pages/LoanDetailPage"));
const TransactionsPage = lazy(() => import("@/pages/TransactionsPage"));
const DeadlinesPage = lazy(() => import("@/pages/DeadlinesPage"));
const InterestCalculatorPage = lazy(() => import("@/pages/InterestCalculatorPage"));
const CashbookPage = lazy(() => import("@/pages/CashbookPage"));
const BusinessHealthPage = lazy(() => import("@/pages/BusinessHealthPage"));
const ImportRecordsPage = lazy(() => import("@/pages/ImportRecordsPage"));
const ReportsPage = lazy(() => import("@/pages/ReportsPage"));
const AuditLogsPage = lazy(() => import("@/pages/AuditLogsPage"));
const ProfilePage = lazy(() => import("@/pages/ProfilePage"));
const MorePage = lazy(() => import("@/pages/MorePage"));
const CustomerPortalPage = lazy(() => import("@/pages/CustomerPortalPage"));

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 20_000,
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

function PageLoader() {
  return (
    <div className="p-4">
      <CardSkeleton count={3} />
    </div>
  );
}

function AppRoutes() {
  const { user, loading, isCustomer } = useAuth();

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F8FAFC]">
        <div className="h-10 w-10 animate-spin rounded-full border-4 border-blue-600 border-t-transparent" />
      </div>
    );
  }

  if (!user) {
    return (
      <Suspense fallback={<PageLoader />}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="*" element={<Navigate to="/login" replace />} />
        </Routes>
      </Suspense>
    );
  }

  // Strictly isolated Customer Portal for CUSTOMER accounts
  if (isCustomer) {
    return (
      <Suspense fallback={<PageLoader />}>
        <Routes>
          <Route element={<CustomerShell />}>
            <Route path="/" element={<CustomerPortalPage />} />
            <Route path="/calculator" element={<InterestCalculatorPage />} />
            <Route path="/account" element={<ProfilePage />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    );
  }

  return (
    <Suspense fallback={<PageLoader />}>
      <Routes>
        <Route element={<AppShell />}>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/customers" element={<CustomersPage />} />
          <Route path="/customers/:id" element={<CustomerDetailPage />} />
          <Route path="/loans" element={<LoansPage />} />
          <Route path="/loans/:id" element={<LoanDetailPage />} />
          <Route path="/transactions" element={<TransactionsPage />} />
          <Route path="/deadlines" element={<DeadlinesPage />} />
          <Route path="/calculator" element={<InterestCalculatorPage />} />
          <Route path="/cashbook" element={<CashbookPage />} />
          <Route path="/business-health" element={<BusinessHealthPage />} />
          <Route path="/imports" element={<ImportRecordsPage />} />
          <Route path="/reports" element={<ReportsPage />} />
          <Route path="/audit-logs" element={<AuditLogsPage />} />
          <Route path="/profile" element={<ProfilePage />} />
          <Route path="/more" element={<MorePage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <AuthProvider>
          <BrowserRouter>
            <AppRoutes />
          </BrowserRouter>
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>
  );
}
