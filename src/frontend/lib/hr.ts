/** Types and calls for the HR console: /hr/employees, /hr/approvals, /hr/escalations, /hr/readiness. */

"use client";

import { api } from "./api.ts";
import type { Phase } from "./intake.ts";
import type { LearningProgress, PlanItem } from "./plan.ts";

export { useApi } from "./use-api.ts";

export type EmployeeSummary = {
  id: string;
  full_name: string;
  position: string;
  department: string;
  start_date: string;
  status: string;
  has_photo: boolean;
  completion_percent: number;
  overdue_count: number;
};

/** Một mục trong lộ trình đã tạo. HR và nhân viên đọc cùng truy vấn nên dùng cùng một kiểu. */
export type ChecklistRow = PlanItem;

export type EmployeeDetail = {
  id: string;
  full_name: string;
  email: string | null;
  login_email: string | null;
  account_active: boolean | null;
  last_login_at: string | null;
  position: string;
  department: string;
  branch: string;
  contract_type: string;
  start_date: string;
  shift: string;
  status: string;
  has_photo: boolean;
  plan_id: string | null;
  revision: number | null;
  checklist: ChecklistRow[];
  /** Tiến độ học tập, server tính từ chính `checklist` (`services/learning_progress`).
   *  Không bắt buộc: backend chưa deploy bản mới thì thiếu trường này, và trang không được vỡ. */
  learning?: LearningProgress;
};

export type Approval = {
  id: string;
  employee_id: string;
  kind: "system_access" | "access_revoke" | "policy_exception" | "plan_change";
  payload: Record<string, unknown>;
  requested_at: string;
  sla_due_at: string;
  status: string;
  full_name: string;
  position: string;
  department: string;
};

export type Escalation = {
  id: string;
  employee_id: string;
  question: string;
  topic_key: string | null;
  sensitivity: "normal" | "high";
  status: string;
  created_at: string;
  full_name: string;
  position: string;
  department: string;
};

export type Readiness = {
  date: string;
  employees: { id: string; full_name: string; start_date: string; status: string; open_items: number }[];
};

export const KIND_LABELS: Record<Approval["kind"], string> = {
  system_access: "Cấp quyền hệ thống",
  access_revoke: "Thu hồi quyền",
  policy_exception: "Ngoại lệ chính sách",
  plan_change: "Đổi lộ trình",
};

/** HR can mỗi mục của một lộ trình đang chạy: sửa chữ, đổi hạn, hoặc chốt trạng thái.
 *
 * `title` của mục phủ yêu cầu bắt buộc bị server từ chối — tiêu đề đó là tiêu đề chuẩn của bộ
 * yêu cầu. `reason` bắt buộc khi `status` là done/skipped.
 */
export type PlanItemPatch = {
  title?: string;
  description?: string | null;
  due_at?: string | null;
  owner_staff_id?: string | null;
  status?: string;
  reason?: string;
};

/** Công việc HR thêm tay cho trường hợp quy trình có sẵn không nói tới (ONB-03). */
export type PlanItemCreate = {
  title: string;
  description?: string | null;
  phase: Phase;
  due_at?: string | null;
  verify_by?: "self" | "system" | "approver";
  required?: boolean;
  reason: string;
};

export const patchPlanItem = (planId: string, itemId: string, patch: PlanItemPatch) =>
  api<PlanItem>(`/hr/plans/${planId}/items/${itemId}`, { method: "PATCH", body: JSON.stringify(patch) });

export const addPlanItem = (planId: string, item: PlanItemCreate) =>
  api<PlanItem>(`/hr/plans/${planId}/items`, { method: "POST", body: JSON.stringify(item) });

export const deletePlanItem = (planId: string, itemId: string) =>
  api<{ status: string }>(`/hr/plans/${planId}/items/${itemId}`, { method: "DELETE" });

/** Vô hiệu hoá tài khoản đăng nhập của một người mới. Hồ sơ và lộ trình vẫn giữ nguyên:
 *  mười bảng trỏ vào `users.id`, nên xoá hẳn dòng đó là bỏ dấu vết ai đã làm việc gì. */
export const deactivateAccount = (employeeId: string, reason: string) =>
  api<{ status: string; login_email: string }>(`/hr/employees/${employeeId}/account/deactivate`, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });

/** payload là jsonb tự do: hiện nguyên cặp khoá/giá trị thay vì đoán tên trường. */
export function payloadRows(payload: Record<string, unknown>) {
  return Object.entries(payload ?? {}).map(([key, value]) => [key, typeof value === "string" ? value : JSON.stringify(value)] as const);
}
