import "@fontsource-variable/schibsted-grotesk/wght.css";
import "@fontsource-variable/noto-sans-khmer/wght.css";
import "./globals.css";
import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import { Toaster } from "@/components/ui";

export const metadata: Metadata = {
  title: { default: "Vocal Expert AI", template: "%s · Vocal Expert AI" },
  description: "Turn scripts into speech, recordings into text, and rough audio into clean audio.",
};
export const viewport: Viewport = { width: "device-width", initialScale: 1 };

// Runs before the first paint, so the page never flashes in the wrong theme.
const theme = `try{var t=localStorage.getItem("theme");document.documentElement.dataset.theme=t==="light"||t==="dark"?t:matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light"}catch(e){}`;

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: theme }} />
      </head>
      <body>
        {children}
        <Toaster />
      </body>
    </html>
  );
}
