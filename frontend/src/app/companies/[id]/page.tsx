"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { AppShell } from "@/components/app-shell";
import { CompanyResearchPanel } from "@/components/company-research";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { FormDialog, type FieldSpec } from "@/components/form-dialog";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Badge, EmptyState, Table, Td, Th } from "@/components/ui/misc";
import {
  companiesApi,
  companyContacts,
  companyJobs,
  contactsApi,
  jobsApi,
} from "@/lib/api/resources";
import {
  AI_DOMAINS,
  COMPANY_PRIORITIES,
  COMPANY_STATUSES,
  EMAIL_STATUSES,
  EMPLOYMENT_TYPES,
  FUNDING_STAGES,
  HIRING_STATUSES,
  JOB_STATUSES,
  ROLE_CATEGORIES,
  SIZE_BUCKETS,
} from "@/lib/api/types";
import { useAuth } from "@/lib/auth";

type Tab = "overview" | "research" | "jobs" | "contacts";

const COMPANY_FIELDS: FieldSpec[] = [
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

export default function CompanyDetailPage() {
  const { token } = useAuth();
  const router = useRouter();
  const { id } = useParams<{ id: string }>();
  const [tab, setTab] = useState<Tab>("overview");
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [addingContact, setAddingContact] = useState(false);
  const [addingJob, setAddingJob] = useState(false);

  const company = useQuery({
    queryKey: ["company", id],
    queryFn: () => companiesApi.get(token, id),
    enabled: Boolean(token && id),
  });
  const jobs = useQuery({
    queryKey: ["company", id, "jobs"],
    queryFn: () => companyJobs(token, id, { page_size: 100 }),
    enabled: Boolean(token && id && tab === "jobs"),
  });
  const contacts = useQuery({
    queryKey: ["company", id, "contacts"],
    queryFn: () => companyContacts(token, id, { page_size: 100 }),
    enabled: Boolean(token && id && tab === "contacts"),
  });

  if (company.isError) {
    return (
      <AppShell>
        <p className="text-sm text-red-500">Company not found.</p>
        <Link href="/companies" className="text-sm hover:underline">
          ← Back to companies
        </Link>
      </AppShell>
    );
  }

  const c = company.data;

  return (
    <AppShell>
      <div className="mb-4">
        <Link href="/companies" className="text-sm text-muted-foreground hover:underline">
          ← Companies
        </Link>
      </div>

      <header className="mb-6 flex items-start justify-between">
        <div>
          <h1 className="text-xl font-semibold">{c?.name ?? "…"}</h1>
          {c?.domain && <p className="text-sm text-muted-foreground">{c.domain}</p>}
        </div>
        {c && (
          <div className="flex gap-2">
            <Button variant="outline" onClick={() => setEditing(true)}>
              Edit
            </Button>
            <Button variant="outline" className="text-red-500" onClick={() => setDeleting(true)}>
              Delete
            </Button>
          </div>
        )}
      </header>

      <nav className="mb-4 flex gap-4 border-b border-border text-sm">
        {(["overview", "research", "jobs", "contacts"] as Tab[]).map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`-mb-px border-b-2 pb-2 capitalize ${
              tab === t ? "border-primary font-medium" : "border-transparent text-muted-foreground"
            }`}
          >
            {t}
            {t === "jobs" && c?.counts ? ` (${c.counts.jobs})` : ""}
            {t === "contacts" && c?.counts ? ` (${c.counts.contacts})` : ""}
          </button>
        ))}
      </nav>

      {tab === "overview" && c && (
        <div className="grid gap-4 sm:grid-cols-2">
          <Card>
            <dl className="space-y-2 text-sm">
              <Row label="Priority" value={<Badge>{c.priority}</Badge>} />
              <Row label="Status" value={c.status} />
              <Row label="Hiring" value={c.hiring_status} />
              <Row label="Has internships" value={String(c.has_internships ?? "unknown")} />
              <Row label="Size" value={c.size_bucket ?? "—"} />
              <Row label="Funding" value={c.funding_stage} />
              <Row label="Location" value={c.location ?? "—"} />
              <Row label="AI domains" value={c.ai_domains.join(", ") || "—"} />
            </dl>
          </Card>
          <Card>
            <dl className="space-y-2 text-sm">
              <Row
                label="Website"
                value={
                  c.website ? (
                    <a href={c.website} className="hover:underline">
                      {c.website}
                    </a>
                  ) : (
                    "—"
                  )
                }
              />
              <Row label="Careers" value={c.careers_url ?? "—"} />
              <Row label="LinkedIn" value={c.linkedin_url ?? "—"} />
              <Row label="Source" value={c.first_source_key ?? "—"} />
              <Row label="Added" value={new Date(c.created_at).toLocaleDateString()} />
            </dl>
            {c.notes && <p className="mt-3 whitespace-pre-wrap text-sm">{c.notes}</p>}
          </Card>
        </div>
      )}

      {tab === "research" && c && <CompanyResearchPanel companyId={id} />}

      {tab === "jobs" && (
        <>
          <div className="mb-3 flex justify-end">
            <Button onClick={() => setAddingJob(true)}>Add job</Button>
          </div>
          <SubTable
            loading={jobs.isLoading}
            rows={jobs.data?.data ?? []}
            empty="No jobs for this company."
            columns={[
              { header: "Title", cell: (j) => j.title },
              { header: "Type", cell: (j) => j.employment_type ?? "—" },
              { header: "Internship", cell: (j) => (j.is_internship ? "yes" : "no") },
              { header: "Status", cell: (j) => j.status },
            ]}
          />
        </>
      )}

      {tab === "contacts" && (
        <>
          <div className="mb-3 flex justify-end">
            <Button onClick={() => setAddingContact(true)}>Add contact</Button>
          </div>
          <SubTable
            loading={contacts.isLoading}
            rows={contacts.data?.data ?? []}
            empty="No contacts for this company."
            columns={[
              { header: "Name", cell: (p) => p.full_name },
              { header: "Role", cell: (p) => p.role_title ?? p.role_category },
              { header: "Email", cell: (p) => p.email ?? "—" },
              {
                header: "Decision-maker",
                cell: (p) => (p.is_decision_maker ? "yes" : "no"),
              },
            ]}
          />
        </>
      )}

      {editing && c && (
        <FormDialog
          open
          onOpenChange={setEditing}
          title={`Edit ${c.name}`}
          fields={COMPANY_FIELDS}
          initial={c as unknown as Record<string, unknown>}
          onSubmit={async (values) => {
            await companiesApi.update(token, id, values);
            await company.refetch();
          }}
        />
      )}

      {deleting && c && (
        <ConfirmDialog
          open
          onOpenChange={setDeleting}
          title={`Delete ${c.name}?`}
          description="The company is soft-deleted and hidden from lists."
          onConfirm={async () => {
            await companiesApi.remove(token, id);
            router.push("/companies");
          }}
        />
      )}

      {addingContact && (
        <FormDialog
          open
          onOpenChange={setAddingContact}
          title="Add contact"
          submitLabel="Create"
          fields={[
            { name: "full_name", label: "Full name", type: "text", required: true },
            { name: "role_title", label: "Role title", type: "text" },
            {
              name: "role_category",
              label: "Role category (auto if blank)",
              type: "select",
              options: ROLE_CATEGORIES,
              placeholder: "Auto",
            },
            { name: "email", label: "Email", type: "email" },
            {
              name: "email_status",
              label: "Email status",
              type: "select",
              options: EMAIL_STATUSES,
            },
            { name: "linkedin_url", label: "LinkedIn URL", type: "text" },
            { name: "notes", label: "Notes", type: "textarea" },
          ]}
          onSubmit={async (values) => {
            await contactsApi.create(token, { ...values, company_id: id });
            await Promise.all([company.refetch(), contacts.refetch()]);
          }}
        />
      )}

      {addingJob && (
        <FormDialog
          open
          onOpenChange={setAddingJob}
          title="Add job"
          submitLabel="Create"
          fields={[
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
            { name: "is_internship", label: "Internship (override)", type: "checkbox" },
            { name: "status", label: "Status", type: "select", options: JOB_STATUSES },
            { name: "description", label: "Description", type: "textarea" },
          ]}
          onSubmit={async (values) => {
            await jobsApi.create(token, { ...values, company_id: id });
            await Promise.all([company.refetch(), jobs.refetch()]);
          }}
        />
      )}
    </AppShell>
  );
}

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-4">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="text-right">{value}</dd>
    </div>
  );
}

function SubTable<T extends { id: string }>({
  loading,
  rows,
  empty,
  columns,
}: {
  loading: boolean;
  rows: T[];
  empty: string;
  columns: { header: string; cell: (row: T) => React.ReactNode }[];
}) {
  if (!loading && rows.length === 0) return <EmptyState>{empty}</EmptyState>;
  return (
    <Table>
      <thead>
        <tr>
          {columns.map((col) => (
            <Th key={col.header}>{col.header}</Th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.id}>
            {columns.map((col) => (
              <Td key={col.header}>{col.cell(row)}</Td>
            ))}
          </tr>
        ))}
      </tbody>
    </Table>
  );
}
