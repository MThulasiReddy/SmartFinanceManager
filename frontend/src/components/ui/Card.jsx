import React from "react";
import { cn } from "./cn";

export function Card({ className, children, ...props }) {
  return (
    <div
      className={cn("rounded-2xl border border-slate-200/80 bg-white shadow-card", className)}
      {...props}
    >
      {children}
    </div>
  );
}

export function CardHeader({ className, children }) {
  return <div className={cn("px-4 pt-4 pb-2 sm:px-5 sm:pt-5", className)}>{children}</div>;
}

export function CardContent({ className, children }) {
  return <div className={cn("p-4 sm:p-5", className)}>{children}</div>;
}

export function Badge({ className, children }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold",
        className
      )}
    >
      {children}
    </span>
  );
}
