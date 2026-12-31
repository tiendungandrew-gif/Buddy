/** Console trưởng khoa: `/approver/*`. Cùng hình dạng dữ liệu với `/hr/*`, khác ở phạm vi.
 *
 * Phạm vi do SERVER quyết định, suy từ `staff.department` của tài khoản đang đăng nhập
 * (`api/policies.scoped_department`). Không có chỗ nào ở FE khai khoa, và không nên có: để FE
 * gửi khoa lên thì gửi khoa nào cũng được.
 */

"use client";

import { api } from "./api.ts";

export { useApi } from "./use-api.ts";
export type { Approval, EmployeeDetail, EmployeeSummary } from "./hr.ts";
export { KIND_LABELS, payloadRows } from "./hr.ts";

/** Một mục học đang bế tắc, kèm tên người để trưởng khoa biết gọi ai. */
export type SupportEntry = {
  item_id: string;
  title: string;
  group: string;
  reason: string;
  employee_id: string;
  full_name: string;
};

export type DeptOverview = {
  department: string;
  employees: number;
  overdue: number;
  pending_approvals: number;
  needs_support: SupportEntry[];
};

export type DeptReadiness = {
  date: string;
  employees: { id: string; full_name: string; start_date: string; status: string; open_items: number }[];
};

/** Quyết một phiếu của khoa mình. Server chặn `kind` ngoài quyền và phiếu ngoài khoa bằng 404. */
export const decideApproval = (approvalId: string, decision: "approve" | "reject", reason?: string) =>
  api<{ id: string; status: string }>(`/approver/approvals/${approvalId}/decide`, {
    method: "POST",
    body: JSON.stringify({ decision, reason: reason || null }),
  });
