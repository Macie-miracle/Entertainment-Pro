"use client";

import { useRouter } from "next/navigation";
import Link from "next/link";
import { buttonClass, PageTitle } from "@/components/ui";
import { VoiceBrowser } from "@/components/voices";

export default function VoicesPage() {
  const router = useRouter();
  return (
    <>
      <PageTitle
        title="Voice library"
        actions={
          <>
            <Link href="/cloning" className={buttonClass()}>
              Clone a voice
            </Link>
            <Link href="/design" className={buttonClass()}>
              Design a voice
            </Link>
          </>
        }
      >
        Every voice you can use right now. Star the ones you come back to.
      </PageTitle>
      <VoiceBrowser action="Use this voice" onPick={(v, lang) => router.push(`/speech?voice=${encodeURIComponent(v.id)}&language=${lang}`)} />
    </>
  );
}
