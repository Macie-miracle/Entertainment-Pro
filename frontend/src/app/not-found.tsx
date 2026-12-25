import Link from "next/link";

export default function NotFound() {
  return (
    <main className="mx-auto max-w-md px-6 py-24">
      <h1 className="text-2xl font-semibold">This page doesn’t exist</h1>
      <p className="text-muted mt-2">The link may be old, or the item was deleted.</p>
      <Link href="/" className="text-accent mt-6 inline-block font-medium underline">
        Go to Home
      </Link>
    </main>
  );
}
