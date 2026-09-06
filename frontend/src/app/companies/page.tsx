"use client";

import Link from "next/link";
import { useState } from "react";

import { AppShell } from "@/components/app-shell";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { FormDialog, type FieldSpec } from "@/components/form-dialog";
import { Pagination } from "@/components/pagination";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge, EmptyState, Table, Td, Th } from "@/components/ui/misc";
import { Select } from "@/components/ui/select";
import { companiesApi } from "@/lib/api/resources";
import {
  AI_DOMAINS,
  COMPANY_PRIORITIES,
  COMPANY_STATUSES,
  FUNDING_STAGES,
  HIRING_STATUSES,
  SIZE_BUCKETS,
  type Company,
} from "@/lib/api/types";
import { useResourceList } from "@/lib/use-resource-list";

const FIELDS: FieldSpec[] = [
  { name: "name", label: "Name", type: "text", required: true },
  { name: "website", label: "Website", type: "url" },
  { name: "careers_url", label: "Careers URL", type: "url" },
  { name: "linkedin_url", label: "LinkedIn URL", type: "text" },
  { name: "location", label: "Location", type: "text" },
  { name: "hq_country", label: "HQ country (ISO-2)", type: "text" },
  { name: "size_bucket", label: "Size", type: "select", options: SIZE_BUCKETS, placeholder: "—" },
  { name: "funding_stage", label: "Funding stage", type: "select", options: FUNDING_STAGES },
  { name: "hiring_status", label: "Hiring status", type: "select", options: HIRING_STATUSES },
  { name: "priority", label: "Priority", type: "select", options: COMPANY_PRIORITIES },
  { name: "status", label: "Status", type: "select", options: COMPANY_STATUSES },
  { name: "has_internships", label: "Has internships", type: "checkbox" },
  { name: "ai_domains", label: "AI domains", type: "multiselect", options: AI_DOMAINS },
  { name: "notes", label: "Notes", type: "textarea" },
];

export default function CompaniesPage() {
  const list = useResourceList<Company>({ key: "companies", fetcher: companiesApi.list });
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<Company | null>(null);
  const [deleting, setDeleting] = useState<Company | null>(null);
  const [suppress, setSuppress] = useState(false);

  const rows = list.query.data?.data ?? [];

  return (
    <AppShell>
      <header className="mb-6 flex items-center justify-between">
        <h1 className="text-xl font-semibold">Companies</h1>
        <Button onClick={() => setCreating(true)}>New company</Button>
      </header>

      <div className="mb-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
        <Input
          placeholder="Search name or domain"
          defaultValue={list.q}
          onChange={(e) => list.search(e.target.value)}
        />
        <Select
          options={COMPANY_STATUSES}
          placeholder="Any status"
          onChange={(e) => list.setFilter("status", e.target.value)}
        />
        <Select
          options={COMPANY_PRIORITIES}
          placeholder="Any priority"
          onChange={(e) => list.setFilter("priority", e.target.value)}
        />
        <Select
          options={AI_DOMAINS}
          placeholder="Any AI domain"
          onChange={(e) => list.setFilter("ai_domain", e.target.value)}
        />
        <Select
          options={[
            { value: "name", label: "Name A–Z" },
            { value: "-created_at", label: "Newest" },
            { value: "-discovery_score", label: "Top score" },
          ]}
          placeholder="Sort"
          onChange={(e) => list.setSort(e.target.value || undefined)}
        />
      </div>

      {list.query.isError && <p className="text-sm text-red-500">Failed to load companies.</p>}

      {rows.length === 0 && !list.query.isLoading ? (
        <EmptyState>No companies yet. Add one to get started.</EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Name</Th>
              <Th>Domain</Th>
              <Th>Source</Th>
              <Th>Score</Th>
              <Th>Priority</Th>
              <Th>Status</Th>
              <Th>Internships</Th>
              <Th>Contacts</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {rows.map((c) => (
              <tr key={c.id}>
                <Td>
                  <Link href={`/companies/${c.id}`} className="font-medium hover:underline">
                    {c.name}
                  </Link>
                </Td>
                <Td className="text-muted-foreground">{c.domain ?? "—"}</Td>
                <Td className="text-muted-foreground">{c.first_source_key ?? "—"}</Td>
                <Td className="tabular-nums">
                  {c.discovery_score != null ? Math.round(c.discovery_score) : "—"}
                </Td>
                <Td>
                  <Badge>{c.priority}</Badge>
                </Td>
                <Td className="text-muted-foreground">{c.status}</Td>
                <Td>{c.counts?.internships ?? 0}</Td>
                <Td>{c.counts?.contacts ?? 0}</Td>
                <Td className="whitespace-nowrap text-right">
                  <button
                    className="text-xs text-muted-foreground hover:text-foreground"
                    onClick={() => setEditing(c)}
                  >
                    Edit
                  </button>
                  <button
                    className="ml-3 text-xs text-red-500 hover:text-red-600"
                    onClick={() => {
                      setSuppress(false);
                      setDeleting(c);
                    }}
                  >
                    Delete
                  </button>
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}

      {list.query.data && <Pagination meta={list.query.data.meta} onPageChange={list.setPage} />}

      {creating && (
        <FormDialog
          open
          onOpenChange={setCreating}
          title="New company"
          fields={FIELDS}
          submitLabel="Create"
          onSubmit={async (values) => {
            await companiesApi.create(list.token, values);
            await list.invalidate();
          }}
        />
      )}

      {editing && (
        <FormDialog
          open
          onOpenChange={(o) => !o && setEditing(null)}
          title={`Edit ${editing.name}`}
          fields={FIELDS}
          initial={editing as unknown as Record<string, unknown>}
          onSubmit={async (values) => {
            await companiesApi.update(list.token, editing.id, values);
            await list.invalidate();
            setEditing(null);
          }}
        />
      )}

      {deleting && (
        <ConfirmDialog
          open
          onOpenChange={(o) => !o && setDeleting(null)}
          title={`Delete ${deleting.name}?`}
          description="The company is soft-deleted and hidden from lists."
          extra={
            <label className="mt-2 flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={suppress}
                onChange={(e) => setSuppress(e.target.checked)}
              />
              Also block this domain from future outreach
            </label>
          }
          onConfirm={async () => {
            await companiesApi.remove(list.token, deleting.id, { suppress });
            await list.invalidate();
            setDeleting(null);
          }}
        />
      )}
    </AppShell>
  );
}
