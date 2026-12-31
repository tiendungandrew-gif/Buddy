"use client";

import { useState, type FormEvent } from "react";
import { Check, CheckCheck, LockKeyhole, ShieldCheck, X } from "lucide-react";
import { Avatar } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Modal } from "@/components/ui/modal";
import { api } from "@/lib/api";
import { KIND_LABELS, payloadRows, useApi, type Approval } from "@/lib/hr";
import { formatDate } from "@/lib/dates";

export function ApprovalList() {
  const [filter, setFilter] = useState("all");
  const [selected, setSelected] = useState<{ approval: Approval; result: "approve" | "reject" } | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const { data, error, reload } = useApi<Approval[]>("/hr/approvals?status=pending");
  const pending = data ?? [];
  const isOverdue = (item: Approval) => new Date(item.sla_due_at) < new Date();
  const visible = pending.filter((item) => filter !== "overdue" || isOverdue(item));

  async function decide(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected || busy) return;
    const reason = String(new FormData(event.currentTarget).get("reason") ?? "").trim();
    if (!reason) return;
    setBusy(true);
    try {
      await api(`/hr/approvals/${selected.approval.id}/decide`, {
        method: "POST",
        body: JSON.stringify({ decision: selected.result, reason }),
      });
      setMessage(
        `${selected.result === "approve" ? "Đã phê duyệt" : "Đã từ chối"} yêu cầu của ${selected.approval.full_name}.`,
      );
      setSelected(null);
      reload();
    } catch (cause) {
      setMessage(cause instanceof Error ? cause.message : "Không ghi được quyết định.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="section-toolbar">
        <div className="tabs">
          <button className={filter === "all" ? "active" : ""} aria-pressed={filter === "all"} onClick={() => setFilter("all")}>
            Chờ duyệt <span>{pending.length}</span>
          </button>
          <button
            className={filter === "overdue" ? "active" : ""}
            aria-pressed={filter === "overdue"}
            onClick={() => setFilter("overdue")}
          >
            Quá SLA <span>{pending.filter(isOverdue).length}</span>
          </button>
        </div>
        <span className="soft-label">
          <LockKeyhole size={14} aria-hidden="true" />
          Mọi quyết định đều cần người duyệt
        </span>
      </div>
      <div className="approval-grid">
        {visible.map((item) => (
          <article className="panel approval-card" key={item.id}>
            <div className="approval-top">
              <span className="approval-system">
                <ShieldCheck size={23} aria-hidden="true" />
              </span>
              <Badge tone={isOverdue(item) ? "danger" : "neutral"}>{isOverdue(item) ? "Quá SLA" : "Chờ phê duyệt"}</Badge>
            </div>
            <h2>{KIND_LABELS[item.kind] ?? item.kind}</h2>
            <div className="person-cell">
              <Avatar name={item.full_name} />
              <span>
                <strong>{item.full_name}</strong>
                <small>
                  {item.position} · {item.department}
                </small>
              </span>
            </div>
            <dl className="request-details">
              {payloadRows(item.payload).map(([key, value]) => (
                <div key={key}>
                  <dt>{key}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
              <div>
                <dt>Yêu cầu lúc</dt>
                <dd>{formatDate(item.requested_at, { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}</dd>
              </div>
              <div>
                <dt>Hạn SLA</dt>
                <dd>{formatDate(item.sla_due_at, { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}</dd>
              </div>
            </dl>
            <div className="approval-actions">
              <button className="button primary" disabled={busy} onClick={() => setSelected({ approval: item, result: "approve" })}>
                <Check size={17} aria-hidden="true" />
                Phê duyệt
              </button>
              <button className="button secondary" disabled={busy} onClick={() => setSelected({ approval: item, result: "reject" })}>
                <X size={17} aria-hidden="true" />
                Từ chối
              </button>
            </div>
          </article>
        ))}
      </div>
      {!visible.length && (
        <div className="panel empty-state">
          <CheckCheck size={32} aria-hidden="true" />
          <h2>{!data ? "Đang tải hàng đợi…" : filter === "overdue" ? "Không còn yêu cầu quá SLA" : "Không có yêu cầu chờ duyệt"}</h2>
          <p>
            {filter === "overdue"
              ? "Bạn có thể xem các yêu cầu còn lại ở mục Chờ duyệt."
              : "Yêu cầu cấp quyền và ngoại lệ chính sách sẽ hiện ở đây khi agent chuyển lên."}
          </p>
        </div>
      )}
      {(message || error) && (
        <p role="status" className="form-status">
          {message || error}
        </p>
      )}
      {selected && (
        <Modal title={selected.result === "approve" ? "Xác nhận phê duyệt" : "Từ chối yêu cầu"} onClose={() => setSelected(null)}>
          <form method="post" onSubmit={decide} className="form-stack">
            <p>Quyết định được ghi vào hồ sơ yêu cầu kèm người duyệt và thời điểm.</p>
            {selected.result === "approve" && <p>Với phiếu cấp quyền, chỉ xác nhận sau khi IT đã cấp tài khoản/quyền ở hệ thống đích. Ứng dụng chưa tự cấp quyền trên HIS/EMR.</p>}
            <label>
              Lý do quyết định
              <textarea name="reason" required minLength={10} maxLength={1000} rows={3} placeholder="Nhập căn cứ phê duyệt hoặc lý do từ chối…" />
            </label>
            <div className="form-actions">
              <button className="button secondary" type="button" onClick={() => setSelected(null)}>
                Hủy
              </button>
              <button className="button primary" type="submit" disabled={busy}>
                {busy ? "Đang ghi…" : selected.result === "approve" ? "Xác nhận phê duyệt" : "Xác nhận từ chối"}
              </button>
            </div>
          </form>
        </Modal>
      )}
    </>
  );
}
