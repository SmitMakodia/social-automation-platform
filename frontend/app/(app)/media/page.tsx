import { MediaLibrary } from "@/components/media/media-library";
import { PageHeader } from "@/components/layout/app-shell";
import { serverFetch } from "@/lib/api-server";

export const dynamic = "force-dynamic";
export const metadata = { title: "Media" };

export default async function MediaPage() {
  const [assets, folders] = await Promise.all([
    serverFetch<never>("/media?limit=36"),
    serverFetch<never[]>("/media/folders"),
  ]);

  return (
    <>
      <PageHeader
        title="Media library"
        description="Uploads are de-duplicated by checksum and re-hosted behind a signed public URL, which is what Instagram and Threads require to fetch media."
      />
      <MediaLibrary initial={assets} folders={folders} />
    </>
  );
}
