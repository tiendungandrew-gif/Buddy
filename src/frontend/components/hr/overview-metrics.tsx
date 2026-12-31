"use client";

import Link from "next/link";
import { ArrowUpRight, CircleAlert, Clock3 } from "lucide-react";
import { useApi, type Approval, type EmployeeSummary } from "@/lib/hr";

export function OverviewMetrics() {
  const { data: employees, error: employeeError } = useApi<EmployeeSummary[]>("/hr/employees");
  const { data: approvals, error: approvalError } = useApi<Approval[]>("/hr/approvals?status=pending");
  if ((!employees && !employeeError) || (!approvals && !approvalError)) {
    return <section className="overview-snapshot overview-snapshot-skeleton" aria-busy="true" aria-label="Đang tải tổng quan onboarding">
      <span className="sr-only" role="status">Đang tải tổng quan onboarding…</span>
      <div className="overview-snapshot-main">
        <span className="overview-skeleton-line heading" />
        <span className="overview-skeleton-line subtitle" />
        <div className="overview-snapshot-body">
          <span className="overview-skeleton-ring" />
          <div className="overview-skeleton-details">
            <span className="overview-skeleton-line number" />
            <span className="overview-skeleton-line description" />
            <span className="overview-skeleton-line bar" />
            <span className="overview-skeleton-line legend" />
          </div>
        </div>
      </div>
      <aside className="overview-snapshot-actions">
        <span className="overview-skeleton-line heading" />
        {[0, 1].map((item) => <div className="overview-skeleton-action" key={item}>
          <span className="overview-skeleton-icon" />
          <span className="overview-skeleton-line description" />
          <span className="overview-skeleton-line count" />
        </div>)}
      </aside>
    </section>;
  }
  const people = employees ?? [];
  const pending = approvals ?? [];
  const notStarted = people.filter((person) => person.completion_percent === 0).length;
  const completed = people.filter((person) => person.completion_percent >= 100).length;
  const inProgress = people.length - notStarted - completed;
  const onboarding = people.length - completed;
  const average = people.length
    ? Math.round(people.reduce((sum, person) => sum + person.completion_percent, 0) / people.length)
    : 0;
  const overdue = people.filter((person) => person.overdue_count > 0).length;
  const lateSla = pending.filter((item) => new Date(item.sla_due_at) < new Date()).length;
  const distribution = [
    { label: "Chưa bắt đầu", count: notStarted, className: "not-started" },
    { label: "Đang thực hiện", count: inProgress, className: "in-progress" },
    { label: "Hoàn tất", count: completed, className: "completed" },
  ];

  return <section className="overview-snapshot" aria-label="Tình hình onboarding">
    <div className="overview-snapshot-main">
      <div className="overview-snapshot-heading">
        <div><h2>Tiến độ onboarding</h2><p>Toàn bộ nhân viên trong hệ thống</p></div>
        <Link href="/hr/employees">Xem nhân viên <ArrowUpRight size={16} aria-hidden="true" /></Link>
      </div>
      {employeeError && <p className="overview-snapshot-error" role="status">Không tải được số liệu nhân viên: {employeeError}</p>}
      <div className="overview-snapshot-body">
        <div className="overview-progress-ring" role="progressbar" aria-label="Tiến độ trung bình" aria-valuemin={0} aria-valuemax={100} aria-valuenow={employees ? average : undefined} aria-valuetext={employees ? undefined : "Không có số liệu"}
          style={{ background: `conic-gradient(#7163ba ${average}%, #e9e7f3 0)` }}>
          <div><strong>{employees ? `${average}%` : "—"}</strong><span>trung bình</span></div>
        </div>
        <div className="overview-distribution">
          <p><strong>{employees ? onboarding : "—"}</strong> đang onboarding <span>trên {employees ? people.length : "—"} hồ sơ</span></p>
          <span className="overview-distribution-caption">Theo trạng thái lộ trình</span>
          <div className="overview-distribution-bar" role="img"
            aria-label={employees ? `${notStarted} chưa bắt đầu, ${inProgress} đang thực hiện, ${completed} hoàn tất` : "Không có số liệu phân bố lộ trình"}>
            {distribution.map((item) => <span key={item.className} className={item.className}
              style={{ width: people.length ? `${item.count / people.length * 100}%` : "0%" }} />)}
          </div>
          <dl className="overview-distribution-legend">
            {distribution.map((item) => <div key={item.className} className={item.className}>
              <dt>{item.label}</dt><dd>{employees ? item.count : "—"}</dd>
            </div>)}
          </dl>
        </div>
      </div>
    </div>
    <aside className="overview-snapshot-actions">
      <h2>Cần xử lý</h2>
      {approvalError && <p className="overview-snapshot-error" role="status">Không tải được yêu cầu phê duyệt: {approvalError}</p>}
      <Link href="/hr/employees" className="overview-action-row">
        <span className="overview-action-icon alert"><CircleAlert size={20} aria-hidden="true" /></span>
        <span className="overview-action-copy"><strong>Cần hỗ trợ</strong><small>{employees ? overdue ? "Nhân viên có công việc quá hạn" : "Không có công việc quá hạn" : "Chưa có số liệu"}</small></span>
        <b>{employees ? overdue : "—"}</b>
      </Link>
      <Link href="/hr/approvals" className="overview-action-row">
        <span className="overview-action-icon pending"><Clock3 size={20} aria-hidden="true" /></span>
        <span className="overview-action-copy"><strong>Chờ phê duyệt</strong><small>{approvals ? pending.length ? `${lateSla} yêu cầu đã quá SLA` : "Không có yêu cầu chờ" : "Chưa có số liệu"}</small></span>
        <b>{approvals ? pending.length : "—"}</b>
      </Link>
    </aside>
  </section>;
}
