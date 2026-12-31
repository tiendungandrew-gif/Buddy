"use client";

import Link from "next/link";
import { useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import type { Profile } from "@/lib/plan";

export function OnboardingEntry({ children }: { children: ReactNode }) {
  const { data, error, reload } = useApi<Profile>("/me");
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState("");
  async function start() {
    setBusy(true);
    try {
      await api("/me/start", { method: "POST" });
      reload();
    } catch (cause) {
      setFailure(cause instanceof Error ? cause.message : "Không bắt đầu được onboarding.");
    } finally { setBusy(false); }
  }
  if (!data) return <p role="status">{error || "Đang tải hồ sơ…"}</p>;
  if (data.consent_at) return children;
  return <section className="panel form-stack">
    <h1>Chào mừng {data.full_name}</h1>
    <p>Buddy dùng hồ sơ tuyển dụng và tiến độ công việc để hỗ trợ onboarding. Giấy tờ cá nhân cần được nộp đúng biểu mẫu bảo mật, không gửi qua chat.</p>
    <p>Buddy trả lời theo phiên bản và ngày hiệu lực được ghi tại từng nguồn. Nếu HR hoặc quản lý thông báo khác, hãy theo hướng dẫn của họ và báo lại cho Buddy.</p>
    <Link className="text-link" href="/me/preparing">Xem lời chào và lộ trình của bạn</Link>
    <button className="button primary" disabled={busy} onClick={start}>{busy ? "Đang lưu…" : "Đồng ý và bắt đầu onboarding"}</button>
    {failure && <p role="alert">{failure}</p>}
  </section>;
}
