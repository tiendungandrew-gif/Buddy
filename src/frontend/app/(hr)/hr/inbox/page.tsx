import Link from "next/link";
import { InboxThread } from "@/components/hr/inbox-thread";
import { HrPageHeader } from "@/components/hr/hr-page-header";

export default function InboxPage() {
  return (
    <>
      <HrPageHeader
        title="Hộp thư hỗ trợ"
        description="Người thật tiếp quản khi Buddy cần một câu trả lời chắc chắn."
      />
      <nav className="hr-shortcuts" aria-label="Công cụ giao tiếp">
        <Link className="button secondary" href="/hr/notices/new">Tạo thông báo</Link>
      </nav>
      <InboxThread />
    </>
  );
}
