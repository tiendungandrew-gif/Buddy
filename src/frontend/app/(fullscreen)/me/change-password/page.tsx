"use client";

import { useMemo, useState, type FormEvent } from "react";
import {
  AlertCircle,
  ArrowRight,
  Check,
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  Lock,
  LogOut,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { Logo } from "@/components/layout/logo";
import { changePassword, logout, useIdentity } from "@/lib/employee";
import "./change-password.css";

export default function ChangePasswordPage() {
  const { data: identity } = useIdentity();
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");

  const [showCurrent, setShowCurrent] = useState(false);
  const [showNew, setShowNew] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);

  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState(false);

  // Validation criteria
  const hasMinLength = newPassword.length >= 8;
  const hasUpper = /[A-Z]/.test(newPassword);
  const hasLower = /[a-z]/.test(newPassword);
  const hasNumber = /\d/.test(newPassword);
  const isDifferent = newPassword.length > 0 && currentPassword.length > 0 && newPassword !== currentPassword;
  const isMatch = confirmPassword.length > 0 && newPassword === confirmPassword;

  const strength = useMemo(() => {
    if (!newPassword) return { score: 0, label: "Chưa nhập", color: "#64748b", pct: 0 };
    let score = 0;
    if (hasMinLength) score++;
    if (hasUpper) score++;
    if (hasLower) score++;
    if (hasNumber) score++;
    if (/[^A-Za-z0-9]/.test(newPassword)) score++;

    if (score <= 2) return { score, label: "Mật khẩu yếu", color: "#ef4444", pct: 33 };
    if (score <= 4) return { score, label: "Mức độ trung bình", color: "#f59e0b", pct: 66 };
    return { score, label: "Mức độ an toàn cao", color: "#10b981", pct: 100 };
  }, [newPassword, hasMinLength, hasUpper, hasLower, hasNumber]);

  const canSubmit =
    hasMinLength &&
    hasUpper &&
    hasLower &&
    hasNumber &&
    isDifferent &&
    isMatch &&
    currentPassword.trim().length > 0 &&
    !pending &&
    !success;

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!canSubmit) return;

    setPending(true);
    setError("");

    try {
      await changePassword(currentPassword, newPassword);
      setSuccess(true);
      // Nạp lại trang tới /me/preparing để người dùng bắt đầu hành trình chào đón
      setTimeout(() => {
        window.location.replace("/me/preparing");
      }, 1200);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Đổi mật khẩu không thành công. Hãy kiểm tra lại.");
      setPending(false);
    }
  }

  async function handleLogout() {
    await logout();
    window.location.replace("/login");
  }

  return (
    <main className="change-password-page">
      <header className="cp-header">
        <div className="cp-brand">
          <Logo />
          <div className="cp-badge">
            <ShieldCheck size={14} />
            <span>Bảo mật hệ thống Y tế Vinmec</span>
          </div>
        </div>

        <div className="cp-user-info">
          {identity && (
            <div className="cp-user-text">
              <div className="cp-user-name">{identity.full_name}</div>
              <div className="cp-user-role">{identity.title ?? identity.department ?? "Cán bộ y tế mới"}</div>
            </div>
          )}
          <button type="button" onClick={handleLogout} className="cp-logout-btn" title="Đăng xuất">
            <LogOut size={14} />
            <span>Thoát</span>
          </button>
        </div>
      </header>

      <section className="cp-container">
        <div className="cp-card">
          <div className="cp-card-header">
            <div className="cp-shield-icon-wrapper">
              <KeyRound size={28} />
            </div>
            <h1 className="cp-title">Đổi mật khẩu khởi tạo</h1>
            <p className="cp-desc">
              Chào mừng bạn đến với Hệ thống Nhân sự Y tế Vinmec! Vì lý do bảo mật dữ liệu y tế,
              bạn cần thay đổi mật khẩu mặc định được cấp trước khi tiếp tục.
            </p>
          </div>

          {error && (
            <div className="cp-alert cp-alert-error" role="alert" style={{ marginBottom: "20px" }}>
              <AlertCircle size={18} style={{ flexShrink: 0, marginTop: "2px" }} />
              <div>{error}</div>
            </div>
          )}

          {success && (
            <div className="cp-alert cp-alert-success" role="status" style={{ marginBottom: "20px" }}>
              <CheckCircle2 size={18} style={{ flexShrink: 0, marginTop: "2px" }} />
              <div>
                <strong>Cập nhật mật khẩu thành công!</strong> Đang chuyển bạn đến màn hình chào đón...
              </div>
            </div>
          )}

          <form onSubmit={handleSubmit} className="cp-form">
            {/* Mật khẩu hiện tại */}
            <div className="cp-field">
              <label htmlFor="currentPassword" className="cp-label">
                <span>Mật khẩu khởi tạo (hiện tại)</span>
              </label>
              <div className="cp-input-wrap">
                <input
                  id="currentPassword"
                  type={showCurrent ? "text" : "password"}
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  placeholder="Nhập mật khẩu được phòng NS cấp"
                  required
                  disabled={pending || success}
                  className="cp-input"
                  autoComplete="current-password"
                />
                <button
                  type="button"
                  onClick={() => setShowCurrent(!showCurrent)}
                  className="cp-toggle-visibility"
                  aria-label={showCurrent ? "Ẩn mật khẩu" : "Hiện mật khẩu"}
                >
                  {showCurrent ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </div>
            </div>

            {/* Mật khẩu mới */}
            <div className="cp-field">
              <label htmlFor="newPassword" className="cp-label">
                <span>Mật khẩu mới</span>
              </label>
              <div className="cp-input-wrap">
                <input
                  id="newPassword"
                  type={showNew ? "text" : "password"}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  placeholder="Thiết lập mật khẩu mới an toàn"
                  required
                  disabled={pending || success}
                  className="cp-input"
                  autoComplete="new-password"
                />
                <button
                  type="button"
                  onClick={() => setShowNew(!showNew)}
                  className="cp-toggle-visibility"
                  aria-label={showNew ? "Ẩn mật khẩu" : "Hiện mật khẩu"}
                >
                  {showNew ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </div>

              {/* Strength Meter */}
              {newPassword.length > 0 && (
                <div className="cp-strength-meter">
                  <div className="cp-strength-bar-bg">
                    <div
                      className="cp-strength-bar-fill"
                      style={{ width: `${strength.pct}%`, backgroundColor: strength.color }}
                    />
                  </div>
                  <div className="cp-strength-labels">
                    <span style={{ color: strength.color }} className="cp-strength-label-text">
                      {strength.label}
                    </span>
                    <span style={{ color: "#94a3b8" }}>{strength.pct}%</span>
                  </div>
                </div>
              )}
            </div>

            {/* Tiêu chuẩn mật khẩu bệnh viện */}
            <div className="cp-requirements">
              <div className="cp-req-title">Tiêu chuẩn mật khẩu Vinmec:</div>
              <div className="cp-req-list">
                <div className={`cp-req-item ${hasMinLength ? "met" : ""}`}>
                  {hasMinLength ? <Check size={14} /> : <Lock size={14} />}
                  <span>Tối thiểu 8 ký tự</span>
                </div>
                <div className={`cp-req-item ${hasUpper ? "met" : ""}`}>
                  {hasUpper ? <Check size={14} /> : <Lock size={14} />}
                  <span>Có chữ in hoa (A-Z)</span>
                </div>
                <div className={`cp-req-item ${hasLower ? "met" : ""}`}>
                  {hasLower ? <Check size={14} /> : <Lock size={14} />}
                  <span>Có chữ in thường (a-z)</span>
                </div>
                <div className={`cp-req-item ${hasNumber ? "met" : ""}`}>
                  {hasNumber ? <Check size={14} /> : <Lock size={14} />}
                  <span>Có chữ số (0-9)</span>
                </div>
                <div className={`cp-req-item ${isDifferent ? "met" : ""}`} style={{ gridColumn: "1 / -1" }}>
                  {isDifferent ? <Check size={14} /> : <Lock size={14} />}
                  <span>Khác mật khẩu khởi tạo hiện tại</span>
                </div>
              </div>
            </div>

            {/* Xác nhận mật khẩu mới */}
            <div className="cp-field">
              <label htmlFor="confirmPassword" className="cp-label">
                <span>Xác nhận mật khẩu mới</span>
              </label>
              <div className="cp-input-wrap">
                <input
                  id="confirmPassword"
                  type={showConfirm ? "text" : "password"}
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="Nhập lại mật khẩu mới vừa đặt"
                  required
                  disabled={pending || success}
                  className="cp-input"
                  autoComplete="new-password"
                />
                <button
                  type="button"
                  onClick={() => setShowConfirm(!showConfirm)}
                  className="cp-toggle-visibility"
                  aria-label={showConfirm ? "Ẩn mật khẩu" : "Hiện mật khẩu"}
                >
                  {showConfirm ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </div>

              {confirmPassword.length > 0 && (
                <div className={`cp-match-hint ${isMatch ? "matched" : "unmatched"}`}>
                  {isMatch ? (
                    <>
                      <Check size={14} />
                      <span>Mật khẩu xác nhận trùng khớp</span>
                    </>
                  ) : (
                    <>
                      <ShieldAlert size={14} />
                      <span>Mật khẩu xác nhận chưa khớp</span>
                    </>
                  )}
                </div>
              )}
            </div>

            {/* Nút gửi */}
            <button type="submit" disabled={!canSubmit} className="cp-submit-btn">
              {pending ? (
                <>
                  <div className="cp-spinner">◷</div>
                  <span>Đang xử lý đổi mật khẩu...</span>
                </>
              ) : success ? (
                <>
                  <CheckCircle2 size={18} />
                  <span>Hoàn tất! Đang chuyển tiếp...</span>
                </>
              ) : (
                <>
                  <span>Lưu mật khẩu & Bắt đầu hành trình</span>
                  <ArrowRight size={18} />
                </>
              )}
            </button>
          </form>

          <div className="cp-footer-note">
            <ShieldCheck size={13} />
            <span>Mật khẩu được mã hóa an toàn theo tiêu chuẩn bảo mật dữ liệu y tế.</span>
          </div>
        </div>
      </section>
    </main>
  );
}
