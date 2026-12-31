"use client";

import Link from "next/link";
import { useEffect, useId, useRef, useState } from "react";
import { ArrowRight, Check, Clock3, ShieldCheck, UserRound } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { formatDate } from "@/lib/dates";
import { STATE_LABELS, scheduleOf, stateOf, type PlanItem } from "@/lib/plan";
import { isDepartmentReviewTask, isReadingTask } from "@/lib/task-guidance";
import { TaskSourcePreview } from "./task-source-preview";
import "./checklist.css";

const VERIFY_LABELS: Record<PlanItem["verify_by"], string> = {
  self: "Bạn tự xác nhận",
  system: "Hệ thống ghi nhận",
  approver: "Người phụ trách xác nhận",
};

export function TaskEvent({ item, className = "", onAcknowledged }: { item: PlanItem; className?: string; onAcknowledged?: () => void }) {
  const popupRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const closeTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const pinned = useRef(false);
  const [readingOpen, setReadingOpen] = useState(false);
  const titleId = useId();
  const state = stateOf(item);
  const reading = isReadingTask(item);
  const departmentReview = isDepartmentReviewTask(item);
  const { date, time } = scheduleOf(item);

  useEffect(() => {
    function dismiss(event: Event) {
      const popup = popupRef.current;
      if (event.target instanceof Node && popup?.contains(event.target)) return;
      popup?.hidePopover();
    }
    window.addEventListener("scroll", dismiss, true);
    window.addEventListener("resize", dismiss);
    return () => {
      clearTimeout(closeTimer.current);
      window.removeEventListener("scroll", dismiss, true);
      window.removeEventListener("resize", dismiss);
    };
  }, []);

  function show() {
    clearTimeout(closeTimer.current);
    const popup = popupRef.current;
    const button = buttonRef.current;
    if (!popup || !button) return;
    if (!popup.matches(":popover-open")) popup.showPopover();
    const rect = button.getBoundingClientRect();
    const left = Math.min(Math.max(12, rect.left), window.innerWidth - popup.offsetWidth - 12);
    const top =
      rect.bottom + popup.offsetHeight + 12 < window.innerHeight
        ? rect.bottom + 8
        : Math.max(12, rect.top - popup.offsetHeight - 8);
    popup.style.left = `${left}px`;
    popup.style.top = `${top}px`;
  }

  function hideAfterHover() {
    if (pinned.current) return;
    closeTimer.current = setTimeout(() => popupRef.current?.hidePopover(), 160);
  }

  return (
    <>
      <button
        ref={buttonRef}
        className={`task-event ${state} ${className}`}
        aria-haspopup="dialog"
        aria-label={`${item.title} · ${date ? formatDate(date) : "chưa có hạn"} ${time ?? "không ấn định giờ"}`}
        onPointerEnter={(event) => {
          if (!reading && event.pointerType === "mouse") show();
        }}
        onPointerLeave={() => { if (!reading) hideAfterHover(); }}
        onBlur={(event) => {
          if (!reading && !popupRef.current?.contains(event.relatedTarget)) hideAfterHover();
        }}
        onClick={() => {
          if (reading) {
            setReadingOpen(true);
            return;
          }
          pinned.current = true;
          show();
        }}
      >
        <strong>{item.title}</strong>
        <span>
          {state === "done" ? <Check size={12} aria-hidden="true" /> : <Clock3 size={12} aria-hidden="true" />}
          {time ?? (state === "waiting" ? departmentReview ? "Chờ khoa đánh giá" : "Chờ xác nhận" : "Không ấn định giờ")}
        </span>
      </button>
      {readingOpen && <TaskSourcePreview item={item} autoOpen onAcknowledged={onAcknowledged} onClose={() => setReadingOpen(false)} />}
      {!reading && <div
        ref={popupRef}
        popover="auto"
        className="task-event-popup"
        role="dialog"
        aria-labelledby={titleId}
        onPointerEnter={() => clearTimeout(closeTimer.current)}
        onPointerLeave={hideAfterHover}
        onToggle={() => {
          if (!popupRef.current?.matches(":popover-open")) pinned.current = false;
        }}
      >
        <Badge tone={state === "overdue" ? "danger" : state === "done" ? "success" : state === "waiting" ? "warning" : "neutral"}>
          {departmentReview && state === "waiting" ? "Chờ phụ trách khoa đánh giá" : STATE_LABELS[state]}
        </Badge>
        <h3 id={titleId}>{item.title}</h3>
        <p>
          <Clock3 size={15} aria-hidden="true" />
          {date ? formatDate(date, { day: "numeric", month: "long" }) : "Chưa ấn định hạn"}
          {time ? ` · ${time}` : " · Không ấn định giờ"}
        </p>
        <p>
          <ShieldCheck size={15} aria-hidden="true" />
          {departmentReview ? "Phụ trách khoa đánh giá" : VERIFY_LABELS[item.verify_by]}
          {item.required ? " · Bắt buộc" : ""}
        </p>
        {!departmentReview && item.owner_name && (
          <p>
            <UserRound size={15} aria-hidden="true" />
            {item.owner_name}
            {item.owner_title ? ` · ${item.owner_title}` : ""}
          </p>
        )}
        {(item.description || item.rationale?.reason) && (
          <div className="task-popup-instruction">{item.description || item.rationale?.reason}</div>
        )}
        <Link
          className="button primary full"
          href={`/me/checklist/${item.id}`}
          onClick={() => popupRef.current?.hidePopover()}
        >
          {state === "done" ? "Xem chi tiết" : "Mở công việc"}
          <ArrowRight size={15} aria-hidden="true" />
        </Link>
      </div>}
    </>
  );
}
