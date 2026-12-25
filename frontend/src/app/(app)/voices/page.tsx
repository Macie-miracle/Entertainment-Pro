"use client";

import { useRouter } from "next/navigation";
import { PageTitle } from "@/components/ui";
import { VoiceBrowser } from "@/components/voices";

export default function VoicesPage() {
  const router = useRouter();
  return (
    <>
      <PageTitle title="Voices">Every voice you can use right now. Star the ones you come back to.</PageTitle>
      <VoiceBrowser action="Use this voice" onPick={(v, lang) => router.push(`/speech?voice=${encodeURIComponent(v.id)}&language=${lang}`)} />
    </>
  );
}
