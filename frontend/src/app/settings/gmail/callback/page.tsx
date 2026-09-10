"use client";

import { useMutation } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect } from "react";

import { AppShell } from "@/components/app-shell";
import { ApiError } from "@/lib/api";
import { gmailApi } from "@/lib/api/email-queue";
import { useAuth } from "@/lib/auth";

function Callback() {
  const { token } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const code = params.get("code");
  const state = params.get("state") ?? undefined;
  const error = params.get("error");

  const connect = useMutation({
    mutationFn: () => gmailApi.connect(token, code as string, state),
    onSuccess: () => setTimeout(() => router.replace("/queue"), 800),
  });

  useEffect(() => {
    if (code && token && connect.isIdle) connect.mutate();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [code, token]);

  return (
    <AppShell>
      <h1 className="mb-2 text-xl font-semibold">Connecting Gmail…</h1>
      {error && <p className="text-sm text-red-500">Google returned an error: {error}</p>}
      {!code && !error && (
        <p className="text-sm text-muted-foreground">Missing authorization code.</p>
      )}
      {connect.isPending && <p className="text-sm text-muted-foreground">Exchanging token…</p>}
      {connect.isSuccess && (
        <p className="text-sm text-green-600 dark:text-green-400">
          Connected. Redirecting to the send queue…
        </p>
      )}
      {connect.isError && (
        <p className="text-sm text-red-500">
          {connect.error instanceof ApiError ? connect.error.message : "Connection failed."}
        </p>
      )}
    </AppShell>
  );
}

export default function GmailCallbackPage() {
  return (
    <Suspense fallback={null}>
      <Callback />
    </Suspense>
  );
}
