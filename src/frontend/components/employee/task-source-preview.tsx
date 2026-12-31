"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { BookOpen, ExternalLink, X } from "lucide-react";
import { api } from "@/lib/api";
import type { PlanItem } from "@/lib/plan";
import { isGuidedLearningTask, isReadingTask } from "@/lib/task-guidance";
import { emitRobotTaskCompleted } from "@/lib/robot-events";
import "./task-workflow.css";


type SourcePreview = {
  document_id: string;
  title: string;
  version: string;
  quote: string | null;
  excerpt: string;
  has_file: boolean;
};

export function TaskSourcePreview({ item, onAcknowledged, autoOpen = false, onClose }: {
  item: PlanItem;
  onAcknowledged?: () => void;
  autoOpen?: boolean;
  onClose?: () => void;
}) {
  const source = item.rationale?.requirement_source ?? item.rationale?.citation;
  const dialog = useRef<HTMLDialogElement>(null);
  const readingPane = useRef<HTMLDivElement>(null);
  const [preview, setPreview] = useState<SourcePreview | null>(null);
  const [error, setError] = useState("");
  const [ackError, setAckError] = useState(""); // hiện ngay dưới nút xác nhận: lỗi ở đầu hộp thoại thì người cuộn tới cuối không thấy
  const [loading, setLoading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [confirmed, setConfirmed] = useState(false);
  const [saving, setSaving] = useState(false);
  const reading = isReadingTask(item);
  const alreadyAcknowledged = Boolean(item.evidence?.reading_receipt);
  const canAcknowledge = !alreadyAcknowledged && !["done", "skipped", "blocked"].includes(item.status);

  function updateProgress() {
    const pane = readingPane.current;
    if (!pane) return;
    const percent = pane.scrollTop + pane.clientHeight >= pane.scrollHeight - 2
      ? 100 : Math.min(100, Math.floor((pane.scrollTop + pane.clientHeight) / pane.scrollHeight * 100));
    setProgress(previous => Math.max(previous, percent));
  }

  useEffect(() => {
    if (!preview || !reading) return;
    const timer = window.setTimeout(updateProgress, 0);
    return () => window.clearTimeout(timer);
  }, [preview, reading]);

  const openPreview = useCallback(async () => {
    if (!dialog.current?.open) dialog.current?.showModal();
    setLoading(true);
    setError("");
    setAckError("");
    setPreview(null);
    setProgress(0);
    setConfirmed(false);
    if (!source?.document_id) {
      setError("Chưa gắn văn bản hoặc phần cần đọc với công việc này. Liên hệ HR để nhận tài liệu chính xác.");
      setLoading(false);
      return;
    }
    try {
      setPreview(await api<SourcePreview>(`/me/checklist/${item.id}/source-preview`));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Không mở được tài liệu nguồn.");
    } finally {
      setLoading(false);
    }
  }, [item.id, source?.document_id]);

  useEffect(() => {
    if (!autoOpen) return;
    const timer = window.setTimeout(() => void openPreview(), 0);
    return () => window.clearTimeout(timer);
  }, [autoOpen, openPreview]);

  async function acknowledgeReading() {
    if (!preview || progress < 100 || !confirmed || saving) return;
    setSaving(true);
    setAckError("");
    try {
      await api(`/me/checklist/${item.id}/reading-acknowledgment`, {
        method: "POST",
        body: JSON.stringify({ document_id: preview.document_id, version: preview.version, progress: 100, acknowledged: true }),
      });
      emitRobotTaskCompleted(item.title);
      onAcknowledged?.();
      dialog.current?.close();
    } catch (cause) {
      setAckError(cause instanceof Error ? cause.message : "Không lưu được xác nhận đọc.");
    } finally {
      setSaving(false);
    }
  }

  const documentDialog = <dialog ref={dialog} className="workflow-source-dialog" aria-label={item.title} onClose={onClose}>
      {autoOpen && <div className="workflow-source-task"><strong>{item.title}</strong><p>{item.description || "Đọc phần văn bản được giao rồi xác nhận ngay tại đây."}</p></div>}
      <div className="workflow-source-dialog-heading">
        <div><span>Văn bản nguồn · phần liên quan</span><h2>{preview?.title || source?.title || "Tài liệu công việc"}</h2></div>
        <button type="button" className="icon-button" aria-label="Đóng xem trước" onClick={() => dialog.current?.close()}><X size={20} /></button>
      </div>
      {loading && <p role="status">Đang tải đoạn văn bản…</p>}
      {error && <p role="alert" className="inline-notice warning">{error}</p>}
      {preview && !loading && <>
        <p>Phiên bản {preview.version}. Đoạn dưới đây được lấy từ văn bản đã phát hành cho công việc này.</p>
        {preview.quote && <blockquote className="workflow-source-quote"><strong>Câu làm căn cứ:</strong> {preview.quote}</blockquote>}
        {reading && <div className="workflow-reading-progress"><span>Tiến độ xem phần được giao</span><strong>{progress}%</strong><progress value={progress} max={100} aria-label="Tiến độ xem văn bản" /></div>}
        <div ref={readingPane} className="workflow-source-excerpt" onScroll={reading ? updateProgress : undefined}>{preview.excerpt}</div>
        {reading && canAcknowledge && <div className="workflow-reading-actions">
          <p>Cuộn đến cuối đoạn để mở xác nhận. Tiến độ chỉ ghi nhận phần văn bản đã hiển thị; bạn cần tự xác nhận đã đọc nội dung.</p>
          <label className="checkbox-field"><input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)} disabled={progress < 100 || saving} />Tôi xác nhận đã đọc phần văn bản được giao.</label>
          <button type="button" className="button primary" disabled={progress < 100 || !confirmed || saving} onClick={acknowledgeReading}>{saving ? "Đang lưu…" : "Xác nhận đã đọc · Mở bài ôn tập"}</button>
          {ackError && <p role="alert" className="inline-notice warning">{ackError}</p>}
          {/ký/i.test(item.title) && <small>Việc ký nhận theo quy định vẫn cần HR hoặc người phụ trách kiểm tra riêng.</small>}
        </div>}
        {reading && alreadyAcknowledged && <p role="status" className="inline-notice success">Đã ghi nhận xác nhận đọc. {item.status === "done" ? "Công việc đã hoàn thành." : "Đang chờ người phụ trách xác nhận."}</p>}
        {preview.has_file && <a className="button secondary" href={`/api/v1/me/knowledge/documents/${preview.document_id}/file`} target="_blank" rel="noreferrer">
          Mở toàn văn <ExternalLink size={16} aria-hidden="true" />
        </a>}
      </>}
    </dialog>;

  if (autoOpen) return documentDialog;

  return <section className="panel workflow-source-card" aria-label="Hướng dẫn và tài liệu công việc">
    <h2>Cần đọc và làm gì?</h2>
    <p style={{ whiteSpace: "pre-line" }}>{item.description || "Công việc chưa có hướng dẫn cụ thể. Hãy hỏi HR hoặc người phụ trách trước khi thực hiện."}</p>
    {source?.document_id ? <>
      <span className="workflow-source-caption">Văn bản làm căn cứ</span>
      <button type="button" className="workflow-source-open" onClick={openPreview}>
        <BookOpen size={18} aria-hidden="true" />
        <span>{source.title || "Mở văn bản nguồn"}</span>
        <span>Đọc đoạn liên quan</span>
      </button>
      {reading && alreadyAcknowledged && <p role="status" className="inline-notice success">Đã ghi nhận bạn xem hết phần văn bản được giao và xác nhận đã đọc. {item.status === "done" ? "Công việc đã hoàn thành." : item.surface === "quiz" ? "Còn bài ôn tập 3 câu ở dưới." : "Đang chờ người phụ trách xác nhận."}</p>}
    </> : (reading || (["upload", "evidence"].includes(item.action_type) && !isGuidedLearningTask(item))) && <p className="inline-notice warning">Chưa gắn văn bản hoặc phần cần đọc với công việc này. Liên hệ HR để nhận tài liệu chính xác trước khi xác nhận.</p>}
    {documentDialog}
  </section>;
}
