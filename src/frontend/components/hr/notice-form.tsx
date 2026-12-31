"use client";

import { useState, type FormEvent } from "react";
import { Check, Megaphone } from "lucide-react";
import { api } from "@/lib/api";

const localDate = () => new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Ho_Chi_Minh" });
const priorityLabels: Record<string, string> = { normal: "Thông thường", attention: "Cần chú ý", urgent: "Khẩn cấp" };

export function NoticeForm() {
  const [content, setContent] = useState("");
  const [title, setTitle] = useState("");
  const [priority, setPriority] = useState("normal");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function publish(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    if (String(data.get("until")) < String(data.get("from"))) {
      setMessage(
        "Ngày kết thúc phải bằng hoặc sau ngày bắt đầu. Hãy kiểm tra lại.",
      );
      return;
    }
    if (busy) return;
    setBusy(true);
    setMessage("");
    try {
      await api("/hr/notices", { method: "POST", body: JSON.stringify({
        title: String(data.get("title") ?? "").trim(),
        body: String(data.get("content") ?? "").trim(),
        priority: data.get("priority"),
        authority: String(data.get("authority") ?? "").trim(),
        effective_from: new Date(`${data.get("from")}T00:00:00+07:00`).toISOString(),
        expires_at: new Date(`${data.get("until")}T23:59:59+07:00`).toISOString(),
        scope: data.get("department") ? { department: [String(data.get("department")).trim()] } : {},
      }) });
      setMessage("Đã gửi thông báo đến nhân viên trong phạm vi áp dụng.");
    } catch (cause) {
      setMessage(cause instanceof Error ? cause.message : "Không gửi được thông báo.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="form-layout">
      <form method="post" className="panel form-panel form-stack" onSubmit={publish}>
        <h2>Nội dung thông báo</h2>
        <p>Dùng cho thay đổi đã xảy ra nhưng chưa có văn bản chính thức.</p>
        <label>
          Tiêu đề
          <input
            name="title"
            autoComplete="off"
            required
            maxLength={150}
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            placeholder="Ví dụ: Thay đổi phòng đào tạo…"
          />
        </label>
        <label>
          Nội dung
          <textarea
            name="content"
            required
            rows={6}
            maxLength={2000}
            value={content}
            onChange={(event) => setContent(event.target.value)}
            placeholder="Điều gì thay đổi, ai cần biết và cần làm gì…"
          />
        </label>
        <div className="form-grid">
          <label>
            Mức độ ưu tiên
            <select
              name="priority"
              value={priority}
              onChange={(event) => setPriority(event.target.value)}
            >
              <option value="normal">Thông thường</option>
              <option value="attention">Cần chú ý</option>
              <option value="urgent">Khẩn cấp</option>
            </select>
          </label>
          <label>
            Phòng ban áp dụng (để trống = tất cả)
            <input name="department" maxLength={200} placeholder="Tên phòng ban như trong hồ sơ nhân viên" />
          </label>
          <label>
            Hiệu lực từ
            <input name="from" type="date" required defaultValue={localDate()} />
          </label>
          <label>
            Đến ngày
            <input
              name="until"
              type="date"
              required
              defaultValue={localDate()}
            />
          </label>
        </div>
        <label>
          Người xác nhận thẩm quyền
          <input
            name="authority"
            autoComplete="off"
            required
            placeholder="Ví dụ: Trưởng phòng Nhân sự…"
          />
        </label>
        <p className="inline-notice warning">
          Gắn nhãn “Chưa có văn bản chính thức”. Cần bổ sung văn bản trước khi
          hết hiệu lực.
        </p>
        <button className="button primary" type="submit" disabled={busy}>
          <Check size={17} aria-hidden="true" />
          {busy ? "Đang gửi…" : "Gửi thông báo"}
        </button>
        {message && (
          <p className="form-status" role="status">
            {message}
          </p>
        )}
      </form>
      <aside className="notice-preview">
        <span className="soft-label">Nhân viên sẽ nhìn thấy</span>
        <div className="notice-card">
          <span className="notice-priority">
            <Megaphone size={17} aria-hidden="true" />
            {priorityLabels[priority]}
          </span>
          <h2>{title || "Thông báo mới từ HR"}</h2>
          <p>
            {content ||
              "Nội dung bạn nhập sẽ xuất hiện ở đây để kiểm tra trước khi xác nhận."}
          </p>
          <small>Chưa có văn bản chính thức · HR xác nhận</small>
        </div>
      </aside>
    </div>
  );
}
