"use client";

import { useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import { useAccessRequests } from "@/lib/employee";
import type { PlanItem } from "@/lib/plan";

export function AccessRequestForm({ item, onSubmitted }: { item: PlanItem; onSubmitted: () => void }) {
  const requests = useAccessRequests();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const latest = requests.data?.find((entry) => entry.plan_item_id === item.id);
  const locked = item.status === "done" || latest?.status === "pending";
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      await api(`/me/checklist/${item.id}/access-request`, {
        method: "POST",
        body: JSON.stringify({ system: form.get("system"), permissions: form.get("permissions"), reason: form.get("reason") }),
      });
      requests.reload();
      onSubmitted();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Không gửi được phiếu."); }
    finally { setBusy(false); }
  }
  return <form method="post" className="panel form-stack" onSubmit={submit}>
    <h2>Phiếu yêu cầu cấp quyền</h2>
    <p>Hồ sơ nhân viên được lấy từ tài khoản đang đăng nhập. Gửi phiếu này sẽ tạo yêu cầu thật trong hàng đợi HR.</p>
    {latest && <p role="status">{latest.status === "pending" ? "Đang chờ HR xử lý" : latest.status === "approved" ? "HR đã xác nhận cấp quyền" : "Yêu cầu chưa được chấp thuận"}{latest.reason && ` · ${latest.reason}`}</p>}
    <fieldset disabled={busy || locked} className="form-stack">
      <label>Hệ thống<input name="system" required maxLength={100} placeholder="Ví dụ: HIS" /></label>
      <label>Quyền cần dùng<input name="permissions" required maxLength={500} placeholder="Vai trò và phạm vi cần cấp" /></label>
      <label>Lý do<textarea name="reason" required minLength={3} maxLength={2000} /></label>
      <button className="button primary" type="submit">{busy ? "Đang gửi…" : "Gửi yêu cầu cho HR"}</button>
    </fieldset>
    {(error || requests.error) && <p role="alert">{error || requests.error}</p>}
  </form>;
}
