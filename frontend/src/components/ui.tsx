"use client";

import { Check, ChevronDown, LoaderCircle, TriangleAlert, X } from "lucide-react";
import {
  type ButtonHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  useEffect,
  useId,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";

const BUTTON = {
  primary: "bg-accent text-accent-ink hover:opacity-90",
  plain: "border border-edge bg-panel hover:bg-sunk",
  quiet: "hover:bg-sunk",
  danger: "border border-bad text-bad hover:bg-sunk",
};

export function buttonClass(kind: keyof typeof BUTTON = "plain", size: "md" | "sm" | "icon" = "md") {
  const sizes = { md: "min-h-10 px-4 font-medium", sm: "min-h-9 px-3 text-sm font-medium", icon: "size-10 justify-center" };
  return `inline-flex shrink-0 items-center gap-2 rounded-lg transition-colors disabled:opacity-50 ${sizes[size]} ${BUTTON[kind]}`;
}

export function Button({
  kind = "plain",
  size = "md",
  busy = false,
  className = "",
  children,
  disabled,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { kind?: keyof typeof BUTTON; size?: "md" | "sm"; busy?: boolean }) {
  return (
    <button type="button" className={`${buttonClass(kind, size)} justify-center ${className}`} disabled={disabled || busy} {...rest}>
      {busy && <LoaderCircle className="size-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

export function IconButton({
  label,
  className = "",
  children,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button type="button" aria-label={label} title={label} className={`${buttonClass("quiet", "icon")} ${className}`} {...rest}>
      {children}
    </button>
  );
}

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: (id: string) => ReactNode }) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="mb-1.5 block text-sm font-medium">
        {label}
      </label>
      {children(id)}
      {hint && <p className="text-muted mt-1.5 text-sm">{hint}</p>}
    </div>
  );
}

export function Select({ className = "", children, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <span className={`relative block ${className}`}>
      <select className="input appearance-none pr-9" {...rest}>
        {children}
      </select>
      <ChevronDown className="text-muted pointer-events-none absolute top-1/2 right-3 size-4 -translate-y-1/2" aria-hidden />
    </span>
  );
}

export function Slider({
  label,
  value,
  onChange,
  min,
  max,
  step,
  format,
}: {
  label: string;
  value: number;
  onChange: (v: number) => void;
  min: number;
  max: number;
  step: number;
  format: (v: number) => string;
}) {
  const id = useId();
  return (
    <div>
      <div className="flex justify-between text-sm">
        <label htmlFor={id} className="font-medium">
          {label}
        </label>
        <output htmlFor={id} className="text-muted">
          {format(value)}
        </output>
      </div>
      <input
        id={id}
        type="range"
        className="h-8 w-full"
        {...{ min, max, step, value }}
        aria-valuetext={format(value)}
        onChange={(e) => onChange(Number(e.target.value))}
      />
    </div>
  );
}

export function Badge({ tone = "muted", children }: { tone?: "muted" | "good" | "warn" | "bad" | "accent"; children: ReactNode }) {
  const tones = { muted: "text-muted", good: "text-good", warn: "text-warn", bad: "text-bad", accent: "text-accent" };
  return <span className={`bg-sunk inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium whitespace-nowrap ${tones[tone]}`}>{children}</span>;
}

export function PageTitle({ title, children, actions }: { title: string; children?: ReactNode; actions?: ReactNode }) {
  // Next.js only sets titles from server components, and these pages render in the browser.
  useEffect(() => {
    document.title = `${title} · Vocal Expert AI`;
  }, [title]);
  return (
    <header className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div className="min-w-0">
        <h1 className="text-2xl font-semibold tracking-tight break-words">{title}</h1>
        {children && <p className="text-muted mt-1 max-w-[62ch]">{children}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </header>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="border-line rounded-xl border border-dashed px-6 py-10 text-center">
      <p className="font-medium">{title}</p>
      {children && <div className="text-muted mx-auto mt-1 max-w-[48ch]">{children}</div>}
    </div>
  );
}

export function Notice({ tone = "warn", children }: { tone?: "warn" | "bad"; children: ReactNode }) {
  return (
    <div role={tone === "bad" ? "alert" : undefined} className="bg-sunk flex gap-3 rounded-lg px-4 py-3 text-sm">
      <TriangleAlert className={`mt-0.5 size-4 shrink-0 ${tone === "bad" ? "text-bad" : "text-warn"}`} aria-hidden />
      <div className="min-w-0">{children}</div>
    </div>
  );
}

export function Loading({ error }: { error?: Error }) {
  if (error) return <Notice tone="bad">{error.message}</Notice>;
  return (
    <p className="text-muted flex items-center gap-2 py-8" role="status">
      <LoaderCircle className="size-4 animate-spin" aria-hidden /> Loading
    </p>
  );
}

export function Dialog({ title, open, onClose, children }: { title: string; open: boolean; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  const heading = useId();
  useEffect(() => {
    const d = ref.current;
    if (open && !d?.open) d?.showModal();
    if (!open && d?.open) d.close();
  }, [open]);
  return (
    <dialog ref={ref} aria-labelledby={heading} onClose={onClose} onClick={(e) => e.target === ref.current && onClose()}>
      {open && (
        <div className="p-5">
          <div className="mb-4 flex items-center justify-between gap-4">
            <h2 id={heading} className="text-lg font-semibold">
              {title}
            </h2>
            <IconButton label="Close" onClick={onClose}>
              <X className="size-5" />
            </IconButton>
          </div>
          {children}
        </div>
      )}
    </dialog>
  );
}

/** A button that asks first. */
export function Confirm({
  title,
  body,
  action,
  onConfirm,
  trigger,
}: {
  title: string;
  body: ReactNode;
  action: string;
  onConfirm: () => Promise<unknown>;
  trigger: (open: () => void) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  return (
    <>
      {trigger(() => setOpen(true))}
      <Dialog title={title} open={open} onClose={() => setOpen(false)}>
        <div className="text-muted">{body}</div>
        <div className="mt-6 flex justify-end gap-2">
          <Button onClick={() => setOpen(false)}>Keep it</Button>
          <Button
            kind="danger"
            busy={busy}
            onClick={async () => {
              setBusy(true);
              if (await attempt(onConfirm)) setOpen(false);
              setBusy(false);
            }}
          >
            {action}
          </Button>
        </div>
      </Dialog>
    </>
  );
}

// -- short messages -------------------------------------------------------------------------------------------

type Toast = { id: number; text: string; bad: boolean };
let toasts: Toast[] = [];
const listeners = new Set<() => void>();
const NONE: Toast[] = [];

function setToasts(next: Toast[]) {
  toasts = next;
  for (const l of listeners) l();
}

export function toast(text: string, bad = false) {
  const id = Date.now() + Math.random();
  setToasts([...toasts.slice(-2), { id, text, bad }]);
  setTimeout(() => setToasts(toasts.filter((t) => t.id !== id)), bad ? 9000 : 4000);
}

/** Runs an action and shows its error, if any. True when it worked. */
export async function attempt(action: () => Promise<unknown>, done?: string): Promise<boolean> {
  try {
    await action();
    if (done) toast(done);
    return true;
  } catch (e) {
    toast(e instanceof Error ? e.message : "That didn't work. Try again.", true);
    return false;
  }
}

export function Toaster() {
  const items = useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => toasts,
    () => NONE,
  );
  return (
    <div role="status" aria-live="polite" className="pointer-events-none fixed inset-x-4 bottom-24 z-50 flex flex-col items-center gap-2">
      {items.map((t) => (
        <div key={t.id} className="bg-ink text-canvas pointer-events-auto flex max-w-lg items-center gap-3 rounded-lg px-4 py-2.5 text-sm shadow-lg">
          {t.bad ? <TriangleAlert className="size-4 shrink-0" aria-hidden /> : <Check className="size-4 shrink-0" aria-hidden />}
          {t.text}
          <button type="button" aria-label="Dismiss" className="-mr-1 p-1" onClick={() => setToasts(toasts.filter((x) => x.id !== t.id))}>
            <X className="size-4" />
          </button>
        </div>
      ))}
    </div>
  );
}
