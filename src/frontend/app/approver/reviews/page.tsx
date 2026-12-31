"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Check, Mic, RefreshCw, Square } from "lucide-react";
import { api } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import "./reviews.css";

type ReviewRequest = {
  id: string;
  title: string;
  description: string | null;
  department: string;
  employee_name: string;
  review: { requested_at: string; note: string };
};

function AudioPreview({ recording }: { recording: Blob }) {
  const player = useRef<HTMLAudioElement>(null);
  useEffect(() => {
    const url = URL.createObjectURL(recording);
    if (player.current) player.current.src = url;
    return () => URL.revokeObjectURL(url);
  }, [recording]);
  return <audio ref={player} controls aria-label="Nghe lại nhận xét trước khi gửi" />;
}

export default function DepartmentReviewsPage() {
  const { data: requests, error: loadError, reload } = useApi<ReviewRequest[]>("/approver/department-reviews");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [decision, setDecision] = useState<"approved" | "needs_changes">("approved");
  const [feedback, setFeedback] = useState("");
  const [audio, setAudio] = useState<Blob | null>(null);
  const [recording, setRecording] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const recorder = useRef<MediaRecorder | null>(null);
  const microphone = useRef<MediaStream | null>(null);
  const chunks = useRef<Blob[]>([]);
  const selected = requests?.find(item => item.id === selectedId) ?? requests?.[0];

  useEffect(() => () => { recorder.current?.stop(); microphone.current?.getTracks().forEach(track => track.stop()); }, []);

  async function startRecording() {
    setError("");
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      setError("Trình duyệt này chưa hỗ trợ ghi âm. Hãy gửi nhận xét bằng chữ.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mimeType = ["audio/webm", "audio/mp4", "audio/ogg"].find(type => MediaRecorder.isTypeSupported(type));
      if (!mimeType) { stream.getTracks().forEach(track => track.stop()); throw new Error("Trình duyệt chưa hỗ trợ định dạng ghi âm phù hợp."); }
      const next = new MediaRecorder(stream, { mimeType });
      microphone.current = stream;
      chunks.current = [];
      next.ondataavailable = event => { if (event.data.size) chunks.current.push(event.data); };
      next.onstop = () => {
        setAudio(new Blob(chunks.current, { type: mimeType }));
        stream.getTracks().forEach(track => track.stop());
        microphone.current = null;
        setRecording(false);
      };
      recorder.current = next;
      setAudio(null);
      next.start();
      setRecording(true);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Không mở được micro.");
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected || busy || recording) return;
    setError(""); setNotice(""); setBusy(true);
    try {
      const body = new FormData();
      body.set("decision", decision);
      body.set("feedback_text", feedback.trim());
      if (audio) {
        if (audio.size > 10 * 1024 * 1024) throw new Error("Ghi âm vượt quá 10 MB. Hãy ghi lại ngắn hơn hoặc gửi bằng chữ.");
        body.set("audio", audio, `nhan-xet.${audio.type === "audio/webm" ? "webm" : audio.type === "audio/mp4" ? "mp4" : "ogg"}`);
      }
      await api(`/approver/department-reviews/${selected.id}/decision`, { method: "POST", body });
      setNotice(`Đã gửi phản hồi cho ${selected.employee_name}.`);
      setSelectedId(null); setFeedback(""); setAudio(null); setDecision("approved");
      reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Không gửi được đánh giá.");
    } finally {
      setBusy(false);
    }
  }

  return <main className="department-reviews-page">
    <header className="department-reviews-header">
      <div><p>Phụ trách khoa</p><h1>Đánh giá công việc thực hành</h1>
        <span>Nhân viên gửi yêu cầu sau buổi trao đổi. Nhận xét bằng chữ hoặc ghi âm sẽ chuyển về công việc của họ.</span></div>
      <nav><Link href="/approver/credentials">Đối chiếu giấy phép</Link><button type="button" onClick={reload}><RefreshCw size={16} /> Tải lại</button></nav>
    </header>
    {loadError && <p className="inline-notice warning" role="alert">{loadError}</p>}
    {notice && <p className="inline-notice success" role="status">{notice}</p>}
    {!requests && !loadError && <p>Đang tải yêu cầu…</p>}
    {requests?.length === 0 && <p className="department-reviews-empty">Khoa chưa có công việc chờ đánh giá.</p>}
    {!!requests?.length && <div className="department-reviews-layout">
      <aside className="department-reviews-list" aria-label="Công việc chờ đánh giá">
        {requests.map(item => <button type="button" key={item.id} disabled={recording || busy} className={selected?.id === item.id ? "selected" : ""}
          onClick={() => { setSelectedId(item.id); setError(""); setFeedback(""); setAudio(null); }}>
          <strong>{item.employee_name}</strong><span>{item.title}</span><small>{item.department} · Gửi {new Date(item.review.requested_at).toLocaleString("vi-VN")}</small>
        </button>)}
      </aside>
      {selected && <section className="department-reviews-detail">
        <p className="department-reviews-eyebrow">{selected.employee_name} · {selected.department}</p>
        <h2>{selected.title}</h2>
        {selected.description && <p>{selected.description}</p>}
        {selected.review.note && <div className="inline-notice"><strong>Ghi chú nhân viên</strong><p>{selected.review.note}</p></div>}
        <form onSubmit={submit}>
          <fieldset disabled={busy || recording}>
            <legend>Kết quả đánh giá</legend>
            <label><input type="radio" checked={decision === "approved"} onChange={() => setDecision("approved")} /> <Check size={16} /> Xác nhận hoàn thành</label>
            <label><input type="radio" checked={decision === "needs_changes"} onChange={() => setDecision("needs_changes")} /> Cần trao đổi thêm</label>
          </fieldset>
          <label className="department-reviews-text">Nhận xét bằng chữ
            <textarea rows={5} maxLength={3000} value={feedback} onChange={event => setFeedback(event.target.value)}
              placeholder="Những gì nhân viên đã thực hiện tốt, phần cần bổ sung hoặc bước tiếp theo…" />
          </label>
          <div className="department-reviews-audio"><strong>Hoặc ghi âm nhận xét</strong>
            {recording ? <button type="button" onClick={() => recorder.current?.stop()}><Square size={16} /> Dừng ghi âm</button> :
              <button type="button" disabled={busy} onClick={startRecording}><Mic size={16} /> {audio ? "Ghi lại" : "Bắt đầu ghi âm"}</button>}
            {audio && <p>Đã ghi {Math.ceil(audio.size / 1024)} KB <button type="button" onClick={() => setAudio(null)}>Xóa bản ghi</button></p>}
            {audio && <AudioPreview recording={audio} />}
            <small>Cho phép dùng chữ, ghi âm hoặc cả hai. Tối đa 10 MB.</small>
          </div>
          {error && <p className="inline-notice warning" role="alert">{error}</p>}
          <button type="submit" className="department-reviews-submit" disabled={busy || recording || (!feedback.trim() && !audio)}>
            {busy ? "Đang gửi…" : "Gửi đánh giá cho nhân viên"}
          </button>
        </form>
      </section>}
    </div>}
  </main>;
}
