import Link from "next/link";
import { Plus } from "lucide-react";
import { EmployeeTable } from "@/components/hr/employee-table";
import { HrPageHeader } from "@/components/hr/hr-page-header";

export default async function EmployeesPage({
  searchParams,
}: {
  searchParams: Promise<{ q?: string }>;
}) {
  const { q } = await searchParams;
  return (
    <>
      <HrPageHeader
        title="Nhân viên"
        description="Mỗi người một hành trình. Không bỏ lỡ ai cần hỗ trợ."
      >
        <Link href="/hr/intake" className="button primary">
          <Plus size={17} aria-hidden="true" />
          Nhập đợt tuyển
        </Link>
      </HrPageHeader>
      <nav className="hr-shortcuts" aria-label="Công cụ nhân sự">
        <Link className="button secondary" href="/hr/credentials">Đối chiếu giấy phép</Link>
        <Link className="button secondary" href="/hr/department-reviewers">Phụ trách khoa</Link>
      </nav>
      <EmployeeTable key={q} initialQuery={q} />
    </>
  );
}
