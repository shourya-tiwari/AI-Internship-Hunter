"use client";

import { useState, type FormEvent } from "react";

import { Dialog } from "@/components/ui/dialog";
import { Input, Textarea } from "@/components/ui/input";
import { FieldError, Label } from "@/components/ui/misc";
import { Select } from "@/components/ui/select";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api";

export type FieldSpec =
  | { name: string; label: string; type: "text" | "number" | "url" | "email"; required?: boolean }
  | { name: string; label: string; type: "textarea" }
  | { name: string; label: string; type: "checkbox" }
  | {
      name: string;
      label: string;
      type: "select";
      options: readonly string[] | { value: string; label: string }[];
      placeholder?: string;
    }
  | { name: string; label: string; type: "multiselect"; options: readonly string[] };

type Values = Record<string, unknown>;

interface FormDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  fields: FieldSpec[];
  initial?: Values;
  submitLabel?: string;
  onSubmit: (values: Values) => Promise<void>;
}

export function FormDialog({
  open,
  onOpenChange,
  title,
  fields,
  initial = {},
  submitLabel = "Save",
  onSubmit,
}: FormDialogProps) {
  const [values, setValues] = useState<Values>(() => ({ ...initial }));
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  function set(name: string, value: unknown) {
    setValues((v) => ({ ...v, [name]: value }));
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setFieldErrors({});
    setFormError(null);

    // Drop empty strings so optional fields are omitted rather than sent as "".
    const payload: Values = {};
    for (const [k, v] of Object.entries(values)) {
      if (v !== "" && v !== undefined) payload[k] = v;
    }

    try {
      await onSubmit(payload);
      onOpenChange(false);
    } catch (err) {
      if (err instanceof ApiError && err.problem?.errors?.length) {
        const map: Record<string, string> = {};
        for (const e of err.problem.errors) map[e.field] = e.message;
        setFieldErrors(map);
        setFormError(err.problem.detail ?? null);
      } else if (err instanceof ApiError) {
        setFormError(err.message);
      } else {
        setFormError("Something went wrong");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={title}>
      <form onSubmit={handleSubmit} className="space-y-3">
        {fields.map((field) => (
          <div key={field.name}>
            {field.type !== "checkbox" && <Label htmlFor={field.name}>{field.label}</Label>}
            {renderField(field, values, set)}
            <FieldError message={fieldErrors[field.name]} />
          </div>
        ))}

        {formError && <p className="text-sm text-red-500">{formError}</p>}

        <div className="flex justify-end gap-2 pt-2">
          <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button type="submit" disabled={busy}>
            {busy ? "Saving…" : submitLabel}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function renderField(field: FieldSpec, values: Values, set: (n: string, v: unknown) => void) {
  const value = values[field.name];

  switch (field.type) {
    case "textarea":
      return (
        <Textarea
          id={field.name}
          value={(value as string) ?? ""}
          onChange={(e) => set(field.name, e.target.value)}
        />
      );
    case "checkbox":
      return (
        <label className="flex items-center gap-2 text-sm">
          <input
            id={field.name}
            type="checkbox"
            checked={Boolean(value)}
            onChange={(e) => set(field.name, e.target.checked)}
          />
          {field.label}
        </label>
      );
    case "select":
      return (
        <Select
          id={field.name}
          options={field.options}
          placeholder={field.placeholder ?? "—"}
          value={(value as string) ?? ""}
          onChange={(e) => set(field.name, e.target.value)}
        />
      );
    case "multiselect": {
      const selected = new Set((value as string[]) ?? []);
      return (
        <div className="flex flex-wrap gap-2 pt-1">
          {field.options.map((opt) => (
            <label
              key={opt}
              className={`cursor-pointer rounded-full border px-2 py-0.5 text-xs ${
                selected.has(opt)
                  ? "border-primary bg-primary text-primary-foreground"
                  : "border-border"
              }`}
            >
              <input
                type="checkbox"
                className="sr-only"
                checked={selected.has(opt)}
                onChange={(e) => {
                  const next = new Set(selected);
                  if (e.target.checked) next.add(opt);
                  else next.delete(opt);
                  set(field.name, [...next]);
                }}
              />
              {opt}
            </label>
          ))}
        </div>
      );
    }
    default:
      return (
        <Input
          id={field.name}
          type={field.type === "number" ? "number" : field.type === "url" ? "url" : "text"}
          required={field.required}
          value={(value as string) ?? ""}
          onChange={(e) => set(field.name, e.target.value)}
        />
      );
  }
}
