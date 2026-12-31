import { EmployeeTable } from "@/components/hr/employee-table";
import { PageHeading } from "@/components/ui/page-heading";

export default async function DeptEmployeesPage({
  searchParams,
}: {
  searchParams: Promise<{ q?: string }>;
}) {
  const { q } = await searchParams;
  return (
    <>
      <PageHeading
        title="Nhân viên trong khoa"
        description="Chỉ người mới của khoa bạn phụ trách. Phạm vi do tài khoản quyết định, không lọc được rộng hơn."
      />
      <EmployeeTable key={q} basePath="/approver" initialQuery={q} />
    </>
  );
}
