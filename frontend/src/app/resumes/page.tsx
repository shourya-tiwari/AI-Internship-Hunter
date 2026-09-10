"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { Badge, EmptyState, Table, Td, Th } from "@/components/ui/misc";
import { ApiError } from "@/lib/api";
import { RESUME_KEYS, resumesApi } from "@/lib/api/outreach";
import { useAuth } from "@/lib/auth";

export default function ResumesPage() {
  const { token } = useAuth();
  const qc = useQueryClient();
  const [key, setKey] = useState(RESUME_KEYS[0]);
  const [label, setLabel] = useState("");
  const [tags, setTags] = useState("");
  const [isDefault, setIsDefault] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);

  const resumes = useQuery({
    queryKey: ["resumes"],
    queryFn: () => resumesApi.list(token),
    enabled: Boolean(token),
  });

  const upload = useMutation({
    mutationFn: () => {
      if (!file) throw new Error("choose a file");
      return resumesApi.upload(token, {
        file,
        key,
        label: label || key,
        tags,
        is_default: isDefault,
      });
    },
    onSuccess: () => {
      setFile(null);
      setLabel("");
      setTags("");
      setIsDefault(false);
      setError(null);
      void qc.invalidateQueries({ queryKey: ["resumes"] });
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : String(e)),
  });

  const remove = useMutation({
    mutationFn: (id: string) => resumesApi.remove(token, id),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["resumes"] }),
    onError: (e) => setError(e instanceof ApiError ? e.message : String(e)),
  });

  const rows = resumes.data ?? [];

  return (
    <AppShell>
      <h1 className="mb-1 text-xl font-semibold">Resumes</h1>
      <p className="mb-6 text-sm text-muted-foreground">
        The outreach matcher maps a company&apos;s AI domains + tech stack to one of these keys; the{" "}
        <strong>default</strong> is used when nothing matches.
      </p>

      <div className="mb-8 grid gap-3 rounded-lg border border-border p-4 sm:grid-cols-2">
        <label className="text-sm">
          Key
          <select
            className="mt-1 w-full rounded border border-border bg-background px-2 py-1"
            value={key}
            onChange={(e) => setKey(e.target.value)}
          >
            {RESUME_KEYS.map((k) => (
              <option key={k} value={k}>
                {k}
              </option>
            ))}
          </select>
        </label>
        <label className="text-sm">
          Label
          <input
            className="mt-1 w-full rounded border border-border bg-background px-2 py-1"
            value={label}
            onChange={(e) => setLabel(e.target.value)}
            placeholder={key}
          />
        </label>
        <label className="text-sm">
          Tags (comma-separated)
          <input
            className="mt-1 w-full rounded border border-border bg-background px-2 py-1"
            value={tags}
            onChange={(e) => setTags(e.target.value)}
          />
        </label>
        <label className="text-sm">
          File (PDF, ≤5 MB)
          <input
            type="file"
            className="mt-1 w-full text-sm"
            accept=".pdf,.doc,.docx"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={isDefault}
            onChange={(e) => setIsDefault(e.target.checked)}
          />
          Set as default resume
        </label>
        <div className="flex items-end">
          <Button onClick={() => upload.mutate()} disabled={upload.isPending || !file}>
            {upload.isPending ? "Uploading…" : "Upload resume"}
          </Button>
        </div>
        {error && <p className="text-sm text-red-500 sm:col-span-2">{error}</p>}
      </div>

      {!resumes.isLoading && rows.length === 0 ? (
        <EmptyState>No resumes uploaded yet.</EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Key</Th>
              <Th>Label</Th>
              <Th>File</Th>
              <Th>Tags</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <Td className="font-medium">
                  {r.key}
                  {r.is_default && <Badge className="ml-2">default</Badge>}
                </Td>
                <Td>{r.label}</Td>
                <Td className="text-muted-foreground">
                  {r.file_name}
                  {r.size_bytes ? ` · ${Math.round(r.size_bytes / 1024)} KB` : ""}
                </Td>
                <Td className="text-muted-foreground">{r.tags.join(", ") || "—"}</Td>
                <Td className="text-right">
                  <button
                    className="text-xs text-red-500 hover:underline"
                    onClick={() => remove.mutate(r.id)}
                    disabled={remove.isPending}
                  >
                    Delete
                  </button>
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
    </AppShell>
  );
}
