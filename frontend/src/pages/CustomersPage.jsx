import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { ChevronRight, Phone, Search, UserPlus, Users } from "lucide-react";

import { Badge, Card, CardContent } from "@/components/ui/Card";
import { Button } from "@/components/ui/Button";
import { Input, Select } from "@/components/ui/Input";
import { CardSkeleton, EmptyState } from "@/components/ui/Skeleton";
import { CustomerFormSheet } from "@/components/shared/CustomerFormSheet";
import { useAuth } from "@/hooks/useAuth";
import { useDebounce } from "@/hooks/useDebounce";
import { formatDate, formatINR, getTrustScoreMeta } from "@/lib/format";
import { customerService } from "@/services/customerService";

export default function CustomersPage() {
  const { isAdmin } = useAuth();
  const navigate = useNavigate();

  const [search, setSearch] = useState("");
  const debouncedSearch = useDebounce(search, 250);
  const [statusFilter, setStatusFilter] = useState("");
  const [trustFilter, setTrustFilter] = useState("");
  const [ordering, setOrdering] = useState("-outstanding_principal");
  const [page, setPage] = useState(1);
  const [addOpen, setAddOpen] = useState(false);

  const { data, isLoading } = useQuery({
    queryKey: ["customers", debouncedSearch, statusFilter, trustFilter, ordering, page],
    queryFn: () =>
      customerService.list({
        search: debouncedSearch || undefined,
        status: statusFilter || undefined,
        trust_category: trustFilter || undefined,
        ordering,
        page,
      }),
  });

  const customers = data?.results || [];
  const totalCount = data?.count ?? customers.length;

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-extrabold text-slate-900">Customers</h1>
          <p className="text-xs text-slate-500">{totalCount} total borrower profiles</p>
        </div>
        {isAdmin && (
          <Button onClick={() => setAddOpen(true)}>
            <UserPlus className="h-4 w-4" /> Add
          </Button>
        )}
      </div>

      {/* Search & Filter Controls */}
      <Card>
        <CardContent className="p-3 space-y-2.5">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <Input
              placeholder="Search name, mobile, or Customer ID (CUST0001)..."
              className="pl-10"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
          </div>

          <div className="grid grid-cols-3 gap-2">
            <Select
              className="h-10 text-xs"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All Status</option>
              <option value="ACTIVE">Active</option>
              <option value="INACTIVE">Inactive</option>
              <option value="BLOCKED">Blocked</option>
            </Select>

            <Select
              className="h-10 text-xs"
              value={trustFilter}
              onChange={(e) => {
                setTrustFilter(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All Trust</option>
              <option value="EXCELLENT">Excellent (90+)</option>
              <option value="GOOD">Good (75-89)</option>
              <option value="AVERAGE">Average (50-74)</option>
              <option value="RISKY">Risky (30-49)</option>
              <option value="VERY_RISKY">Very Risky (&lt;30)</option>
            </Select>

            <Select
              className="h-10 text-xs"
              value={ordering}
              onChange={(e) => {
                setOrdering(e.target.value);
                setPage(1);
              }}
            >
              <option value="-outstanding_principal">Highest Balance</option>
              <option value="nearest_deadline">Nearest Due Date</option>
              <option value="-trust_score">Highest Trust</option>
              <option value="trust_score">Lowest Trust</option>
              <option value="full_name">Name A-Z</option>
            </Select>
          </div>
        </CardContent>
      </Card>

      {isLoading ? (
        <CardSkeleton count={5} />
      ) : customers.length === 0 ? (
        <EmptyState
          icon={Users}
          title="No customers found"
          description="Register a new borrower or adjust your search and filter criteria."
          action={
            isAdmin ? (
              <Button onClick={() => setAddOpen(true)}>
                <UserPlus className="h-4 w-4" /> Add Customer
              </Button>
            ) : null
          }
        />
      ) : (
        <div className="space-y-2.5">
          {customers.map((c) => {
            const trustMeta = getTrustScoreMeta(c.trust_score);
            return (
              <Card
                key={c.id}
                className="cursor-pointer transition-colors hover:border-blue-300 active:bg-slate-50"
                onClick={() => navigate(`/customers/${c.id}`)}
              >
                <CardContent className="p-4">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <h3 className="truncate text-base font-bold text-slate-900">{c.full_name}</h3>
                        <span className="shrink-0 rounded-md bg-slate-100 px-1.5 py-0.5 text-[11px] font-semibold text-slate-600">
                          {c.customer_code}
                        </span>
                      </div>
                      <p className="mt-0.5 flex items-center gap-1.5 text-xs text-slate-500">
                        <Phone className="h-3.5 w-3.5" />
                        {c.primary_mobile || "No mobile"}
                        {c.contacts?.length > 1 && (
                          <span className="text-blue-600">+{c.contacts.length - 1} more</span>
                        )}
                      </p>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <Badge className={trustMeta.tone}>
                        {c.trust_score} • {trustMeta.label}
                      </Badge>
                      <ChevronRight className="h-4 w-4 text-slate-400" />
                    </div>
                  </div>

                  <div className="mt-3 grid grid-cols-3 gap-2 rounded-xl bg-slate-50 p-2.5 text-xs">
                    <div>
                      <span className="text-slate-500">Pending Principal</span>
                      <p className="mt-0.5 font-bold text-slate-900">{formatINR(c.outstanding_principal)}</p>
                    </div>
                    <div>
                      <span className="text-slate-500">Active Loans</span>
                      <p className="mt-0.5 font-bold text-slate-900">{c.active_loans_count}</p>
                    </div>
                    <div>
                      <span className="text-slate-500">Next Due</span>
                      <p className="mt-0.5 font-semibold text-slate-800">
                        {c.nearest_deadline ? formatDate(c.nearest_deadline) : "-"}
                      </p>
                    </div>
                  </div>
                </CardContent>
              </Card>
            );
          })}

          {(data?.previous || data?.next) && (
            <div className="flex items-center justify-between pt-2">
              <Button variant="outline" size="sm" disabled={!data?.previous} onClick={() => setPage((p) => Math.max(1, p - 1))}>
                Previous
              </Button>
              <span className="text-xs font-medium text-slate-500">Page {page}</span>
              <Button variant="outline" size="sm" disabled={!data?.next} onClick={() => setPage((p) => p + 1)}>
                Next
              </Button>
            </div>
          )}
        </div>
      )}

      <CustomerFormSheet open={addOpen} onOpenChange={setAddOpen} />
    </div>
  );
}
