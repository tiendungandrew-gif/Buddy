"use client";

import Link from "next/link";
import { AlertTriangle, ArrowRight, CalendarDays, LifeBuoy, ShieldCheck, Users } from "lucide-react";
import { PageHeading } from "@/components/ui/page-heading";
import { EmployeeTable } from "@/components/hr/employee-table";
import { useApi, type DeptOverview } from "@/lib/dept";

/** Trang chủ của trưởng khoa.
 *
 * Widget đầu tiên là "cần người kèm", không phải số liệu: HR thấy danh sách đó nhưng không kèm
 * được — hết lượt tự ôn hay quá hạn thì phải tới người phụ trách chuyên môn. Server đã gộp sẵn
 * danh sách này cho cả khoa (`GET /approver/overview`) nên không phải mở từng hồ sơ mới biết.
 */
export default function DeptOverviewPage() {
  const { data, error } = useApi<DeptOverview>("/approver/overview");
  const today = new Intl.DateTimeFormat("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh", day: "numeric", month: "long", year: "numeric",
  }).format(new Date());

  return (
    <>
      <PageHeading
        title={data ? `Khoa ${data.department}` : "Khoa của tôi"}
        description="Người mới của khoa bạn phụ trách. Ai đang cần kèm thì hiện ngay ở đây."
      >
        <span className="date-chip">
          <CalendarDays size={16} aria-hidden="true" />
          {today}
        </span>
      </PageHeading>

      {error && <p role="alert" className="inline-notice warning">{error}</p>}

      {data && (
        <div className="overview-metrics">
          <div className="panel metric-card">
            <Users size={20} aria-hidden="true" />
            <strong>{data.employees}</strong>
            <span>người mới trong khoa</span>
          </div>
          <div className="panel metric-card">
            <AlertTriangle size={20} aria-hidden="true" />
            <strong>{data.overdue}</strong>
            <span>việc đã quá hạn</span>
          </div>
          <Link className="panel metric-card" href="/approver/approvals">
            <ShieldCheck size={20} aria-hidden="true" />
            <strong>{data.pending_approvals}</strong>
            <span>phiếu chờ bạn quyết</span>
          </Link>
        </div>
      )}

      {!!data?.needs_support.length && (
        <section className="panel" aria-labelledby="dept-support-title">
          <div className="panel-heading">
            <div>
              <h2 id="dept-support-title">
                <LifeBuoy size={19} aria-hidden="true" /> Cần người kèm
              </h2>
              <p>Những nội dung này nhân viên không tự ôn tiếp được. Người phụ trách hướng dẫn trực tiếp.</p>
            </div>
          </div>
          {data.needs_support.map((entry) => (
            <div className="account-summary-row" key={`${entry.employee_id}:${entry.item_id}`}>
              <span>
                <strong>{entry.full_name} — {entry.title}</strong>
                <small>{[entry.group, entry.reason].filter(Boolean).join(" · ")}</small>
              </span>
              <Link className="text-link" href={`/approver/employees/${entry.employee_id}`}>
                Mở hồ sơ <ArrowRight size={14} aria-hidden="true" />
              </Link>
            </div>
          ))}
        </section>
      )}

      <EmployeeTable basePath="/approver" limit={6} />
    </>
  );
}
