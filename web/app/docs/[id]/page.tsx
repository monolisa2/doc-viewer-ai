import { notFound, redirect } from "next/navigation";
import { auth } from "@/auth";
import { getOwnDocument } from "@/lib/documents";
import { isUuid } from "@/lib/api";
import DocView from "./DocView";

export default async function DocPage({
  params, searchParams,
}: { params: Promise<{ id: string }>; searchParams: Promise<{ page?: string }> }) {
  const session = await auth();
  if (!session?.user?.id) redirect("/login");
  const { id } = await params;
  const { page } = await searchParams;
  if (!isUuid(id)) notFound();
  const doc = await getOwnDocument(session.user.id, id).catch(() => null);
  if (!doc) notFound();
  const initialPage = Math.max(1, Number.parseInt(page ?? "1", 10) || 1);
  return <DocView initial={doc} initialPage={initialPage} />;
}
