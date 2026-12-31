"use client";

import { useState, type ComponentType } from "react";
import { ArrowRight, Check, ChevronDown, Clock3, FileCheck2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { TaskAction } from "@/components/employee/task-action";
import { formatDate } from "@/lib/dates";
import {
  STATE_LABELS,
  actionLabelOf,
  phaseGroups,
  scheduleOf,
  stateOf,
  type ItemState,
  type PlanItem,
} from "@/lib/plan";

/** Một luồng việc của người mới, xem theo chặng: thủ tục giấy tờ (/me/procedures) hoặc đào tạo
 *  và quy trình (/me/training). Hai trang chỉ khác đầu trang, phần danh sách là một.
 *
 *  `items` đã được lọc theo luồng ở trang gọi; ở đây chỉ còn lọc theo trạng thái. Chữ trên nút
 *  lấy từ `actionLabelOf` để nó tả đúng khu thực hiện server đã chọn, không đoán lại theo nhóm.
 */

const FILTERS = [
  { id: "all", label: "Tất cả", states: ["pending", "overdue", "waiting", "done"] },
  { id: "pending", label: "Cần thực hiện", states: ["pending", "overdue"] },
  { id: "waiting", label: "Chờ xác nhận", states: ["waiting"] },
  { id: "done", label: "Đã hoàn thành", states: ["done"] },
] as const;

type Props = {
  items: PlanItem[];
  startDate: string;
  onReload: () => void;
  /** Khi cả luồng chưa có việc nào. */
  emptyText: string;
  filterLabel: string;
  PendingIcon?: ComponentType<{ size?: number }>;
};

export function TaskLane({ items, startDate, onReload, emptyText, filterLabel, PendingIcon = FileCheck2 }: Props) {
  const [filter, setFilter] = useState<string>("all");
  const selected = FILTERS.find((entry) => entry.id === filter) ?? FILTERS[0];
  const states = selected.states as readonly ItemState[];
  const visible = items.filter((item) => states.includes(stateOf(item)));
  const phases = phaseGroups(items, startDate);

  return (
    <>
      <div className="procedure-filters" aria-label={filterLabel}>
        {FILTERS.map((entry) => (
          <button type="button" key={entry.id} aria-pressed={filter === entry.id} onClick={() => setFilter(entry.id)}>
            {entry.label}
            <span>{items.filter((item) => (entry.states as readonly ItemState[]).includes(stateOf(item))).length}</span>
          </button>
        ))}
      </div>
      {!items.length && <p className="empty-state">{emptyText}</p>}
      {!!items.length && !visible.length && (
        <p role="status" className="empty-state">
          Không có mục trong trạng thái này. Chọn Tất cả để xem lộ trình.
        </p>
      )}
      <ol className="onboarding-timeline procedure-timeline" aria-label="Tiến trình theo lộ trình">
        {phases.map((phase, index) => {
          const phaseVisible = phase.items.filter((item) => states.includes(stateOf(item)));
          if (!phaseVisible.length) return null;
          const done = phase.items.every((item) => stateOf(item) === "done");
          return (
            <li
              className={`timeline-phase ${done ? "done" : phase.current ? "current" : "future"}`}
              key={phase.phase}
              aria-current={phase.current ? "step" : undefined}
            >
              <span className="timeline-marker" aria-hidden="true">
                {done ? <Check size={17} /> : index + 1}
              </span>
              <details
                className="timeline-phase-content"
                key={`${phase.phase}:${filter}`}
                open={phase.current || filter !== "all"}
              >
                <summary className="timeline-phase-heading">
                  <span>{phase.days}</span>
                  {phase.current && <span className="timeline-current">Bạn đang ở đây</span>}
                  <span>
                    {phase.items.filter((item) => stateOf(item) === "done").length}/{phase.items.length} hoàn thành
                  </span>
                  <h3>{phase.title}</h3>
                  <ChevronDown size={18} aria-hidden="true" />
                </summary>
                <ul className="procedure-items">
                  {phaseVisible.map((item) => {
                    const state = stateOf(item);
                    const { date } = scheduleOf(item);
                    return (
                      <li key={item.id}>
                        <TaskAction item={item} className="procedure-item" onAcknowledged={onReload}>
                          <span className={`timeline-task-mark ${state}`} aria-hidden="true">
                            {state === "done" ? <Check size={16} /> : state === "waiting" ? <Clock3 size={16} /> : <PendingIcon size={16} />}
                          </span>
                          <span className="procedure-item-content">
                            <strong>{item.title}</strong>
                            <span className="procedure-item-meta">
                              <span>{date ? `Hạn ${formatDate(date)}` : "Chưa ấn định hạn"}</span>
                              <span>{item.owner_name ?? "Chưa gán người phụ trách"}</span>
                            </span>
                          </span>
                          <Badge
                            tone={state === "done" ? "success" : state === "overdue" ? "danger" : state === "waiting" ? "warning" : "neutral"}
                          >
                            {STATE_LABELS[state]}
                          </Badge>
                          <span className="procedure-item-action">
                            {actionLabelOf(item)}
                            <ArrowRight size={14} aria-hidden="true" />
                          </span>
                        </TaskAction>
                      </li>
                    );
                  })}
                </ul>
              </details>
            </li>
          );
        })}
      </ol>
    </>
  );
}
