"use client";

import { useMemo, useState, type FormEvent } from "react";
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  Lock,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { Modal } from "@/components/ui/modal";
import { changePassword } from "@/lib/employee";
import "./change-password-modal.css";

export function ChangePasswordModal({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");

  const [showCurrent, setShowCurrent] = useState(false);
  const [showNew, setShowNew] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);

  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState(false);

  // Criteria validation
  const hasMinLength = newPassword.length >= 8;
  const hasUpper = /[A-Z]/.test(newPassword);
  const hasLower = /[a-z]/.test(newPassword);
  const hasNumber = /\d/.test(newPassword);
  const isDifferent =
    newPassword.length > 0 &&
    currentPassword.length > 0 &&
    newPassword !== currentPassword;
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

  function resetState() {
    setCurrentPassword("");
    setNewPassword("");
    setConfirmPassword("");
    setError("");
    setSuccess(false);
    setPending(false);
  }

  function handleClose() {
    if (pending) return;
    resetState();
    onClose();
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!canSubmit) return;

    setPending(true);
    setError("");

    try {
      await changePassword(currentPassword, newPassword);
      setSuccess(true);
      setTimeout(() => {
        handleClose();
      }, 1500);
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : "Đổi mật khẩu không thành công. Hãy thử lại."
      );
      setPending(false);
    }
  }

  if (!open) return null;

  return (
    <Modal
      open={open}
      onClose={handleClose}
      title={
        <span className="cpm-heading-title">
          <KeyRound size={20} className="text-emerald-600" />
          <span>Đổi mật khẩu tài khoản</span>
        </span>
      }
      className="cpm-modal"
    >
      <div className="cpm-body">
        <p className="cpm-intro">
          Nhập mật khẩu hiện tại và tạo mật khẩu mới tuân thủ tiêu chuẩn an toàn thông tin của Vinmec.
        </p>

        {error && (
          <div className="cpm-alert cpm-alert-error" role="alert">
            <AlertCircle size={16} className="cpm-alert-icon" />
            <span>{error}</span>
          </div>
        )}

        {success && (
          <div className="cpm-alert cpm-alert-success" role="status">
            <CheckCircle2 size={16} className="cpm-alert-icon" />
            <span>Đổi mật khẩu thành công! Mật khẩu mới đã được cập nhật.</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="cpm-form">
          {/* Mật khẩu hiện tại */}
          <div className="cpm-field">
            <label htmlFor="modal-current-pwd">Mật khẩu hiện tại</label>
            <div className="cpm-input-wrapper">
              <input
                id="modal-current-pwd"
                type={showCurrent ? "text" : "password"}
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                placeholder="Nhập mật khẩu bạn đang dùng"
                required
                disabled={pending || success}
                autoComplete="current-password"
              />
              <button
                type="button"
                className="cpm-toggle-btn"
                onClick={() => setShowCurrent(!showCurrent)}
                aria-label={showCurrent ? "Ẩn" : "Hiện"}
              >
                {showCurrent ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>
          </div>

          {/* Mật khẩu mới */}
          <div className="cpm-field">
            <label htmlFor="modal-new-pwd">Mật khẩu mới</label>
            <div className="cpm-input-wrapper">
              <input
                id="modal-new-pwd"
                type={showNew ? "text" : "password"}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="Nhập mật khẩu mới"
                required
                disabled={pending || success}
                autoComplete="new-password"
              />
              <button
                type="button"
                className="cpm-toggle-btn"
                onClick={() => setShowNew(!showNew)}
                aria-label={showNew ? "Ẩn" : "Hiện"}
              >
                {showNew ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>

            {/* Strength Meter */}
            {newPassword.length > 0 && (
              <div className="cpm-strength-meter">
                <div className="cpm-strength-bar">
                  <div
                    className="cpm-strength-fill"
                    style={{
                      width: `${strength.pct}%`,
                      backgroundColor: strength.color,
                    }}
                  />
                </div>
                <div className="cpm-strength-info">
                  <span style={{ color: strength.color }}>{strength.label}</span>
                  <span className="text-gray-400">{strength.pct}%</span>
                </div>
              </div>
            )}
          </div>

          {/* Tiêu chí an toàn */}
          <div className="cpm-checklist">
            <span className="cpm-checklist-title">Tiêu chuẩn mật khẩu:</span>
            <div className="cpm-checklist-grid">
              <div className={`cpm-check-item ${hasMinLength ? "met" : ""}`}>
                {hasMinLength ? <Check size={13} /> : <Lock size={13} />}
                <span>Tối thiểu 8 ký tự</span>
              </div>
              <div className={`cpm-check-item ${hasUpper ? "met" : ""}`}>
                {hasUpper ? <Check size={13} /> : <Lock size={13} />}
                <span>Có chữ in hoa (A-Z)</span>
              </div>
              <div className={`cpm-check-item ${hasLower ? "met" : ""}`}>
                {hasLower ? <Check size={13} /> : <Lock size={13} />}
                <span>Có chữ in thường (a-z)</span>
              </div>
              <div className={`cpm-check-item ${hasNumber ? "met" : ""}`}>
                {hasNumber ? <Check size={13} /> : <Lock size={13} />}
                <span>Có chữ số (0-9)</span>
              </div>
              <div
                className={`cpm-check-item ${isDifferent ? "met" : ""}`}
                style={{ gridColumn: "1 / -1" }}
              >
                {isDifferent ? <Check size={13} /> : <Lock size={13} />}
                <span>Khác mật khẩu hiện tại</span>
              </div>
            </div>
          </div>

          {/* Xác nhận mật khẩu mới */}
          <div className="cpm-field">
            <label htmlFor="modal-confirm-pwd">Xác nhận mật khẩu mới</label>
            <div className="cpm-input-wrapper">
              <input
                id="modal-confirm-pwd"
                type={showConfirm ? "text" : "password"}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="Nhập lại mật khẩu mới"
                required
                disabled={pending || success}
                autoComplete="new-password"
              />
              <button
                type="button"
                className="cpm-toggle-btn"
                onClick={() => setShowConfirm(!showConfirm)}
                aria-label={showConfirm ? "Ẩn" : "Hiện"}
              >
                {showConfirm ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>

            {confirmPassword.length > 0 && (
              <div className={`cpm-match-hint ${isMatch ? "matched" : "unmatched"}`}>
                {isMatch ? (
                  <>
                    <Check size={13} />
                    <span>Mật khẩu xác nhận trùng khớp</span>
                  </>
                ) : (
                  <>
                    <ShieldAlert size={13} />
                    <span>Mật khẩu xác nhận chưa khớp</span>
                  </>
                )}
              </div>
            )}
          </div>

          {/* Actions */}
          <div className="cpm-actions">
            <button
              type="button"
              className="button secondary"
              onClick={handleClose}
              disabled={pending}
            >
              Hủy
            </button>
            <button
              type="submit"
              className="button primary"
              disabled={!canSubmit}
            >
              {pending ? "Đang xử lý..." : success ? "Đã cập nhật" : "Lưu mật khẩu mới"}
            </button>
          </div>
        </form>
      </div>
    </Modal>
  );
}
