import React, { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Eye, EyeOff, IndianRupee, Lock } from "lucide-react";

import { Button } from "@/components/ui/Button";
import { Card, CardContent } from "@/components/ui/Card";
import { Field, Input } from "@/components/ui/Input";
import { useToast } from "@/components/ui/Toast";
import { useAuth } from "@/hooks/useAuth";
import { extractErrorMessage } from "@/lib/api";

const loginSchema = z.object({
  username: z.string().min(1, "Username or mobile number is required"),
  password: z.string().min(1, "Password is required"),
});

export default function LoginPage() {
  const { login } = useAuth();
  const { showToast } = useToast();
  const [showPwd, setShowPwd] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm({
    resolver: zodResolver(loginSchema),
    defaultValues: { username: "", password: "" },
  });

  const onLogin = async (values) => {
    setSubmitting(true);
    try {
      const signedInUser = await login(values);
      showToast(`Welcome, ${signedInUser.full_name || signedInUser.username}!`);
    } catch (err) {
      showToast(extractErrorMessage(err, "Invalid credentials."), "error");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col justify-center bg-[#F8FAFC] px-4 py-8">
      <div className="mx-auto w-full max-w-md space-y-6">
        <div className="text-center">
          <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-blue-600 text-white shadow-md">
            <IndianRupee className="h-7 w-7" />
          </div>
          <h1 className="mt-4 text-2xl font-extrabold tracking-tight text-slate-900">
            Smart Money Manager
          </h1>
          <p className="mt-1 text-sm text-slate-500">
            Sign in with your administrator username or customer mobile number
          </p>
        </div>

        <Card>
          <CardContent>
            <form onSubmit={handleSubmit(onLogin)} className="space-y-4">
              <Field label="Username or Mobile Number" required error={errors.username?.message}>
                <Input
                  autoComplete="username"
                  autoCapitalize="none"
                  placeholder="Admin username or 10-digit mobile"
                  {...register("username")}
                />
              </Field>

              <Field label="Password" required error={errors.password?.message}>
                <div className="relative">
                  <Input
                    type={showPwd ? "text" : "password"}
                    autoComplete="current-password"
                    placeholder="Enter password"
                    className="pr-11"
                    {...register("password")}
                  />
                  <button
                    type="button"
                    onClick={() => setShowPwd((s) => !s)}
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700"
                    aria-label="Toggle password visibility"
                  >
                    {showPwd ? <EyeOff className="h-5 w-5" /> : <Eye className="h-5 w-5" />}
                  </button>
                </div>
              </Field>

              <Button type="submit" size="lg" className="w-full" loading={submitting}>
                <Lock className="h-4 w-4" /> Sign In
              </Button>
            </form>
          </CardContent>
        </Card>

        <p className="text-center text-xs text-slate-400">
          Customers sign in using the mobile number &amp; password configured by the administrator
        </p>
      </div>
    </div>
  );
}
