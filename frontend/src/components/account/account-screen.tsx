"use client";

import { Card, Section } from "@/components/shared/card";
import { PageHeader } from "@/components/shared/page-header";
import { ErrorState, LoadingRegion, Skeleton, StaleNotice } from "@/components/shared/states";
import { useDemoMode } from "@/hooks/use-demo-mode";
import { useResource } from "@/hooks/use-resource";
import { services } from "@/services";
import { AiConsent } from "./ai-consent";
import { DeleteAccountButton } from "./delete-account";

export function AccountScreen() {
  const demo = useDemoMode();
  // Accounts are never part of the demo, so nothing is requested there.
  const account = useResource(demo === false ? "account" : null, () => services.auth.getAccount());

  return (
    <>
      <PageHeader title="Account" />
      {demo ? (
        <p className="text-muted">The demo has no account. Exit the demo to open yours.</p>
      ) : account.status === "loading" ? (
        <LoadingRegion label="Loading your account">
          <Skeleton className="h-24" />
          <Skeleton className="h-32" />
        </LoadingRegion>
      ) : account.status === "error" ? (
        <ErrorState error={account.error} onRetry={account.reload} />
      ) : (
        <div className="max-w-2xl space-y-8">
          {account.stale && <StaleNotice onRetry={account.reload} />}
          <Section id="profile" title="Profile">
            <Card className="p-5">
              <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-[8rem_1fr]">
                <dt className="text-muted">Name</dt>
                <dd className="font-semibold wrap-anywhere">{account.data.name}</dd>
                <dt className="text-muted">Email address</dt>
                <dd className="font-semibold wrap-anywhere">{account.data.email}</dd>
              </dl>
            </Card>
          </Section>
          <Section id="ai-explanations" title="AI Explanations">
            <AiConsent />
          </Section>
          <Section id="delete-account" title="Delete Account">
            <Card className="p-5">
              <p className="mb-4 text-pretty text-muted">
                Deletes your account and every project that only you can open. This cannot be
                undone.
              </p>
              <DeleteAccountButton account={account.data} onFailure={account.reload} />
            </Card>
          </Section>
        </div>
      )}
    </>
  );
}
