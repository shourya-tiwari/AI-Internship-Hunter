"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { AppShell } from "@/components/app-shell";
import { Dialog } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/input";
import { Badge, EmptyState, Table, Td, Th } from "@/components/ui/misc";
import { Button } from "@/components/ui/button";
import { pipelineApi, type ProviderInfo } from "@/lib/api/pipeline";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export default function ProvidersPage() {
  const { token } = useAuth();
  const [editing, setEditing] = useState<ProviderInfo | null>(null);

  const providers = useQuery({
    queryKey: ["providers"],
    queryFn: () => pipelineApi.listProviders(token),
    enabled: Boolean(token),
  });

  async function toggle(p: ProviderInfo) {
    await pipelineApi.patchProvider(token, p.key, { enabled: !p.enabled });
    await providers.refetch();
  }

  const rows = providers.data ?? [];

  return (
    <AppShell>
      <header className="mb-2">
        <h1 className="text-xl font-semibold">Discovery providers</h1>
        <p className="text-sm text-muted-foreground">
          Enable the sources you want and give each the config it needs. The daily discovery run
          uses every enabled, configured provider.
        </p>
      </header>

      {rows.length === 0 && !providers.isLoading ? (
        <EmptyState>No providers registered.</EmptyState>
      ) : (
        <Table className="mt-4">
          <thead>
            <tr>
              <Th>Provider</Th>
              <Th>Kind</Th>
              <Th>Enabled</Th>
              <Th>Configured</Th>
              <Th>Last run</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {rows.map((p) => (
              <tr key={p.key}>
                <Td className="font-mono">{p.key}</Td>
                <Td className="text-muted-foreground">{p.kind}</Td>
                <Td>
                  <button
                    onClick={() => toggle(p)}
                    className={`rounded-full px-2 py-0.5 text-xs ${
                      p.enabled ? "bg-green-100 text-green-800" : "bg-muted text-muted-foreground"
                    }`}
                  >
                    {p.enabled ? "enabled" : "disabled"}
                  </button>
                </Td>
                <Td>
                  {p.requires_config.length === 0 ? (
                    <span className="text-muted-foreground">n/a</span>
                  ) : p.configured ? (
                    <Badge className="bg-green-100 text-green-800">yes</Badge>
                  ) : (
                    <Badge className="bg-amber-100 text-amber-800">
                      needs {p.requires_config.join(", ")}
                    </Badge>
                  )}
                </Td>
                <Td className="text-muted-foreground">
                  {p.last_run ? `${p.last_run.status}` : "—"}
                </Td>
                <Td className="text-right">
                  <button
                    className="text-xs text-muted-foreground hover:text-foreground"
                    onClick={() => setEditing(p)}
                  >
                    Config
                  </button>
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}

      {editing && (
        <ConfigDialog
          provider={editing}
          onClose={() => setEditing(null)}
          onSaved={async () => {
            await providers.refetch();
            setEditing(null);
          }}
          save={(config) => pipelineApi.patchProvider(token, editing.key, { config })}
        />
      )}
    </AppShell>
  );
}

function ConfigDialog({
  provider,
  onClose,
  onSaved,
  save,
}: {
  provider: ProviderInfo;
  onClose: () => void;
  onSaved: () => Promise<void>;
  save: (config: Record<string, unknown>) => Promise<unknown>;
}) {
  const [text, setText] = useState(JSON.stringify(provider.config, null, 2));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit() {
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(text || "{}");
    } catch {
      setError("Not valid JSON");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await save(parsed);
      await onSaved();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Save failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={`${provider.key} config`}
      description={
        provider.requires_config.length
          ? `Required keys: ${provider.requires_config.join(", ")}`
          : "This provider takes optional config."
      }
    >
      <Textarea
        className="min-h-48 font-mono text-xs"
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      {error && <p className="mt-2 text-sm text-red-500">{error}</p>}
      <div className="mt-4 flex justify-end gap-2">
        <Button variant="outline" onClick={onClose}>
          Cancel
        </Button>
        <Button onClick={submit} disabled={busy}>
          {busy ? "Saving…" : "Save"}
        </Button>
      </div>
    </Dialog>
  );
}
