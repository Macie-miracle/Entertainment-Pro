"use client";

import { type Project, useApi } from "@/lib/api";
import { Field, Select } from "./ui";

export function ProjectSelect({ value, onChange }: { value: string; onChange: (id: string) => void }) {
  const { data } = useApi<Project[]>("/projects");
  if (!data?.length) return null;
  return (
    <Field label="Project">
      {(id) => (
        <Select id={id} value={data.some((p) => p.id === value) ? value : ""} onChange={(e) => onChange(e.target.value)}>
          <option value="">None</option>
          {data.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </Select>
      )}
    </Field>
  );
}
