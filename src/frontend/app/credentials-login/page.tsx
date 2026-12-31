"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import "@/components/credentials/credentials.css";

export default function CredentialLogin() {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = new FormData(event.currentTarget);
    setBusy(true); setError("");
    try {
      await api("/auth/login", { method: "POST", body: JSON.stringify({ email: form.get("email"), password: form.get("password") }) });
      const session = await api<{ role: string }>("/credentials/session");
      window.location.assign(session.role === "approver" ? "/approver/credentials" : session.role === "hr" ? "/hr/credentials" : "/me/checklist");
    } catch (e) { setError(e instanceof Error ? e.message : "Không đăng nhập được"); setBusy(false); }
  }
  return <main className="credential-workspace" style={{ maxWidth: 480, padding: "64px 20px" }}>
    <section className="credential-panel"><h1>Đăng nhập hồ sơ chuyên môn</h1>
      <p>Dùng tài khoản do HR cấp. Hệ thống lấy quyền và hồ sơ nhân viên từ phiên đăng nhập.</p>
      <form method="post" onSubmit={submit}><fieldset disabled={busy}>
        <label>Email<input name="email" type="email" autoComplete="username" required /></label>
        <label>Mật khẩu<input name="password" type="password" autoComplete="current-password" maxLength={128} required /></label>
        <button>{busy ? "Đang đăng nhập…" : "Đăng nhập"}</button>
      </fieldset></form>{error && <p className="credential-alert" role="alert">{error}</p>}
      <Link href="/login">Về trang xem trước giao diện</Link>
    </section>
  </main>;
}
