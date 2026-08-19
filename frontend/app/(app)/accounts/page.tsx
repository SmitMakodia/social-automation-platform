import { ConnectionCenter } from "@/components/accounts/connection-center";
import { PageHeader } from "@/components/layout/app-shell";
import { serverFetch } from "@/lib/api-server";

export const dynamic = "force-dynamic";

export const metadata = { title: "Accounts" };

export default async function AccountsPage() {
  const [accounts, capabilities] = await Promise.all([
    serverFetch<never[]>("/accounts"),
    serverFetch<never[]>("/accounts/capabilities"),
  ]);

  return (
    <>
      <PageHeader
        title="Connection center"
        description="Every platform, its scopes, its token state and the limits it will enforce at publish time."
      />
      <ConnectionCenter initialAccounts={accounts} capabilities={capabilities} />
    </>
  );
}
