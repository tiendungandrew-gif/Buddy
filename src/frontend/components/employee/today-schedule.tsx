"use client";

import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { useApi } from "@/lib/use-api";
import type { PlanItem } from "@/lib/plan";
import { stateOf } from "@/lib/plan";
import { TaskEvent } from "./task-event";

/** Việc đến hạn hôm nay hoặc đã quá hạn, do server chọn (`/me/today`) chứ không lọc lại ở FE:
 * "hôm nay" phải tính theo múi giờ của tổ chức, không theo máy người xem. */
export function TodaySchedule() {
  const { data, error, reload } = useApi<PlanItem[]>("/me/today");
  const items = [...(data ?? [])].sort(
    (a, b) => Number(stateOf(b) === "overdue") - Number(stateOf(a) === "overdue"),
  );

  return (
    <section className="today-schedule">
      <div className="section-heading">
        <h2>
          Hôm nay của bạn <span className="count-pill">{items.length}</span>
        </h2>
        <Link className="text-link" href="/me/checklist">
          Mở lịch công việc
          <ArrowRight size={15} aria-hidden="true" />
        </Link>
      </div>
      <div className="today-schedule-list">
        {items.map((item) => (
          <TaskEvent key={item.id} item={item} className="today-schedule-event" onAcknowledged={reload} />
        ))}
      </div>
      {error && (
        <p role="alert" className="inline-notice warning">
          {error}
        </p>
      )}
      {!error && !items.length && (
        <p className="inline-notice success">
          Bạn đã hoàn tất các công việc hôm nay. Xem lịch để chuẩn bị cho bước tiếp theo.
        </p>
      )}
    </section>
  );
}
