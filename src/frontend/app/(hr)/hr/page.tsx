import Link from "next/link";
import { CalendarDays, Plus } from "lucide-react";
import { PageHeading } from "@/components/ui/page-heading";
import { EmployeeTable } from "@/components/hr/employee-table";
import { OverviewMetrics } from "@/components/hr/overview-metrics";

export default function HrOverviewPage() {
  const today = new Intl.DateTimeFormat("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh",
    day: "numeric",
    month: "long",
    year: "numeric",
  }).format(new Date());

  return (
    <>
      <PageHeading
        title="Tổng quan onboarding"
        description="Theo dõi hành trình mới. Kịp thời hỗ trợ khi cần."
      >
        <span className="date-chip">
          <CalendarDays size={16} aria-hidden="true" />
          {today}
        </span>
        <Link data-tour="intake" className="button primary" href="/hr/intake">
          <Plus size={17} aria-hidden="true" />
          Nhập đợt tuyển
        </Link>
      </PageHeading>
      <OverviewMetrics />
      <div className="hr-overview-content">
        <EmployeeTable limit={5} />
      </div>
    </>
  );
}
