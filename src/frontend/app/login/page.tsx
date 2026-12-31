"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { ArrowRight } from "lucide-react";
import { Logo } from "@/components/layout/logo";
import { useReducedMotion } from "@/components/ui/text-animate-utils/use-reduced-motion";
import { login } from "@/lib/employee";
import { destinationAfterLogin } from "@/lib/login-destination";
import { welcomePhotos } from "@/lib/welcome-photos";
import "./login.css";

export default function LoginPage() {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [photoIndex, setPhotoIndex] = useState(0);
  const reducedMotion = useReducedMotion();

  useEffect(() => {
    if (reducedMotion) return;
    const timer = window.setInterval(() => {
      setPhotoIndex((index) => (index + 1) % welcomePhotos.length);
    }, 6000);
    return () => window.clearInterval(timer);
  }, [reducedMotion]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setPending(true);
    setError("");
    try {
      const { role, first_login, must_change_password } = await login(String(form.get("email") ?? ""), String(form.get("password") ?? ""));
      // Trang kế tiếp chỉ nhận đường dẫn nội bộ của đúng khu vực theo role: tham số `next` đến
      // từ URL nên là dữ liệu không đáng tin, chuyển hướng theo nó là mở cửa cho phishing.
      // Đọc `next` lúc submit, trong trình duyệt: dùng useSearchParams() thì trang đăng nhập
      // phải bọc Suspense để prerender được, mà tham số này chỉ cần đúng một lần ở đây.
      const wanted = new URLSearchParams(window.location.search).get("next") ?? "";
      const target = destinationAfterLogin({
        role,
        wanted,
        firstLogin: first_login,
        mustChangePassword: must_change_password,
      });
      // Nạp lại cả trang để `proxy.ts` đọc được cookie vừa đặt ngay ở lần điều hướng này.
      window.location.replace(target);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Không đăng nhập được. Hãy thử lại.");
      setPending(false);
    }
  }

  return (
    <div className="login-page">
      <div className="login-backdrop" aria-hidden="true">
        {welcomePhotos.map((photo, index) => (
          <div key={photo} className={`login-backdrop-image${index === photoIndex ? " active" : ""}`} style={{ backgroundImage: `url("https://images.unsplash.com/photo-${photo}?auto=format&fit=crop&w=1920&q=85")` }} />
        ))}
      </div>
      <section className="login-story">
        <Logo />
        <div>
          <h1 >Vững vàng từ ngày đầu.<br />Tận tâm bên người bệnh.</h1>
        </div>
      </section>
      <section className="login-content">
        <form className="login-form form-stack" method="post" onSubmit={submit}>
          <h2>Chào mừng đến với Buddy</h2>
          <p>Đăng nhập bằng tài khoản nhân viên, HR hoặc người phụ trách chuyên môn.</p>
          <Link href="/credentials-login">Đăng nhập để đối chiếu giấy phép hành nghề</Link>
          <label>
            Email
            <input
              name="email"
              type="email"
              required
              autoComplete="username"
              autoFocus
              placeholder="ten@benhvien.example"
            />
          </label>
          <label>
            Mật khẩu
            <input
              name="password"
              type="password"
              required
              autoComplete="current-password"
              minLength={1}
              maxLength={128}
              placeholder="••••••••"
            />
          </label>
          {error && (
            <p role="alert" className="inline-notice warning">
              {error}
            </p>
          )}
          <button className="button primary full" type="submit" disabled={pending}>
            {pending ? "Đang đăng nhập…" : "Đăng nhập"}
            {!pending && <ArrowRight size={17} aria-hidden="true" />}
          </button>
          <p className="login-note">
            Tài khoản nhân viên mới do HR tạo khi nhập lô hồ sơ; mật khẩu ban đầu
            được gửi kèm.
            <br />
            Chưa đăng nhập được? Liên hệ HR phụ trách onboarding.
          </p>
        </form>
      </section>
    </div>
  );
}
