"use client";

import { Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { type ReactNode, useState } from "react";
import { attempt, Button, Dialog, Field, IconButton, Loading, PageTitle, Select } from "@/components/ui";
import { ApiError, api, refresh, type Rule, useApi, type User } from "@/lib/api";
import { LANGUAGES, language } from "@/lib/format";

/** A form that sends its fields, shows what went wrong, and clears itself if asked. */
function Form({ action, done, reset, onSend, children }: { action: string; done: string; reset?: boolean; onSend: (f: Record<string, string>) => Promise<unknown>; children: ReactNode }) {
  const [busy, setBusy] = useState(false);
  return (
    <form
      className="max-w-md space-y-4"
      onSubmit={async (e) => {
        e.preventDefault();
        const form = e.currentTarget;
        setBusy(true);
        const ok = await attempt(() => onSend(Object.fromEntries(new FormData(form)) as Record<string, string>), done);
        setBusy(false);
        if (ok && reset) form.reset();
      }}
    >
      {children}
      <Button type="submit" busy={busy}>
        {action}
      </Button>
    </form>
  );
}

function Section({ id, title, text, children }: { id: string; title: string; text?: string; children: ReactNode }) {
  return (
    <section id={id} className="border-line scroll-mt-16 border-t py-8 first-of-type:border-0 first-of-type:pt-0">
      <h2 className="text-lg font-semibold">{title}</h2>
      {text && <p className="text-muted mt-1 max-w-[62ch]">{text}</p>}
      <div className="mt-4">{children}</div>
    </section>
  );
}

export default function SettingsPage() {
  const { data: user, error } = useApi<User>("/me");
  const router = useRouter();
  const [deleting, setDeleting] = useState(false);
  const [stuck, setStuck] = useState(false);
  if (!user) return <Loading error={error} />;
  const save = async (body: object) => {
    await api("/me", "PATCH", body);
    await refresh("/me", "/usage");
  };
  return (
    <>
      <PageTitle title="Settings" />
      <Section id="profile" title="Profile" text={user.email}>
        <Form action="Save name" done="Saved." onSend={save}>
          <Field label="Name">{(id) => <input id={id} name="name" className="input" required maxLength={120} defaultValue={user.name} autoComplete="name" />}</Field>
        </Form>
      </Section>
      <Section id="limit" title="Monthly cloud limit" text="Cloud jobs that would take you past this amount are refused. Set it to 0 to never use paid voices.">
        <Form action="Save limit" done="Saved." onSend={(f) => save({ cloud_budget_usd: Number(f.budget) })}>
          <Field label="Limit in US dollars">
            {(id) => <input id={id} name="budget" type="number" className="input max-w-40" required min={0} max={10000} step="0.01" defaultValue={user.cloud_budget_usd} />}
          </Field>
        </Form>
      </Section>
      <Section id="pronunciation" title="Pronunciation" text="Teach voices how to say names, brands and abbreviations. Your script keeps its spelling.">
        <Pronunciation />
      </Section>
      <Section id="password" title="Password" text="Changing it signs you out on your other devices.">
        <Form action="Change password" done="Password changed." reset onSend={(f) => api("/me/password", "POST", f)}>
          <Field label="Current password">{(id) => <input id={id} name="current_password" type="password" className="input" required autoComplete="current-password" />}</Field>
          <Field label="New password" hint="At least 10 characters.">
            {(id) => <input id={id} name="new_password" type="password" className="input" required minLength={10} autoComplete="new-password" />}
          </Field>
        </Form>
      </Section>
      <Section id="delete" title="Delete account">
        <Button kind="danger" onClick={() => setDeleting(true)}>
          Delete account
        </Button>
      </Section>
      <Dialog title="Delete your account?" open={deleting} onClose={() => setDeleting(false)}>
        <p className="text-muted mb-4">All your files, projects, transcripts and keys are deleted right away. This can’t be undone.</p>
        <Form
          action="Delete everything"
          done="Your account is deleted."
          onSend={async (f) => {
            try {
              await api("/me/delete", "POST", { password: f.password, leave_provider_copies: f.leave === "on" });
            } catch (e) {
              setStuck(e instanceof ApiError && e.status === 409);
              throw e;
            }
            localStorage.removeItem("speech-draft");
            router.replace("/login");
          }}
        >
          <Field label="Your password">{(id) => <input id={id} name="password" type="password" className="input" required autoComplete="current-password" />}</Field>
          {stuck && (
            <label className="flex gap-3 text-sm">
              <input type="checkbox" name="leave" className="mt-0.5 size-4 shrink-0" /> Delete my account anyway. I will delete the cloned voices at ElevenLabs myself.
            </label>
          )}
        </Form>
      </Dialog>
    </>
  );
}

function Pronunciation() {
  const { data, error } = useApi<Rule[]>("/pronunciations");
  return (
    <>
      <Form
        action="Add"
        done="Added."
        reset
        onSend={async (f) => {
          await api("/pronunciations", "POST", f);
          await refresh("/pronunciations");
        }}
      >
        <div className="grid grid-cols-2 gap-3">
          <Field label="When it says">{(id) => <input id={id} name="term" className="input" required maxLength={120} placeholder="KHQR" />}</Field>
          <Field label="Say it as">{(id) => <input id={id} name="replacement" className="input" required maxLength={240} placeholder="K H Q R" />}</Field>
        </div>
        <Field label="In">
          {(id) => (
            <Select id={id} name="language">
              <option value="*">Every language</option>
              {Object.entries(LANGUAGES).map(([c, n]) => (
                <option key={c} value={c}>
                  {n}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </Form>
      {!data ? (
        <Loading error={error} />
      ) : (
        data.length > 0 && (
          <ul className="panel divide-line mt-5 max-w-xl divide-y">
            {data.map((r) => (
              <li key={r.id} className="flex items-center gap-3 px-4 py-1.5">
                <p className="min-w-0 flex-1 break-words">
                  <strong>{r.term}</strong> <span className="text-muted">is said</span> <strong>{r.replacement}</strong>
                </p>
                <span className="text-muted text-sm">{r.language === "*" ? "Every language" : language(r.language)}</span>
                <IconButton
                  label={`Remove ${r.term}`}
                  onClick={() =>
                    attempt(async () => {
                      await api(`/pronunciations/${r.id}`, "DELETE");
                      await refresh("/pronunciations");
                    })
                  }
                >
                  <Trash2 className="size-5" />
                </IconButton>
              </li>
            ))}
          </ul>
        )
      )}
    </>
  );
}
