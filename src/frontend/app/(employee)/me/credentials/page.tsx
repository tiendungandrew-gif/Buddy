import { redirect } from "next/navigation";

export default async function CredentialsPage({
  searchParams,
}: {
  searchParams: Promise<{ item?: string }>;
}) {
  const { item } = await searchParams;
  redirect(item && /^[0-9a-f-]{36}$/i.test(item) ? `/me/checklist/${item}` : "/me/checklist");
}
