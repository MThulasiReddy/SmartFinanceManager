import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";

import { Badge, Card, CardContent } from "@/components/ui/Card";
import { Input, Select } from "@/components/ui/Input";
import { CardSkeleton } from "@/components/ui/Skeleton";
import { useDebounce } from "@/hooks/useDebounce";
import { formatDate } from "@/lib/format";
import { financeModulesService } from "@/services/financeModulesService";

export default function AuditLogsPage() {
  const [search, setSearch] = useState("");
  const debouncedSearch = useDebounce(search, 250);
  const [action, setAction] = useState("");

  const { data, isLoading } = useQuery({
    queryKey: ["audit-logs", debouncedSearch, action],
    queryFn: () =>
      financeModulesService.listAuditLogs({
        search: debouncedSearch || undefined,
        action: action || undefined,
      }),
  });

  const logs = data?.results || [];

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-extrabold text-slate-900">Audit Trail</h1>
        <p className="text-xs text-slate-500">Immutable record of logins, financial changes, reversals &amp; imports</p>
      </div>

      <Card>
        <CardContent className="p-3 grid grid-cols-1 gap-2 sm:grid-cols-3">
          <div className="relative sm:col-span-2">
            <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <Input className="pl-10" placeholder="Search entity, user, description..." value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          <Select className="h-12" value={action} onChange={(e) => setAction(e.target.value)}>
            <option value="">All Actions</option>
            <option value="CREATE">Create</option>
            <option value="UPDATE">Update</option>
            <option value="REVERSE">Reverse</option>
            <option value="ADJUST">Adjust</option>
            <option value="IMPORT">Import</option>
            <option value="REMINDER_SHARE">Reminder Share</option>
            <option value="EXPORT">Export</option>
            <option value="LOGIN">Login</option>
          </Select>
        </CardContent>
      </Card>

      {isLoading ? (
        <CardSkeleton count={5} />
      ) : (
        <div className="space-y-2">
          {logs.map((log) => (
            <Card key={log.id}>
              <CardContent className="p-3.5 space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Badge className="border-slate-200 bg-slate-100 text-slate-800">{log.action}</Badge>
                    <span className="text-xs font-bold text-slate-700">{log.entity_type}</span>
                  </div>
                  <span className="text-[11px] text-slate-400">{formatDate(log.created_at)}</span>
                </div>
                <p className="text-xs text-slate-800">{log.description}</p>
                <p className="text-[11px] text-slate-500">By {log.actor_name || log.actor_username}</p>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
