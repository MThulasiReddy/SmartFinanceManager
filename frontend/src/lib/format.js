export function formatINR(amount, includeDecimals = true) {
  const num = Number(amount ?? 0);
  if (Number.isNaN(num)) return "₹0.00";
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: includeDecimals ? 2 : 0,
    maximumFractionDigits: includeDecimals ? 2 : 0,
  }).format(num);
}

export function formatShortINR(amount) {
  const num = Number(amount ?? 0);
  if (Number.isNaN(num)) return "₹0";
  if (Math.abs(num) >= 10000000) return `₹${(num / 10000000).toFixed(2)}Cr`;
  if (Math.abs(num) >= 100000) return `₹${(num / 100000).toFixed(2)}L`;
  if (Math.abs(num) >= 1000) return `₹${(num / 1000).toFixed(1)}K`;
  return formatINR(num, false);
}

export function formatDate(dateStr) {
  if (!dateStr) return "-";
  const d = new Date(dateStr.includes("T") ? dateStr : `${dateStr}T00:00:00`);
  if (Number.isNaN(d.getTime())) return dateStr;
  return d.toLocaleDateString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

export function formatDateNumeric(dateStr) {
  if (!dateStr) return "-";
  const raw = String(dateStr).split("T")[0];
  const parts = raw.split("-");
  if (parts.length !== 3) return raw;
  return `${parts[2]}-${parts[1]}-${parts[0]}`;
}

export function todayISO() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function getLoanStatusTone(status) {
  switch (status) {
    case "ACTIVE":
      return "bg-blue-50 text-blue-700 border-blue-200";
    case "DUE_SOON":
      return "bg-amber-50 text-amber-800 border-amber-300";
    case "MATURED":
      return "bg-purple-50 text-purple-800 border-purple-300";
    case "RENEWED":
      return "bg-indigo-50 text-indigo-700 border-indigo-200";
    case "PARTIALLY_REPAID":
      return "bg-amber-50 text-amber-700 border-amber-200";
    case "OVERDUE":
      return "bg-red-50 text-red-700 border-red-200";
    case "CLOSED":
      return "bg-emerald-50 text-emerald-700 border-emerald-200";
    case "CANCELLED":
      return "bg-slate-100 text-slate-600 border-slate-200";
    default:
      return "bg-slate-100 text-slate-700 border-slate-200";
  }
}

export function addMonthsISO(dateStr, months) {
  if (!dateStr || !months) return "";
  const [y, m, d] = dateStr.split("-").map(Number);
  if (!y || !m || !d) return "";
  const totalMonths = m - 1 + Number(months);
  const ny = y + Math.floor(totalMonths / 12);
  const nm = (totalMonths % 12) + 1;
  const maxDay = new Date(ny, nm, 0).getDate();
  const nd = Math.min(d, maxDay);
  return `${ny}-${String(nm).padStart(2, "0")}-${String(nd).padStart(2, "0")}`;
}

export function getTrustScoreMeta(score) {
  const s = Number(score ?? 75);
  if (s >= 90) return { label: "Excellent", tone: "bg-emerald-50 text-emerald-700 border-emerald-200", bar: "bg-emerald-600" };
  if (s >= 75) return { label: "Good", tone: "bg-blue-50 text-blue-700 border-blue-200", bar: "bg-blue-600" };
  if (s >= 50) return { label: "Average", tone: "bg-amber-50 text-amber-700 border-amber-200", bar: "bg-amber-500" };
  if (s >= 30) return { label: "Risky", tone: "bg-orange-50 text-orange-700 border-orange-200", bar: "bg-orange-600" };
  return { label: "Very Risky", tone: "bg-red-50 text-red-700 border-red-200", bar: "bg-red-600" };
}
