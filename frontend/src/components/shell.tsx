"use client";

import {
  AudioLines,
  Boxes,
  ChartNoAxesColumn,
  Clapperboard,
  Code,
  Ear,
  FileAudio,
  FileText,
  FolderOpen,
  House,
  Languages,
  LogOut,
  type LucideIcon,
  Menu,
  MicVocal,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Repeat2,
  Search,
  Settings,
  ShieldCheck,
  SlidersHorizontal,
  Sun,
  UserRoundCheck,
  WandSparkles,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";
import { useSWRConfig } from "swr";
import { api, type User, useApi } from "@/lib/api";
import { PlayerProvider, usePlayer } from "./player";
import { SearchDialog } from "./search";
import { attempt, IconButton, Loading } from "./ui";

export type NavItem = { href: string; label: string; icon: LucideIcon; admin?: boolean };
export const NAV: { title: string; items: NavItem[] }[] = [
  { title: "", items: [{ href: "/", label: "Home", icon: House }] },
  {
    title: "Create",
    items: [
      { href: "/languages", label: "Languages", icon: Languages },
      { href: "/speech", label: "Text to speech", icon: AudioLines },
      { href: "/transcribe", label: "Speech to text", icon: FileText },
      { href: "/changer", label: "Voice changer", icon: Repeat2 },
      { href: "/enhance", label: "Audio clean-up", icon: WandSparkles },
      { href: "/video", label: "Video maker", icon: Clapperboard },
    ],
  },
  {
    title: "Voices",
    items: [
      { href: "/voices", label: "Voice library", icon: MicVocal },
      { href: "/cloning", label: "Voice cloning", icon: UserRoundCheck },
      { href: "/design", label: "Voice design", icon: SlidersHorizontal },
      { href: "/listening", label: "Khmer listening test", icon: Ear },
    ],
  },
  {
    title: "Library",
    items: [
      { href: "/projects", label: "Projects", icon: FolderOpen },
      { href: "/media", label: "Media", icon: FileAudio },
    ],
  },
  {
    title: "Account",
    items: [
      { href: "/models", label: "Model center", icon: Boxes },
      { href: "/usage", label: "Usage", icon: ChartNoAxesColumn },
      { href: "/developer", label: "Developer API", icon: Code },
      { href: "/settings", label: "Settings", icon: Settings },
      { href: "/admin", label: "Administration", icon: ShieldCheck, admin: true },
    ],
  },
];

export function Logo({ small = false }: { small?: boolean }) {
  return (
    <span className="flex items-center gap-2.5 font-semibold tracking-tight">
      <svg viewBox="0 0 32 32" className="size-8 shrink-0" aria-hidden>
        <rect width="32" height="32" rx="7" fill="#a81c56" />
        <path d="M7 14v4M11.5 10v12M16 6v20M20.5 11v10M25 14v4" stroke="#fff" strokeWidth="2.6" strokeLinecap="round" />
      </svg>
      <span className={small ? "sr-only" : ""}>Vocal Expert AI</span>
    </span>
  );
}

function ThemeToggle() {
  const [dark, setDark] = useState(false);
  useEffect(() => setDark(document.documentElement.dataset.theme === "dark"), []);
  return (
    <IconButton
      label={dark ? "Use light mode" : "Use dark mode"}
      onClick={() => {
        const next = dark ? "light" : "dark";
        document.documentElement.dataset.theme = next;
        localStorage.setItem("theme", next);
        setDark(!dark);
      }}
    >
      {dark ? <Sun className="size-5" /> : <Moon className="size-5" />}
    </IconButton>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const { data: user, error } = useApi<User>("/me");
  const signedOut = error?.status === 401 || error?.status === 403;
  useEffect(() => {
    if (signedOut) router.replace("/login");
  }, [signedOut, router]);
  const path = usePathname();
  const [name, setName] = useState<string | null>(null);
  useEffect(() => {
    if (user) localStorage.setItem("last-name", user.name);
    setName(localStorage.getItem("last-name"));
  }, [user]);
  // The Khmer tools run on this device, so they stay open to someone who was signed in when the server can't be reached.
  const away = error && (error.status === 0 || error.status >= 500) && path === "/languages" && name !== null;
  if (!user && away)
    return (
      <PlayerProvider>
        <Frame user={{ id: "", email: "", name, role: "user", is_active: true, cloud_budget_usd: 0, created_at: "" }}>{children}</Frame>
      </PlayerProvider>
    );
  if (!user) return <main className="p-8">{signedOut ? null : <Loading error={error} />}</main>;
  return (
    <PlayerProvider>
      <Frame user={user}>{children}</Frame>
    </PlayerProvider>
  );
}

function Frame({ user, children }: { user: User; children: ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const { mutate } = useSWRConfig();
  const player = usePlayer();
  const [narrow, setNarrow] = useState(false);
  const [menu, setMenu] = useState(false);
  const [search, setSearch] = useState(false);

  useEffect(() => setNarrow(localStorage.getItem("sidebar") === "narrow"), []);
  useEffect(() => setMenu(false), [path]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearch(true);
      }
      if (e.key === "Escape") setMenu(false);
    };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, []);

  const signOut = () =>
    attempt(async () => {
      await api("/auth/logout", "POST");
      player.close();
      localStorage.removeItem("last-name");
      router.replace("/login");
      // Forget everything that was loaded, so the next person never sees it.
      await mutate(() => true, undefined, { revalidate: false });
    });

  const small = narrow && !menu;
  return (
    <div className="min-h-dvh md:flex">
      <a href="#main" className="bg-panel sr-only z-50 rounded p-3 focus:not-sr-only focus:fixed">
        Skip to content
      </a>
      <header className="border-line bg-panel sticky top-0 z-30 flex items-center justify-between border-b px-3 py-1.5 md:hidden">
        <Logo />
        <div className="flex">
          <IconButton label="Search" onClick={() => setSearch(true)}>
            <Search className="size-5" />
          </IconButton>
          <IconButton label={menu ? "Close menu" : "Open menu"} aria-expanded={menu} onClick={() => setMenu(!menu)}>
            {menu ? <X className="size-5" /> : <Menu className="size-5" />}
          </IconButton>
        </div>
      </header>
      <aside
        className={`bg-panel border-line z-20 flex-col border-r md:sticky md:top-0 md:flex md:h-dvh ${small ? "md:w-[4.25rem]" : "md:w-60"} ${
          menu ? "fixed inset-0 top-[53px] flex" : "hidden"
        }`}
      >
        <div className="hidden px-4 pt-4 pb-3 md:block">
          <Logo small={small} />
        </div>
        <div className="hidden px-3 md:block">
          <button
            type="button"
            onClick={() => setSearch(true)}
            aria-label={small ? "Search" : undefined}
            className="border-line text-muted hover:bg-sunk flex min-h-10 w-full items-center gap-2 rounded-lg border px-2.5 text-sm"
          >
            <Search className="size-4 shrink-0" aria-hidden />
            {!small && (
              <>
                Search <kbd aria-hidden className="ml-auto font-sans text-xs">Ctrl K</kbd>
              </>
            )}
          </button>
        </div>
        <nav aria-label="Main" className={`flex-1 overflow-y-auto px-3 py-3 ${player.track ? "pb-20" : ""}`}>
          {NAV.map((group) => (
            <div key={group.title} className="mb-3">
              {group.title && !small && <p className="text-muted px-2.5 pb-1 text-xs">{group.title}</p>}
              <ul className="space-y-0.5">
                {group.items
                  .filter((i) => !i.admin || user.role === "admin")
                  .map(({ href, label, icon: Icon }) => {
                    const on = href === "/" ? path === "/" : path.startsWith(href) || (href === "/transcribe" && path.startsWith("/transcripts"));
                    return (
                      <li key={href}>
                        <Link
                          href={href}
                          aria-current={on ? "page" : undefined}
                          title={small ? label : undefined}
                          className={`flex min-h-9 items-center gap-2.5 rounded-lg px-2.5 text-sm ${
                            on ? "bg-accent-soft text-accent font-semibold" : "hover:bg-sunk"
                          }`}
                        >
                          <Icon className="size-[18px] shrink-0" aria-hidden />
                          <span className={small ? "sr-only" : ""}>{label}</span>
                        </Link>
                      </li>
                    );
                  })}
              </ul>
            </div>
          ))}
        </nav>
        <div className={`border-line flex items-center border-t p-2 ${small ? "flex-col" : ""} ${player.track ? "mb-[61px]" : ""}`}>
          {!small && <p className="min-w-0 flex-1 truncate px-2 text-sm">{user.name}</p>}
          <ThemeToggle />
          <IconButton label="Sign out" onClick={signOut}>
            <LogOut className="size-5" />
          </IconButton>
          <span className="hidden md:block">
            <IconButton
              label={narrow ? "Widen sidebar" : "Narrow sidebar"}
              onClick={() => {
                localStorage.setItem("sidebar", narrow ? "wide" : "narrow");
                setNarrow(!narrow);
              }}
            >
              {narrow ? <PanelLeftOpen className="size-5" /> : <PanelLeftClose className="size-5" />}
            </IconButton>
          </span>
        </div>
      </aside>
      <main id="main" tabIndex={-1} className={`min-w-0 flex-1 px-4 pt-6 outline-none md:px-8 md:pt-8 ${player.track ? "pb-32" : "pb-16"}`}>
        <div className="mx-auto max-w-6xl">{children}</div>
      </main>
      <SearchDialog open={search} onClose={() => setSearch(false)} admin={user.role === "admin"} />
    </div>
  );
}
