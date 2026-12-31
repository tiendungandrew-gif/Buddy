import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { IntakeReview } from "@/components/hr/intake-review";

export default async function IntakeBatchPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return (
    <>
      <Link href="/hr/intake" className="back-link">
        <ArrowLeft size={16} aria-hidden="true" />
        Nhập đợt tuyển
      </Link>
      <IntakeReview batchId={id} />
    </>
  );
}
