import Link from "next/link";
import { KnowledgeList } from "@/components/hr/knowledge-list";
import { HrPageHeader } from "@/components/hr/hr-page-header";

export default function KnowledgePage() {
  return (
    <>
      <HrPageHeader
        title="Kho tri thức"
        description="Nguồn thông tin đáng tin cậy cho mọi câu trả lời của Buddy."
      />
      <nav className="hr-shortcuts" aria-label="Công cụ tài liệu">
        <Link className="button secondary" href="/hr/requirements">Bộ yêu cầu bắt buộc</Link>
      </nav>
      <KnowledgeList />
    </>
  );
}
