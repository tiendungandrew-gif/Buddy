"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Download, FileSpreadsheet, FileUp, LoaderCircle, ShieldCheck } from "lucide-react";
import { ApiError } from "@/lib/api";
import { uploadBatch } from "@/lib/intake";
import "./intake.css";

export function IntakeUpload() {
  const router = useRouter();
  const [roster, setRoster] = useState<File | null>(null);
  const [cvs, setCvs] = useState<File[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!roster) return;
    setSending(true);
    setError(null);
    try {
      const { batch_id } = await uploadBatch(roster, cvs);
      router.push(`/hr/intake/${batch_id}`);
    } catch (caught) {
      setError(
        caught instanceof ApiError && caught.status === 401
          ? "Bạn chưa đăng nhập bằng tài khoản HR, hoặc phiên đã hết hạn."
          : caught instanceof Error
            ? caught.message
            : "Không gửi được lô.",
      );
      setSending(false);
    }
  }

  return (
    <form method="post" className="panel form-panel intake-upload" onSubmit={submit}>
      <div className="panel-heading">
        <div>
          <h2>Thả danh sách trúng tuyển và CV của cả đợt</h2>
          <p>Hệ thống ghép CV với từng dòng, lấy ảnh thẻ từ CV nếu có và lập lộ trình riêng.</p>
        </div>
        <a className="button secondary small" href="/mau-danh-sach-trung-tuyen.xlsx" download>
          <Download size={15} aria-hidden="true" />
          Tải mẫu Excel
        </a>
      </div>

      <label className="file-drop">
        <FileSpreadsheet size={25} aria-hidden="true" />
        <strong>1. Danh sách trúng tuyển (bắt buộc)</strong>
        <span>{roster ? roster.name : "File .xlsx theo mẫu — vị trí, phòng ban, ngày bắt đầu lấy từ đây"}</span>
        <input
          name="roster"
          type="file"
          accept=".xlsx"
          required
          onChange={(e) => setRoster(e.target.files?.[0] ?? null)}
        />
      </label>

      <label className="file-drop">
        <FileUp size={25} aria-hidden="true" />
        <strong>2. CV của cả đợt (PDF, DOCX hoặc ảnh)</strong>
        <span>{cvs.length ? `${cvs.length} file đã chọn` : "Chọn nhiều file cùng lúc — tối đa 100 CV, mỗi file 5 MB"}</span>
        <input
          name="cvs"
          type="file"
          accept=".pdf,.docx,.png,.jpg,.jpeg,.webp,.tif,.tiff"
          multiple
          onChange={(e) => setCvs(Array.from(e.target.files ?? []))}
        />
      </label>

      <p className="inline-notice">
        <ShieldCheck size={17} aria-hidden="true" />
        CV được che thông tin cá nhân trước khi xử lý và bị xoá sau khi tạo hồ sơ. Ảnh thẻ được lưu vào hồ sơ nhân viên;
        người chưa có ảnh sẽ có công việc bắt buộc để bổ sung trong lộ trình onboarding.
      </p>

      {error && (
        <p className="inline-notice danger" role="alert">
          {error}
        </p>
      )}

      <div className="form-actions">
        <Link href="/hr/employees" className="button secondary">
          Huỷ
        </Link>
        <button type="submit" className="button primary" disabled={!roster || sending}>
          {sending && <LoaderCircle className="agent-spinner" size={16} aria-hidden="true" />}
          {sending ? "Đang gửi…" : "Bắt đầu xử lý"}
        </button>
      </div>
    </form>
  );
}
