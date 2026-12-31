"use client";

import { useEffect, useState, type FormEvent } from "react";
import { ArrowLeft, RefreshCw } from "lucide-react";
import { api } from "@/lib/api";
import type { PlanItem } from "@/lib/plan";

export function DepartmentReviewFeedback({ item }: { item: PlanItem }) {
  const review = item.evidence?.department_review;
  if (!review?.decision) return null;
  return <div className={`inline-notice ${review.decision === "approved" ? "success" : "warning"}`} role="status">
    <strong>{review.decision === "approved" ? "Người phụ trách khoa đã xác nhận hoàn thành" : "Người phụ trách khoa đề nghị trao đổi thêm"}</strong>
    {review.reviewer_name && <p>Đánh giá bởi {review.reviewer_name}</p>}
    {review.feedback_text && <p>{review.feedback_text}</p>}
    {review.audio_file_id && <audio controls preload="none" src={`/api/v1/department-reviews/${item.id}/audio`} aria-label="Nghe nhận xét của người phụ trách khoa" />}
  </div>;
}

export function DepartmentReviewStep({ item, onSubmitted, onBack }: {
  item: PlanItem;
  onSubmitted: () => void;
  onBack?: () => void;
}) {
  const [note, setNote] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const waiting = item.status === "waiting_approval";

  useEffect(() => {
    if (!waiting) return;
    const timer = window.setInterval(onSubmitted, 15000);
    return () => window.clearInterval(timer);
  }, [onSubmitted, waiting]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!confirmed || busy) return;
    setBusy(true);
    setError("");
    try {
      await api(`/me/checklist/${item.id}/department-review`, {
        method: "POST", body: JSON.stringify({ note }),
      });
      setConfirmed(false);
      setNote("");
      onSubmitted();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Chưa gửi được yêu cầu đánh giá.");
    } finally {
      setBusy(false);
    }
  }

  return <div className="workflow-step department-review-step">
    <span className="workflow-step-label">Thực hiện tại đây · Đánh giá tại khoa</span>
    <h2>{waiting ? "Đang chờ người phụ trách khoa đánh giá" : "Gửi người phụ trách khoa đánh giá"}</h2>
    <p>{waiting
      ? "Bạn đã gửi công việc. Người phụ trách khoa sẽ xác nhận kết quả hoặc góp ý bằng chữ/ghi âm; phản hồi sẽ hiện ngay tại đây."
      : "Sau khi trao đổi và thực hành với người hướng dẫn, gửi công việc để khoa đánh giá. Bạn không cần chụp ảnh minh chứng."}</p>
    <DepartmentReviewFeedback item={item} />
    {waiting ? <button type="button" className="button secondary" onClick={onSubmitted}><RefreshCw size={15} aria-hidden="true" />Kiểm tra phản hồi</button> :
      <form onSubmit={submit}>
        <label className="evidence-note">Ghi chú ngắn (không bắt buộc)
          <textarea maxLength={1000} rows={3} value={note} onChange={event => setNote(event.target.value)}
            placeholder="Ví dụ: Đã trao đổi với người hướng dẫn trong buổi thực hành hôm nay" />
        </label>
        <label className="checkbox-field workflow-confirm">
          <input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)} required />
          Tôi đã trao đổi và sẵn sàng nhận đánh giá từ khoa.
        </label>
        {error && <p role="alert" className="inline-notice warning">{error}</p>}
        <div className="workflow-actions">
          {onBack && <button type="button" className="button secondary" onClick={onBack}><ArrowLeft size={15} aria-hidden="true" />Quay lại</button>}
          <button type="submit" className="button primary" disabled={!confirmed || busy}>{busy ? "Đang gửi…" : "Gửi đánh giá"}</button>
        </div>
      </form>}
  </div>;
}
