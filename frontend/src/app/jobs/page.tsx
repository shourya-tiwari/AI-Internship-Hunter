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
import { jobsApi } from "@/lib/api/resources";
import { EMPLOYMENT_TYPES, JOB_STATUSES, type Job } from "@/lib/api/types";
import { useCompanyOptions } from "@/lib/use-company-options";
import { useResourceList } from "@/lib/use-resource-list";

function fields(companyOptions: { value: string; label: string }[]): FieldSpec[] {
  return [
    {
      name: "company_id",
      label: "Company",
      type: "select",
      options: companyOptions,
      placeholder: "Select a company",
    },
    { name: "title", label: "Title", type: "text", required: true },
    { name: "url", label: "Posting URL", type: "url", required: true },
    { name: "location", label: "Location", type: "text" },
    {
      name: "employment_type",
      label: "Employment type",
      type: "select",
      options: EMPLOYMENT_TYPES,
      placeholder: "—",
    },
    { name: "is_remote", label: "Remote", type: "checkbox" },
    { name: "is_internship", label: "Internship (overrides auto-classify)", type: "checkbox" },
    { name: "is_early_career", label: "Early career (overrides auto-classify)", type: "checkbox" },
    { name: "status", label: "Status", type: "select", options: JOB_STATUSES },
    { name: "description", label: "Description", type: "textarea" },
  ];
}

export default function JobsPage() {
  const list = useResourceList<Job>({ key: "jobs", fetcher: jobsApi.list });
  const { options } = useCompanyOptions();
  const companyName = (id: string) => options.find((o) => o.value === id)?.label ?? "—";

  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<Job | null>(null);
  const [deleting, setDeleting] = useState<Job | null>(null);

  const rows = list.query.data?.data ?? [];

  return (
    <AppShell>
      <header className="mb-6 flex items-center justify-between">
        <h1 className="text-xl font-semibold">Jobs &amp; internships</h1>
        <Button onClick={() => setCreating(true)}>New job</Button>
      </header>

      <div className="mb-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        <Input
          placeholder="Search title"
          defaultValue={list.q}
          onChange={(e) => list.search(e.target.value)}
        />
        <Select
          options={[
            { value: "true", label: "Internships only" },
            { value: "false", label: "Non-internships" },
          ]}
          placeholder="Any type"
          onChange={(e) => list.setFilter("is_internship", e.target.value)}
        />
        <Select
          options={[
            { value: "true", label: "Early career" },
            { value: "false", label: "Not early career" },
          ]}
          placeholder="Any level"
          onChange={(e) => list.setFilter("is_early_career", e.target.value)}
        />
        <Select
          options={JOB_STATUSES}
          placeholder="Any status"
          onChange={(e) => list.setFilter("status", e.target.value)}
        />
      </div>

      {rows.length === 0 && !list.query.isLoading ? (
        <EmptyState>No jobs yet.</EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Title</Th>
              <Th>Company</Th>
              <Th>Type</Th>
              <Th>Status</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {rows.map((j) => (
              <tr key={j.id}>
                <Td className="font-medium">
                  <a href={j.url} target="_blank" rel="noreferrer" className="hover:underline">
                    {j.title}
                  </a>
                  {j.is_internship && <Badge className="ml-2">internship</Badge>}
                  {!j.is_internship && j.is_early_career && (
                    <Badge className="ml-2">early career</Badge>
                  )}
                </Td>
                <Td className="text-muted-foreground">
                  <Link href={`/companies/${j.company_id}`} className="hover:underline">
                    {companyName(j.company_id)}
                  </Link>
                </Td>
                <Td className="text-muted-foreground">{j.employment_type ?? "—"}</Td>
                <Td className="text-muted-foreground">{j.status}</Td>
                <Td className="whitespace-nowrap text-right">
                  <button
                    className="text-xs text-muted-foreground hover:text-foreground"
                    onClick={() => setEditing(j)}
                  >
                    Edit
                  </button>
                  <button
                    className="ml-3 text-xs text-red-500 hover:text-red-600"
                    onClick={() => setDeleting(j)}
                  >
                    Delete
                  </button>
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}

      {list.query.data && (
        <Pagination meta={list.query.data.meta} onPageChange={list.setPage} />
      )}

      {creating && (
        <FormDialog
          open
          onOpenChange={setCreating}
          title="New job"
          fields={fields(options)}
          submitLabel="Create"
          onSubmit={async (values) => {
            await jobsApi.create(list.token, values);
            await list.invalidate();
          }}
        />
      )}

      {editing && (
        <FormDialog
          open
          onOpenChange={(o) => !o && setEditing(null)}
          title={`Edit ${editing.title}`}
          fields={fields(options).filter((f) => f.name !== "company_id")}
          initial={editing as unknown as Record<string, unknown>}
          onSubmit={async (values) => {
            await jobsApi.update(list.token, editing.id, values);
            await list.invalidate();
            setEditing(null);
          }}
        />
      )}

      {deleting && (
        <ConfirmDialog
          open
          onOpenChange={(o) => !o && setDeleting(null)}
          title={`Delete "${deleting.title}"?`}
          description="This permanently removes the job posting."
          onConfirm={async () => {
            await jobsApi.remove(list.token, deleting.id);
            await list.invalidate();
            setDeleting(null);
          }}
        />
      )}
    </AppShell>
  );
}
