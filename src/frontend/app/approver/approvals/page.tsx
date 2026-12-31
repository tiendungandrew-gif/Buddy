"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { ArrowRight, ShieldCheck } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { PageHeading } from "@/components/ui/page-heading";
import { KIND_LABELS, decideApproval, payloadRows, useApi, type Approval } from "@/lib/dept";
import { formatDate } from "@/lib/dates";

/** Phiếu chờ trưởng khoa quyết.
 *
 * Danh sách này KHÔNG có `policy_exception`: ngoại lệ chính sách là việc HR, và trưởng khoa
 * thường chính là người xin ngoại lệ. Lọc nằm ở server (`DECIDABLE_KINDS`), cả ở truy vấn đọc
 * lẫn trong câu UPDATE — nên không có cách nào bấm duyệt một phiếu không hiện ra ở đây.
 */
export default function DeptApprovalsPage() {
  const { data, error, reload } = useApi<Approval[]>("/approver/approvals?status=pending");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  async function decide(approvalId: string, event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = new FormData(event.currentTarget);
    const decision = String(form.get("decision")) as "approve" | "reject";
    const reason = String(form.get("reason") ?? "").trim();
    setBusy(true);
    setMessage("");
    try {
      await decideApproval(approvalId, decision, reason);
      setMessage(decision === "approve" ? "Đã duyệt phiếu." : "Đã từ chối phiếu.");
      reload();
    } catch (cause) {
      setMessage(cause instanceof Error ? cause.message : "Không xử lý được phiếu này.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeading
        title="Phê duyệt của khoa"
        description="Phiếu cấp quyền, thu hồi quyền và đổi lộ trình của người mới trong khoa bạn phụ trách."
      />
      {error && <p role="alert" className="inline-notice warning">{error}</p>}
      {message && <p role="status" className="form-status">{message}</p>}

      {data?.map((approval) => (
        <section className="panel request-card" key={approval.id}>
          <div className="panel-heading">
            <div>
              <h2>
                <ShieldCheck size={19} aria-hidden="true" /> {KIND_LABELS[approval.kind] ?? approval.kind}
              </h2>
              <p>
                <Link className="text-link" href={`/approver/employees/${approval.employee_id}`}>
                  {approval.full_name} <ArrowRight size={13} aria-hidden="true" />
                </Link>
                {" · "}{approval.position}
              </p>
            </div>
            <Badge tone={new Date(approval.sla_due_at) < new Date() ? "warning" : "neutral"}>
              Hạn {formatDate(approval.sla_due_at, { day: "2-digit", month: "2-digit" })}
            </Badge>
          </div>
          <dl className="request-details">
            {payloadRows(approval.payload).map(([key, value]) => (
              <div key={key}>
                <dt>{key}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          <form method="post" className="form-stack" onSubmit={(event) => decide(approval.id, event)}>
            <label>
              Quyết định
              <select name="decision">
                <option value="approve">Duyệt</option>
                <option value="reject">Từ chối</option>
              </select>
            </label>
            <label>
              Căn cứ
              <textarea name="reason" maxLength={2000}
                placeholder="Ví dụ: vị trí này cần quyền ghi hồ sơ bệnh án trên HIS" />
            </label>
            <button type="submit" className="button primary" disabled={busy}>Lưu quyết định</button>
          </form>
        </section>
      ))}

      {data && !data.length && (
        <p className="empty-state">Không có phiếu nào đang chờ bạn quyết.</p>
      )}
      {!data && !error && <p className="empty-state">Đang tải phiếu chờ duyệt…</p>}
    </>
  );
}
