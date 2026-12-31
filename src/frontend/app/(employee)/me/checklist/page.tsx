import { Checklist } from "@/components/employee/checklist";
import Link from "next/link";
import { FileCheck2 } from "lucide-react";
import { PageHeading } from "@/components/ui/page-heading";

export default function ChecklistPage() {
  return (
    <>
      <PageHeading
        title="Lịch công việc của bạn"
        description="Nhìn lịch để biết việc cần làm. Buddy đồng hành qua từng bước thực hiện."
      >
        <Link className="button secondary" href="/me/procedures">
          <FileCheck2 size={17} aria-hidden="true" />
          Thủ tục & tài khoản
        </Link>
      </PageHeading>
      <Checklist />
    </>
  );
}
