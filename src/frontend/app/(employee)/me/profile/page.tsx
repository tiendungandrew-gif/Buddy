"use client";

import { useState } from "react";
import Link from "next/link";
import Image from "next/image";
import { KeyRound, LockKeyhole, ShieldCheck } from "lucide-react";
import { ChangePasswordModal } from "@/components/auth/change-password-modal";
import { Avatar } from "@/components/ui/avatar";
import { PageHeading } from "@/components/ui/page-heading";
import { formatDate } from "@/lib/dates";
import { useMe } from "@/lib/employee";

const CONTRACT_LABELS: Record<string, string> = {
  fulltime: "Chính thức",
  probation: "Thử việc",
  intern: "Thực tập",
  parttime: "Bán thời gian",
  collaborator: "Cộng tác viên",
};

const SHIFT_LABELS: Record<string, string> = {
  office: "Giờ hành chính",
  rotating: "Ca luân phiên",
  night: "Ca đêm",
};

export default function ProfilePage() {
  const { profile, loading, error } = useMe();
  const [passwordModalOpen, setPasswordModalOpen] = useState(false);

  if (loading) return <p className="empty-state">Đang tải hồ sơ…</p>;
  if (!profile)
    return (
      <p role="alert" className="inline-notice warning">
        {error || "Không tải được hồ sơ của bạn."}
      </p>
    );

  return (
    <>
      <PageHeading title="Hồ sơ của bạn" description="Thông tin cần thiết cho hành trình onboarding." />
      <section className="panel profile-panel">
        <div className="profile-identity">
          {profile.has_photo ? <Image unoptimized src="/api/v1/me/photo" alt={`Ảnh thẻ ${profile.full_name}`} width={60} height={60} /> : <Avatar name={profile.full_name} />}
          <div>
            <h2>{profile.full_name}</h2>
            <p>
              {profile.position} · {profile.department}
            </p>
          </div>
        </div>
        <dl className="profile-fields">
          <div>
            <dt>Ngày bắt đầu</dt>
            <dd>{formatDate(profile.start_date, { day: "2-digit", month: "2-digit", year: "numeric" })}</dd>
          </div>
          <div>
            <dt>Chi nhánh</dt>
            <dd>{profile.branch}</dd>
          </div>
          <div>
            <dt>Quản lý trực tiếp</dt>
            <dd>{profile.manager_name ?? "Chưa gán"}</dd>
          </div>
          <div>
            <dt>Người hướng dẫn</dt>
            <dd>{profile.mentor_name ?? "Chưa gán"}</dd>
          </div>
          <div>
            <dt>Loại hợp đồng</dt>
            <dd>{CONTRACT_LABELS[profile.contract_type] ?? profile.contract_type}</dd>
          </div>
          <div>
            <dt>Ca làm việc</dt>
            <dd>{SHIFT_LABELS[profile.shift] ?? profile.shift}</dd>
          </div>
          <div>
            <dt>Email đăng nhập</dt>
            <dd>{profile.email ?? "—"}</dd>
          </div>
        </dl>
        <p className="inline-notice">
          <ShieldCheck size={18} aria-hidden="true" />
          Buddy chỉ dùng vị trí, phòng ban và công việc để hỗ trợ. Giấy tờ cá nhân không đưa vào chat.
        </p>
        <div style={{ display: "flex", gap: "10px", flexWrap: "wrap", marginTop: "14px" }}>
          <button
            type="button"
            className="button secondary"
            onClick={() => setPasswordModalOpen(true)}
            style={{ display: "inline-flex", alignItems: "center", gap: "8px" }}
          >
            <KeyRound size={16} aria-hidden="true" />
            <span>Đổi mật khẩu</span>
          </button>
          <Link className="button secondary" href="/me/contacts">
            Nhờ HR cập nhật thông tin
          </Link>
        </div>
      </section>
      <div className="privacy-note">
        <LockKeyhole size={21} aria-hidden="true" />
        <h3>Hồ sơ cá nhân cần kênh bảo mật</h3>
        <p>
          Trang này không nhận CCCD, giấy tờ y tế hoặc tài khoản ngân hàng. Những thủ tục đó làm
          trực tiếp với HR.
        </p>
      </div>
      <ChangePasswordModal
        open={passwordModalOpen}
        onClose={() => setPasswordModalOpen(false)}
      />
    </>
  );
}
