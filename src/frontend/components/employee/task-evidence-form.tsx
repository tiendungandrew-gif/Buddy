"use client";

import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import Image from "next/image";
import { ArrowLeft, Check, FileText, Upload, X } from "lucide-react";
import { EVIDENCE_ACCEPT, evidenceFileError } from "@/lib/task-evidence";
import type { EvidenceInput } from "@/lib/employee";
import type { PlanItem } from "@/lib/plan";
import { evidenceGuidance } from "@/lib/task-guidance";

type Attachment = { file: File; url: string };

/** Nộp tệp minh chứng và ghi chú, rồi chờ người phụ trách xác nhận. */
export function TaskEvidenceForm({
  item,
  onSubmit,
  onBack,
}: {
  item: PlanItem;
  onSubmit: (evidence: EvidenceInput) => Promise<string>;
  onBack?: () => void;
}) {
  const inputId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const urls = useRef<string[]>([]);
  const [attachments, setAttachments] = useState<Attachment[]>([]);
  const [note, setNote] = useState(item.evidence?.note ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState(false);
  const guidance = evidenceGuidance(item);

  // Bản đã nộp là của server, không phải của trình duyệt này: mở lại trên máy khác vẫn thấy.
  const submitted = item.evidence;
  const locked = item.status === "waiting_approval" && Boolean(submitted) && !editing;

  function replaceFiles(files: File[]) {
    urls.current.forEach((url) => URL.revokeObjectURL(url));
    const next = files.map((file) => ({ file, url: URL.createObjectURL(file) }));
    urls.current = next.map((entry) => entry.url);
    setAttachments(next);
  }

  useEffect(() => () => urls.current.forEach((url) => URL.revokeObjectURL(url)), []);

  function selectFiles(files: File[]) {
    const next = [...attachments.map((entry) => entry.file), ...files];
    const validation = evidenceFileError(next);
    if (validation) {
      setError(validation);
      return;
    }
    replaceFiles(next);
    setError("");
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const files = attachments.map((entry) => entry.file);
    // Cho phép nộp chỉ bằng ghi chú: nhiều việc chỉ cần một dòng xác nhận, không có tệp nào.
    if (files.length) {
      const validation = evidenceFileError(files);
      if (validation) {
        setError(validation);
        inputRef.current?.focus();
        return;
      }
    } else if (!note.trim()) {
      setError("Thêm một ghi chú hoặc chọn ít nhất một tệp minh chứng.");
      return;
    }
    setBusy(true);
    setError("");
    const message = await onSubmit({
      note: note.trim(),
      files,
    });
    setBusy(false);
    if (message) setError(message);
    else setEditing(false);
  }

  return (
    <form method="post" className="workflow-step evidence-form" onSubmit={submit} aria-busy={busy}>
      <span className="workflow-step-label">Thực hiện tại đây</span>
      <h2>{locked ? "Thông tin đã gửi" : guidance.title}</h2>
      {submitted?.review_note && <p className="inline-notice">HR: {submitted.review_note}</p>}
      <p>{guidance.description} Công việc hoàn thành sau khi người phụ trách xác nhận.</p>
      {guidance.fileLabel && <p className="inline-notice">
        Tệp được lưu để người phụ trách đối chiếu. Không đính kèm thông tin người bệnh.
      </p>}
      {locked && submitted && (
        <p role="status" className="inline-notice success">
          <Check size={18} aria-hidden="true" />
          Chờ xác nhận · đã nộp
          {submitted.submitted_at ? ` lúc ${new Date(submitted.submitted_at).toLocaleString("vi-VN")}` : ""}
          {submitted.files?.length ? ` · ${submitted.files.length} tệp` : ""}
        </p>
      )}
      {locked && !!submitted?.files?.length && (
        <ul className="evidence-files">
          {submitted.files.map((file) => (
            <li key={file.name}>
              {file.id ? <a href={`/api/v1/evidence-files/${file.id}`} target="_blank" rel="noreferrer">Tải {file.name}</a> : <span>
                <FileText size={32} aria-hidden="true" />
                <span>
                  <strong>{file.name}</strong>
                  <small>{(file.size / 1024 / 1024).toFixed(2)} MB · đã ghi nhận</small>
                </span>
              </span>}
            </li>
          ))}
        </ul>
      )}
      <fieldset disabled={busy || locked} className="evidence-fields">
        {!locked && guidance.fileLabel && (
          <div className="evidence-picker">
            <label htmlFor={inputId}>
              <Upload size={22} aria-hidden="true" />
              <strong>{guidance.fileLabel}</strong>
              <span>Tối đa 5 tệp · 10 MB mỗi tệp · JPG, PNG, PDF</span>
            </label>
            <input
              ref={inputRef}
              id={inputId}
              type="file"
              accept={EVIDENCE_ACCEPT}
              multiple
              aria-describedby={`${inputId}-error`}
              onChange={(event) => {
                const files = Array.from(event.currentTarget.files ?? []);
                event.currentTarget.value = "";
                if (files.length) selectFiles(files);
              }}
            />
          </div>
        )}
        {!locked && (
          <ul className="evidence-files">
            {attachments.map(({ file, url }, index) => (
              <li key={`${file.name}-${index}`}>
                <a href={url} target="_blank" rel="noreferrer" aria-label={`Xem ${file.name}`}>
                  {file.name.toLowerCase().endsWith(".pdf") ? (
                    <FileText size={32} aria-hidden="true" />
                  ) : (
                    <Image src={url} alt={`Xem trước ${file.name}`} width={72} height={64} unoptimized />
                  )}
                  <span>
                    <strong>{file.name}</strong>
                    <small>{(file.size / 1024 / 1024).toFixed(2)} MB · Bấm để xem</small>
                  </span>
                </a>
                <button
                  type="button"
                  className="icon-button"
                  aria-label={`Xóa ${file.name}`}
                  onClick={() => {
                    replaceFiles(attachments.filter((_, position) => position !== index).map((entry) => entry.file));
                    setError("");
                  }}
                >
                  <X size={17} aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        )}
        <label className="evidence-note">
          Ghi chú
          <textarea
            rows={3}
            maxLength={2000}
            value={note}
            onChange={(event) => setNote(event.target.value)}
            placeholder={guidance.notePlaceholder}
          />
        </label>
      </fieldset>
      <p
        id={`${inputId}-error`}
        role={error ? "alert" : undefined}
        className={error ? "inline-notice warning" : undefined}
      >
        {error}
      </p>
      <div className="workflow-actions">
        {onBack && (
          <button type="button" className="button secondary" disabled={busy} onClick={onBack}>
            <ArrowLeft size={15} aria-hidden="true" />
            Quay lại
          </button>
        )}
        {editing && submitted && (
          <button
            type="button"
            className="button secondary"
            disabled={busy}
            onClick={() => {
              replaceFiles([]);
              setNote(submitted.note ?? "");
              setEditing(false);
              setError("");
            }}
          >
            Hủy cập nhật
          </button>
        )}
        {locked ? (
          <button key="edit" type="button" className="button secondary" onClick={() => setEditing(true)}>
            Nộp lại minh chứng
          </button>
        ) : (
          <button key="save" className="button primary" type="submit" disabled={busy}>
            {busy ? "Đang gửi…" : "Gửi để người phụ trách xác nhận"}
          </button>
        )}
      </div>
    </form>
  );
}
