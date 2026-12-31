"use client";

import Link from "next/link";
import Image from "next/image";
import { useState } from "react";
import { ArrowUpRight, Search, SlidersHorizontal, Users } from "lucide-react";
import { Avatar } from "@/components/ui/avatar";
import { useApi, type EmployeeSummary } from "@/lib/hr";
import { formatDate } from "@/lib/dates";

/** Roster người mới. `basePath` quyết định nguồn: `/hr` toàn tổ chức, `/dept` chỉ khoa mình. */
export function EmployeeTable({
  basePath = "/hr",
  initialQuery = "",
  limit,
}: {
  basePath?: string;
  initialQuery?: string;
  limit?: number;
}) {
  const [query, setQuery] = useState(initialQuery);
  const [filter, setFilter] = useState("all");
  const [department, setDepartment] = useState("all");
  const { data, error } = useApi<EmployeeSummary[]>(`${basePath}/employees`);
  const employees = data ?? [];
  const needle = query.trim().toLowerCase();
  const filtered = employees.filter(
    (person) =>
      `${person.full_name} ${person.position} ${person.department}`.toLowerCase().includes(needle) &&
      (filter === "all" ||
        (filter === "attention" && person.overdue_count > 0) ||
        (filter === "done" && person.completion_percent === 100)) &&
      (department === "all" || person.department === department),
  );
  const visible = limit ? filtered.slice(0, limit) : filtered;
  return (
    <section className="panel employee-panel">
      <div className="panel-heading">
        <div>
          <h2>
            Hành trình nhân viên <span className="count-pill">{employees.length}</span>
          </h2>
          <p>Theo sát từng bước, hỗ trợ đúng lúc.</p>
        </div>
        {limit && (
          <Link className="text-link" href={`${basePath}/employees`}>
            Xem tất cả <ArrowUpRight size={15} aria-hidden="true" />
          </Link>
        )}
      </div>
      <div className="table-toolbar">
        <div className="tabs" aria-label="Lọc trạng thái">
          {[
            { value: "all", label: "Tất cả", count: employees.length },
            {
              value: "attention",
              label: "Cần chú ý",
              count: employees.filter((person) => person.overdue_count > 0).length,
            },
            {
              value: "done",
              label: "Hoàn thành",
              count: employees.filter((person) => person.completion_percent === 100).length,
            },
          ].map((tab) => (
            <button
              key={tab.value}
              className={filter === tab.value ? "active" : ""}
              aria-pressed={filter === tab.value}
              onClick={() => setFilter(tab.value)}
            >
              {tab.label}
              <span>{tab.count}</span>
            </button>
          ))}
        </div>
        <div className="table-controls">
          <label className="search-field">
            <Search size={16} aria-hidden="true" />
            <input
              name="employee-search"
              aria-label="Tìm nhân viên trong danh sách"
              autoComplete="off"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Tìm nhân viên…"
            />
          </label>
          {!limit && (
            <label className="select-field">
              <SlidersHorizontal size={16} aria-hidden="true" />
              <select
                name="department"
                aria-label="Lọc phòng ban"
                value={department}
                onChange={(event) => setDepartment(event.target.value)}
              >
                <option value="all">Mọi phòng ban</option>
                {[...new Set(employees.map((person) => person.department))].map((name) => (
                  <option key={name}>{name}</option>
                ))}
              </select>
            </label>
          )}
        </div>
      </div>
      <ul className="employee-card-grid" aria-label="Hành trình nhân viên">
        {visible.map((person) => {
          const progress = Math.round(Math.min(100, Math.max(0, person.completion_percent)));
          const hasDemoPortrait = person.id === "9c48a15c-ee5f-4dee-a174-1a606f1c2235";
          return (
            <li key={person.id}>
              <Link className="employee-summary-card" href={`${basePath}/employees/${person.id}`} aria-label={`Xem hồ sơ ${person.full_name}, hoàn thành ${progress}%${person.overdue_count ? `, ${person.overdue_count} việc quá hạn` : ""}`}>
                <div className="employee-summary-top">
                  <span className="employee-summary-avatar">
                    {person.has_photo ? <Image unoptimized src={`/api/v1${basePath}/employees/${person.id}/photo`} alt="" fill sizes="64px" /> : hasDemoPortrait ? <Image src="/demo-doctor-portrait.jpg" alt="" fill sizes="64px" /> : <Avatar name={person.full_name} />}
                  </span>
                  <div className="employee-summary-identity">
                    <strong>{person.full_name}</strong>
                    <span>{person.position} · {person.department}</span>
                  </div>
                  <ArrowUpRight size={18} aria-hidden="true" className="employee-summary-arrow" />
                </div>
                <div className="employee-summary-progress-label">
                  <span>Tiến độ hội nhập</span>
                  <strong>{progress}%</strong>
                </div>
                <progress max={100} value={progress} aria-label={`Tiến độ hội nhập của ${person.full_name}`} />
                <div className="employee-summary-meta">
                  <span>Bắt đầu {formatDate(person.start_date)}</span>
                  <span className={person.overdue_count > 0 ? "employee-summary-overdue" : ""}>
                    {person.overdue_count > 0 ? `${person.overdue_count} việc quá hạn` : progress === 100 ? "Hoàn thành" : "Không có việc quá hạn"}
                  </span>
                </div>
              </Link>
            </li>
          );
        })}
      </ul>
      {!visible.length && (
        <div className="empty-state">
          <Users size={28} aria-hidden="true" />
          <h3>{data ? "Chưa tìm thấy nhân viên phù hợp" : "Đang tải danh sách…"}</h3>
          <p>{employees.length ? "Thử tên khác hoặc chọn lại bộ lọc." : "Nhân viên xuất hiện ở đây sau khi bạn duyệt và tạo một đợt tuyển."}</p>
          {employees.length > 0 && (
            <button
              className="button secondary"
              onClick={() => {
                setQuery("");
                setFilter("all");
                setDepartment("all");
              }}
            >
              Xóa bộ lọc
            </button>
          )}
        </div>
      )}
      {error && <p role="status" className="form-status">{error}</p>}
    </section>
  );
}
