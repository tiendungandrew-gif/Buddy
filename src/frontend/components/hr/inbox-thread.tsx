"use client";

import { useState, type FormEvent } from "react";
import { CheckCheck, Send } from "lucide-react";
import { Avatar } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { api } from "@/lib/api";
import { useApi, type Escalation } from "@/lib/hr";
import { formatDate } from "@/lib/dates";

export function InboxThread() {
  const { data, error, reload } = useApi<Escalation[]>("/hr/escalations");
  const [openId, setOpenId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const items = data ?? [];
  const current = items.find((item) => item.id === openId) ?? items[0] ?? null;

  async function reply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!current || busy) return;
    const form = event.currentTarget;
    const answer = String(new FormData(form).get("reply") ?? "").trim();
    if (!answer) return;
    setBusy(true);
    try {
      await api(`/hr/escalations/${current.id}/answer`, { method: "POST", body: JSON.stringify({ answer }) });
      form.reset();
      setOpenId(null);
      setMessage("Đã gửi câu trả lời cho nhân viên.");
      reload();
    } catch (cause) {
      setMessage(cause instanceof Error ? cause.message : "Không gửi được câu trả lời.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="inbox-layout">
      <aside className="panel inbox-list">
        <h2>
          Cần HR xác nhận <span className="count-pill">{items.length}</span>
        </h2>
        {items.map((item) => (
          <button
            key={item.id}
            className="inbox-contact"
            aria-pressed={current?.id === item.id}
            onClick={() => setOpenId(item.id)}
          >
            <Avatar name={item.full_name} />
            <span>
              <strong>{item.full_name}</strong>
              <small>{item.question}</small>
            </span>
          </button>
        ))}
        {!items.length && <p className="empty-state">{data ? "Không có câu hỏi nào đang chờ." : "Đang tải…"}</p>}
      </aside>
      <section className="panel inbox-conversation">
        {current ? (
          <>
            <div className="panel-heading">
              <div>
                <h2>{current.full_name}</h2>
                <p>
                  {current.position} · {current.department} · chuyển HR lúc{" "}
                  {formatDate(current.created_at, { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}
                </p>
              </div>
              <Badge tone={current.sensitivity === "high" ? "danger" : "neutral"}>
                {current.sensitivity === "high" ? "Nhạy cảm" : "Nhân viên chủ động chuyển"}
              </Badge>
            </div>
            <div className="thread-body">
              <div className="chat-bubble employee-message">
                <p>{current.question}</p>
                <small>
                  {current.full_name} ·{" "}
                  {formatDate(current.created_at, { hour: "2-digit", minute: "2-digit" })}
                </small>
              </div>
              <div className="agent-escalation">
                <CheckCheck size={18} aria-hidden="true" />
                <p>Buddy chưa có căn cứ cho trường hợp này. Câu hỏi đã được chuyển HR, chưa tự đưa ra quyết định.</p>
              </div>
            </div>
            <form method="post" className="reply-form" onSubmit={reply}>
              <label className="sr-only" htmlFor="hr-reply">
                Phản hồi cho nhân viên
              </label>
              <textarea id="hr-reply" name="reply" required rows={3} maxLength={2000} placeholder="Nhập phản hồi rõ ràng và bước tiếp theo…" />
              <div className="form-actions">
                <span className="soft-label">Câu trả lời được gửi tới nhân viên và đóng câu hỏi.</span>
                <button className="button primary" type="submit" disabled={busy}>
                  <Send size={16} aria-hidden="true" />
                  {busy ? "Đang gửi…" : "Gửi phản hồi"}
                </button>
              </div>
            </form>
          </>
        ) : (
          <p className="empty-state">Chọn một câu hỏi ở cột bên trái.</p>
        )}
        {(message || error) && (
          <p role="status" className="form-status">
            {message || error}
          </p>
        )}
      </section>
    </div>
  );
}
