"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useSWRConfig } from "swr";
import { Logo } from "@/components/shell";
import { Button, Field, Notice } from "@/components/ui";
import { ApiError, api, type User } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const { mutate } = useSWRConfig();
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(form: FormData) {
    setBusy(true);
    setError("");
    try {
      const user = await api<User>(creating ? "/auth/register" : "/auth/login", "POST", Object.fromEntries(form));
      await mutate("/me", user, { revalidate: false });
      router.replace("/");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "That didn't work. Try again.");
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-dvh max-w-sm flex-col justify-center px-5 py-12">
      <Logo />
      <h1 className="mt-10 text-2xl font-semibold tracking-tight">{creating ? "Create your account" : "Sign in"}</h1>
      <form
        className="mt-6 space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          submit(new FormData(e.currentTarget));
        }}
      >
        {creating && (
          <Field label="Name">{(id) => <input id={id} name="name" className="input" required maxLength={120} autoComplete="name" />}</Field>
        )}
        <Field label="Email">{(id) => <input id={id} name="email" type="email" className="input" required autoComplete="email" />}</Field>
        <Field label="Password" hint={creating ? "At least 10 characters." : undefined}>
          {(id) => (
            <input
              id={id}
              name="password"
              type="password"
              className="input"
              required
              minLength={creating ? 10 : undefined}
              autoComplete={creating ? "new-password" : "current-password"}
            />
          )}
        </Field>
        {error && <Notice tone="bad">{error}</Notice>}
        <Button type="submit" kind="primary" busy={busy} className="w-full">
          {creating ? "Create account" : "Sign in"}
        </Button>
      </form>
      <p className="text-muted mt-6 text-sm">
        {creating ? "Already have an account?" : "New here?"}{" "}
        <button
          type="button"
          className="text-accent font-medium underline"
          onClick={() => {
            setCreating(!creating);
            setError("");
          }}
        >
          {creating ? "Sign in" : "Create an account"}
        </button>
      </p>
    </main>
  );
}
