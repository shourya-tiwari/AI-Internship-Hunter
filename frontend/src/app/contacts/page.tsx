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
import { contactsApi } from "@/lib/api/resources";
import { EMAIL_STATUSES, ROLE_CATEGORIES, type Contact, type EmailStatus } from "@/lib/api/types";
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
    { name: "full_name", label: "Full name", type: "text", required: true },
    { name: "role_title", label: "Role title", type: "text" },
    {
      name: "role_category",
      label: "Role category (auto-classified if blank)",
      type: "select",
      options: ROLE_CATEGORIES,
      placeholder: "Auto",
    },
    { name: "email", label: "Email", type: "email" },
    { name: "email_status", label: "Email status", type: "select", options: EMAIL_STATUSES },
    { name: "linkedin_url", label: "LinkedIn URL", type: "text" },
    { name: "github_url", label: "GitHub URL", type: "text" },
    { name: "notes", label: "Notes", type: "textarea" },
  ];
}

const EMAIL_STATUS_CLASS: Record<EmailStatus, string> = {
  verified: "border-green-500/40 bg-green-500/10 text-green-600 dark:text-green-400",
  guessed: "border-amber-500/40 bg-amber-500/10 text-amber-600 dark:text-amber-400",
  risky: "border-amber-500/40 bg-amber-500/10 text-amber-600 dark:text-amber-400",
  bounced: "border-red-500/40 bg-red-500/10 text-red-600 dark:text-red-400",
  unknown: "",
};

export default function ContactsPage() {
  const list = useResourceList<Contact>({ key: "contacts", fetcher: contactsApi.list });
  const { options } = useCompanyOptions();
  const companyName = (id: string) => options.find((o) => o.value === id)?.label ?? "—";

  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<Contact | null>(null);
  const [deleting, setDeleting] = useState<Contact | null>(null);
  const [suppress, setSuppress] = useState(false);

  const rows = list.query.data?.data ?? [];

  return (
    <AppShell>
      <header className="mb-6 flex items-center justify-between">
        <h1 className="text-xl font-semibold">Contacts</h1>
        <Button onClick={() => setCreating(true)}>New contact</Button>
      </header>

      <div className="mb-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        <Input
          placeholder="Search name"
          defaultValue={list.q}
          onChange={(e) => list.search(e.target.value)}
        />
        <Select
          options={ROLE_CATEGORIES}
          placeholder="Any role"
          onChange={(e) => list.setFilter("role_category", e.target.value)}
        />
        <Select
          options={[
            { value: "true", label: "Decision-makers" },
            { value: "false", label: "Non decision-makers" },
          ]}
          placeholder="Anyone"
          onChange={(e) => list.setFilter("is_decision_maker", e.target.value)}
        />
        <Select
          options={[
            { value: "true", label: "Has email" },
            { value: "false", label: "No email" },
          ]}
          placeholder="Email: any"
          onChange={(e) => list.setFilter("has_email", e.target.value)}
        />
      </div>

      {rows.length === 0 && !list.query.isLoading ? (
        <EmptyState>No contacts yet.</EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Name</Th>
              <Th>Company</Th>
              <Th>Role</Th>
              <Th>Email</Th>
              <Th>Status</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {rows.map((c) => (
              <tr key={c.id}>
                <Td className="font-medium">
                  {c.full_name}
                  {c.is_decision_maker && <Badge className="ml-2">decision-maker</Badge>}
                </Td>
                <Td className="text-muted-foreground">
                  <Link href={`/companies/${c.company_id}`} className="hover:underline">
                    {companyName(c.company_id)}
                  </Link>
                </Td>
                <Td className="text-muted-foreground">{c.role_title ?? c.role_category}</Td>
                <Td className="text-muted-foreground">
                  {c.email ?? (
                    <span className="text-xs">
                      {c.email_candidates?.length
                        ? `${c.email_candidates.length} candidate(s)`
                        : "—"}
                    </span>
                  )}
                </Td>
                <Td>
                  <Badge className={EMAIL_STATUS_CLASS[c.email_status]}>{c.email_status}</Badge>
                  {c.review_status === "review_required" && (
                    <Badge className="ml-1 border-amber-500/40 bg-amber-500/10 text-amber-600 dark:text-amber-400">
                      review
                    </Badge>
                  )}
                </Td>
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
          title="New contact"
          fields={fields(options)}
          submitLabel="Create"
          onSubmit={async (values) => {
            await contactsApi.create(list.token, values);
            await list.invalidate();
          }}
        />
      )}

      {editing && (
        <FormDialog
          open
          onOpenChange={(o) => !o && setEditing(null)}
          title={`Edit ${editing.full_name}`}
          fields={fields(options).filter((f) => f.name !== "company_id")}
          initial={editing as unknown as Record<string, unknown>}
          onSubmit={async (values) => {
            await contactsApi.update(list.token, editing.id, values);
            await list.invalidate();
            setEditing(null);
          }}
        />
      )}

      {deleting && (
        <ConfirmDialog
          open
          onOpenChange={(o) => !o && setDeleting(null)}
          title={`Delete ${deleting.full_name}?`}
          description="This is a permanent (GDPR) delete."
          extra={
            deleting.email ? (
              <label className="mt-2 flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={suppress}
                  onChange={(e) => setSuppress(e.target.checked)}
                />
                Also block {deleting.email} from future outreach
              </label>
            ) : null
          }
          onConfirm={async () => {
            await contactsApi.remove(list.token, deleting.id, { suppress });
            await list.invalidate();
            setDeleting(null);
          }}
        />
      )}
    </AppShell>
  );
}
