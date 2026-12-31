"use client";

import Link from "next/link";
import { useState, type ReactNode } from "react";
import type { PlanItem } from "@/lib/plan";
import { isReadingTask } from "@/lib/task-guidance";
import { TaskSourcePreview } from "./task-source-preview";

export function TaskAction({ item, children, className, dataTour, onAcknowledged }: {
  item: PlanItem;
  children: ReactNode;
  className?: string;
  dataTour?: string;
  onAcknowledged?: () => void;
}) {
  const [readingOpen, setReadingOpen] = useState(false);

  if (!isReadingTask(item)) return <Link href={`/me/checklist/${item.id}`} className={className} data-tour={dataTour}>{children}</Link>;

  return <>
    <button type="button" className={`task-reading-action ${className ?? ""}`} data-tour={dataTour} onClick={() => setReadingOpen(true)}>{children}</button>
    {readingOpen && <TaskSourcePreview item={item} autoOpen onAcknowledged={onAcknowledged} onClose={() => setReadingOpen(false)} />}
  </>;
}
