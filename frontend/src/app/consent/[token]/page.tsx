"use client";

import { useParams } from "next/navigation";
import { Logo } from "@/components/shell";
import { Button, Confirm, Loading, PageTitle } from "@/components/ui";
import { api, useApi } from "@/lib/api";
import { when } from "@/lib/format";

type Page = { voice_name: string; speaker_name: string; owner_name: string; status: "draft" | "ready" | "withdrawn"; consented_at: string | null; withdrawn_at: string | null };

/** For the person whose voice was cloned. They need no account. */
export default function ConsentPage() {
  const path = `/consent/${encodeURIComponent(useParams<{ token: string }>().token)}`;
  const { data, error, mutate } = useApi<Page>(path);
  return (
    <main className="mx-auto max-w-xl px-5 py-10">
      <div className="mb-10">
        <Logo />
      </div>
      {!data ? (
        <Loading error={error} />
      ) : (
        <>
          <PageTitle title="Your voice, your decision">
            {data.owner_name} uses an AI copy of the voice of {data.speaker_name}. It is called “{data.voice_name}”.
          </PageTitle>
          {data.status === "withdrawn" ? (
            <p role="status" className="panel p-4">
              Consent was withdrawn{data.withdrawn_at && ` ${when(data.withdrawn_at)}`}. The voice is switched off and can&apos;t be used any more.
            </p>
          ) : (
            <>
              <p className="mb-6">
                {data.consented_at ? `You agreed ${when(data.consented_at)}. ` : "The voice has not been made yet. "}
                You can withdraw at any time, without giving a reason.
              </p>
              <Confirm
                title="Withdraw your consent?"
                body="The voice stops working at once and its recordings are deleted. This can't be undone. Audio that was already made is not deleted. Ask the person who made it to remove it."
                action="Withdraw consent"
                onConfirm={async () => mutate(await api<Page>(`${path}/withdraw`, "POST"), { revalidate: false })}
                trigger={(open) => (
                  <Button kind="danger" onClick={open}>
                    Withdraw consent
                  </Button>
                )}
              />
            </>
          )}
        </>
      )}
    </main>
  );
}
