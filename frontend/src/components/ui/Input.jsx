import React from "react";
import { cn } from "./cn";

export function Field({ label, error, hint, required, children, className }) {
  return (
    <div className={cn("space-y-1.5", className)}>
      {label && (
        <label className="block text-xs font-semibold uppercase tracking-wide text-slate-600">
          {label} {required && <span className="text-red-600">*</span>}
        </label>
      )}
      {children}
      {error ? (
        <p className="text-xs font-medium text-red-600">{error}</p>
      ) : hint ? (
        <p className="text-xs text-slate-500">{hint}</p>
      ) : null}
    </div>
  );
}

export const Input = React.forwardRef(({ className, prefix, onWheel, ...props }, ref) => {
  const handleWheel = (e) => {
    if (props.type === "number") {
      e.currentTarget.blur();
    }
    if (onWheel) onWheel(e);
  };

  if (prefix) {
    return (
      <div className="relative flex items-center">
        <span className="pointer-events-none absolute left-3.5 text-base font-semibold text-slate-500">
          {prefix}
        </span>
        <input
          ref={ref}
          onWheel={handleWheel}
          className={cn(
            "h-12 w-full rounded-xl border border-slate-200 bg-white pl-9 pr-3.5 text-base text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20",
            className
          )}
          {...props}
        />
      </div>
    );
  }
  return (
    <input
      ref={ref}
      onWheel={handleWheel}
      className={cn(
        "h-12 w-full rounded-xl border border-slate-200 bg-white px-3.5 text-base text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20",
        className
      )}
      {...props}
    />
  );
});
Input.displayName = "Input";

export const Select = React.forwardRef(({ className, children, ...props }, ref) => (
  <select
    ref={ref}
    className={cn(
      "h-12 w-full rounded-xl border border-slate-200 bg-white px-3.5 text-base text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20",
      className
    )}
    {...props}
  >
    {children}
  </select>
));
Select.displayName = "Select";

export const Textarea = React.forwardRef(({ className, ...props }, ref) => (
  <textarea
    ref={ref}
    className={cn(
      "min-h-[88px] w-full rounded-xl border border-slate-200 bg-white p-3.5 text-base text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20",
      className
    )}
    {...props}
  />
));
Textarea.displayName = "Textarea";
