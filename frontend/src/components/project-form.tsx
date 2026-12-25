"use client";

import { useState } from "react";
import { attempt, Button, Field } from "./ui";

type Values = { name: string; description: string };

export function ProjectForm({ initial, action, onSave }: { initial?: Values; action: string; onSave: (v: Values) => Promise<unknown> }) {
  const [busy, setBusy] = useState(false);
  return (
    <form
      className="space-y-4"
      onSubmit={async (e) => {
        e.preventDefault();
        const form = new FormData(e.currentTarget);
        setBusy(true);
        await attempt(() => onSave({ name: String(form.get("name")), description: String(form.get("description")) }));
        setBusy(false);
      }}
    >
      <Field label="Name">{(id) => <input id={id} name="name" className="input" required maxLength={160} defaultValue={initial?.name} autoFocus />}</Field>
      <Field label="Description">
        {(id) => <textarea id={id} name="description" className="input min-h-24" maxLength={2000} defaultValue={initial?.description} />}
      </Field>
      <div className="flex justify-end">
        <Button type="submit" kind="primary" busy={busy}>
          {action}
        </Button>
      </div>
    </form>
  );
}
