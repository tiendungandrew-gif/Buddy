"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  ArrowRight,
  Bell,
  BookOpen,
  CalendarDays,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ContactRound,
  FileCheck2,
  GraduationCap,
  KeyRound,
  LayoutDashboard,
  ListChecks,
  LogOut,
  Menu,
  MessageSquare,
  Search,
  ClipboardCheck,
  ShieldCheck,
  User,
  Users,
  X,
  type LucideIcon,
} from "lucide-react";
import { ChangePasswordModal } from "@/components/auth/change-password-modal";
import { Avatar } from "@/components/ui/avatar";
import { logout, useIdentity } from "@/lib/employee";
import { useApi } from "@/lib/use-api";
import type { Approval, EmployeeSummary, Escalation } from "@/lib/hr";
import { getPageGuide } from "@/lib/page-guides";
import { Logo } from "./logo";
import { PageGuideButton } from "./page-guide";

type NavigationItem = {
  href: string;
  label: string;
  Icon: LucideIcon;
};

const hrNavigation: NavigationItem[] = [
  { href: "/hr", label: "Tổng quan", Icon: LayoutDashboard },
  { href: "/hr/employees", label: "Nhân viên", Icon: Users },
  { href: "/hr/approvals", label: "Phê duyệt", Icon: ShieldCheck },
  { href: "/hr/inbox", label: "Hỗ trợ", Icon: MessageSquare },
  { href: "/hr/knowledge", label: "Tài liệu", Icon: BookOpen },
];

const approverNavigation: NavigationItem[] = [
  { href: "/approver", label: "Khoa của tôi", Icon: LayoutDashboard },
  { href: "/approver/employees", label: "Nhân viên", Icon: Users },
  { href: "/approver/approvals", label: "Phê duyệt", Icon: ShieldCheck },
  { href: "/approver/reviews", label: "Đánh giá thực hành", Icon: ClipboardCheck },
  // Hai trang này có từ trước, nằm ngoài vỏ console nên trước đây chỉ tới được bằng link rời.
  { href: "/approver/credentials", label: "Giấy phép hành nghề", Icon: FileCheck2 },
];

const employeeNavigation: NavigationItem[] = [
  { href: "/me", label: "Hôm nay", Icon: CalendarDays },
  { href: "/me/checklist", label: "Lịch công việc", Icon: ListChecks },
  { href: "/me/chat", label: "Hỏi Buddy", Icon: MessageSquare },
  { href: "/me/contacts", label: "Người liên hệ", Icon: ContactRound },
  { href: "/me/procedures", label: "Thủ tục", Icon: FileCheck2 },
  { href: "/me/training", label: "Đào tạo", Icon: GraduationCap },
];

export function AppShell({
  role,
  children,
}: {
  role: "hr" | "approver" | "employee";
  children: ReactNode;
}) {
  // Hai câu hỏi khác nhau, trước đây cùng là `role === "hr"`: "đây có phải console quản trị?"
  // (bố cục, breadcrumb, ô tìm kiếm) và "được đọc dữ liệu toàn tổ chức của HR?" (widget phiếu
  // duyệt, hộp thư). Trưởng khoa trả lời có cho câu đầu, không cho câu sau.
  const isConsole = role !== "employee";
  const pathname = usePathname();
  const guide = getPageGuide(pathname);
  const { data: me, errorStatus: identityStatus } = useIdentity();
  const { data: employeeProfile } = useApi<{ has_photo: boolean }>(role === "employee" ? "/me" : "");
  const { data: approvals } = useApi<Approval[]>(role === "hr" ? "/hr/approvals?status=pending" : "");
  const { data: employees } = useApi<EmployeeSummary[]>(role === "hr" ? "/hr/employees" : "");
  const { data: escalations } = useApi<Escalation[]>(role === "hr" ? "/hr/escalations" : "");
  const { data: dueNow } = useApi<unknown[]>(role === "employee" ? "/me/today" : "");
  const [menuOpen, setMenuOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [changePasswordOpen, setChangePasswordOpen] = useState(false);
  const userMenuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (identityStatus !== 401 && identityStatus !== 404) return;
    logout().then(() => window.location.replace(`/login?next=${encodeURIComponent(pathname)}`));
  }, [identityStatus, pathname]);

  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (
        userMenuRef.current &&
        !userMenuRef.current.contains(event.target as Node)
      ) {
        setUserMenuOpen(false);
      }
    }
    if (userMenuOpen) {
      document.addEventListener("mousedown", handleClickOutside);
    }
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
    };
  }, [userMenuOpen]);

  // Chưa tải xong danh tính thì để trống, không điền tên mẫu: thấy tên người khác trên thanh
  // tiêu đề là loại nhầm lẫn tệ nhất ở một hệ thống nhân sự.
  const displayName = me?.full_name ?? "";
  const subtitle = me ? (me.title ?? (me.role === "hr" ? "HR" : me.role === "approver" ? "Phụ trách khoa" : "Nhân viên mới")) : "";
  const pending = dueNow ?? [];
  const hrNotifications: { href: string; title: string; detail: string }[] = [];
  const pendingApprovals = approvals ?? [];
  const overdueEmployees = (employees ?? []).filter((person) => person.overdue_count > 0);
  if (pendingApprovals.length) {
    const lateSla = pendingApprovals.filter((item) => new Date(item.sla_due_at) < new Date()).length;
    hrNotifications.push({
      href: "/hr/approvals",
      title: `${pendingApprovals.length} yêu cầu chờ phê duyệt`,
      detail: lateSla ? `${lateSla} yêu cầu đã quá SLA` : "Trong hạn SLA",
    });
  }
  if (overdueEmployees.length) {
    hrNotifications.push({
      href: `/hr/employees/${overdueEmployees[0].id}`,
      title: `${overdueEmployees.reduce((sum, person) => sum + person.overdue_count, 0)} công việc quá hạn`,
      detail: `${overdueEmployees[0].full_name} · ${overdueEmployees[0].department}${overdueEmployees.length > 1 ? ` và ${overdueEmployees.length - 1} người khác` : ""}`,
    });
  }
  if (escalations?.length) {
    hrNotifications.push({
      href: "/hr/inbox",
      title: `${escalations.length} câu hỏi cần HR xác nhận`,
      detail: escalations[0].question,
    });
  }
  const navAlerts: Record<string, number> = role === "hr" ? {
    "/hr/employees": overdueEmployees.reduce((sum, person) => sum + person.overdue_count, 0),
    "/hr/approvals": pendingApprovals.length,
    "/hr/inbox": escalations?.length ?? 0,
  } : { "/me/checklist": pending.length };

  async function signOut() {
    setUserMenuOpen(false);
    await logout();
    // Nạp lại cả trang: `proxy.ts` phải thấy cookie đã bị xoá để đưa về /login.
    window.location.replace("/login");
  }

  const navigation = role === "hr" ? hrNavigation : role === "approver" ? approverNavigation : employeeNavigation;
  const sectionPath = pathname.startsWith("/hr/credentials") || pathname.startsWith("/hr/department-reviewers") || pathname.startsWith("/hr/intake")
    ? "/hr/employees"
    : pathname.startsWith("/hr/requirements")
      ? "/hr/knowledge"
      : pathname.startsWith("/hr/notices")
        ? "/hr/inbox"
        : pathname;
  const active =
    navigation.find((item) => sectionPath === item.href) ??
    navigation.slice(1).find((item) => sectionPath.startsWith(item.href));

  return (
    <div className={`app-shell ${isConsole ? "hr-shell" : "employee-shell"} ${sidebarCollapsed ? "sidebar-collapsed" : ""}`}>
      <a className="skip-link" href="#main-content">
        Đến nội dung chính
      </a>
      {menuOpen && (
        <button
          className="menu-backdrop"
          aria-label="Đóng menu"
          onClick={() => setMenuOpen(false)}
        />
      )}
      <aside className={`sidebar ${menuOpen ? "is-open" : ""}`}>
        <div className="sidebar-brand">
          <Link
            href={role === "hr" ? "/hr" : role === "approver" ? "/approver" : "/me"}
            aria-label="Buddy - trang chính"
          >
            <Logo />
          </Link>
          <button
            className="icon-button menu-close"
            aria-label="Đóng menu"
            onClick={() => setMenuOpen(false)}
          >
            <X size={20} />
          </button>
          <button
            className="icon-button sidebar-collapse"
            aria-label={sidebarCollapsed ? "Mở rộng thanh bên" : "Thu gọn thanh bên"}
            aria-expanded={!sidebarCollapsed}
            onClick={() => setSidebarCollapsed(!sidebarCollapsed)}
          >
            {sidebarCollapsed ? <ChevronRight size={18} /> : <ChevronLeft size={18} />}
          </button>
        </div>
        <div className="workspace">
          <span className="workspace-icon">
            <span />
            <span />
            <span />
            <span />
          </span>
          <span>
            <strong>Hệ thống y tế X</strong>
            <small>Không gian {role === "hr" ? "HR" : role === "approver" ? "khoa" : "của bạn"}</small>
          </span>
        </div>
        <p className="nav-label">
          {role === "hr" ? "Quản lý onboarding" : role === "approver" ? "Khoa của tôi" : "Hành trình của bạn"}
        </p>
        <nav className="main-nav" aria-label="Điều hướng chính">
          {navigation.map(({ href, label, Icon }) => (
            <Link
              key={href}
              href={href}
              className={active?.href === href ? "active" : ""}
              aria-current={active?.href === href ? "page" : undefined}
              aria-label={`${label}${navAlerts[href] ? `, ${navAlerts[href]} mục cần chú ý` : ""}`}
              onClick={() => setMenuOpen(false)}
            >
              <Icon size={19} strokeWidth={1.7} aria-hidden="true" />
              <span>{label}</span>
              {!!navAlerts[href] && <span className="nav-attention" aria-hidden="true" />}
            </Link>
          ))}
        </nav>
        <div className="sidebar-bottom">
          {/* Không còn lối "xem giao diện role khác": một tài khoản chỉ vào đúng khu vực của
              nó, và `proxy.ts` đưa về nhà nếu mở sai đường. */}
          <button type="button" className="switch-role" onClick={signOut}>
            <LogOut size={18} aria-hidden="true" />
            Đăng xuất
            <ArrowRight size={15} aria-hidden="true" />
          </button>
        </div>
      </aside>
      <div className="app-body">
        <header className="topbar">
          <div className="breadcrumbs">
            <button
              className="icon-button mobile-menu"
              aria-label="Mở menu"
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen(true)}
            >
              <Menu size={22} />
            </button>
            <span>
              {role === "hr" ? "Không gian HR" : role === "approver" ? "Không gian khoa" : "Hành trình của tôi"}
            </span>
            <ChevronRight size={14} aria-hidden="true" />
            <strong>{active?.label ?? "Hồ sơ nhân viên"}</strong>
          </div>
          {role === "hr" && (
            <form className="global-search" action="/hr/employees">
              <Search size={17} aria-hidden="true" />
              <input
                name="q"
                aria-label="Tìm nhân viên"
                autoComplete="off"
                placeholder="Tìm nhân viên, phòng ban…"
              />
              <kbd>↵</kbd>
            </form>
          )}
          <div className="topbar-actions">
            {guide && <PageGuideButton key={`${pathname}:${me?.user_id ?? "anon"}`} guide={guide} storageKey={`buddy-tour:${pathname}:${me?.user_id ?? "anon"}`} />}
            {role === "hr" && (
              <Link className="icon-button" href="/hr/inbox" aria-label="Mở hộp thư hỗ trợ">
                <MessageSquare size={20} aria-hidden="true" />
              </Link>
            )}
            <details className="notifications">
              <summary className="icon-button" aria-label="Xem thông báo" data-tour={role === "hr" ? "attention" : undefined}>
                <Bell size={20} />
                {(role === "hr" ? hrNotifications.length > 0 : pending.length > 0) && <span className="notification-dot" />}
              </summary>
              <div className="notification-popover">
                <strong>{role === "hr" ? `Cần bạn hỗ trợ ${hrNotifications.length}` : "Cần bạn để ý"}</strong>
                {role === "hr" ? (
                  hrNotifications.length ? hrNotifications.map((item) => (
                    <Link className="notification-item" href={item.href} key={item.title} onClick={(event) => event.currentTarget.closest("details")?.removeAttribute("open")}>
                      <span><strong>{item.title}</strong><small>{item.detail}</small></span>
                      <ArrowRight size={15} aria-hidden="true" />
                    </Link>
                  )) : <p>Không có việc nào đang cần bạn xử lý.</p>
                ) : (
                  <>
                    <p>{pending.length ? `${pending.length} việc đến hạn hôm nay hoặc đã quá hạn.` : "Chưa có gì cần xử lý ngay."}</p>
                    <Link href="/me/checklist">Xem chi tiết <ArrowRight size={14} /></Link>
                  </>
                )}
              </div>
            </details>
            <span className="topbar-divider" />
            <div className="user-dropdown-wrapper" ref={userMenuRef}>
              <button
                type="button"
                className={`user-menu ${userMenuOpen ? "is-active" : ""}`}
                aria-label="Menu tài khoản"
                aria-expanded={userMenuOpen}
                onClick={() => setUserMenuOpen((prev) => !prev)}
              >
                <Avatar key={me?.user_id} name={displayName || "?"} color={role === "hr" ? "peach" : "mint"}
                  src={role === "employee" && employeeProfile?.has_photo
                    ? `/api/v1/me/photo?employee=${me?.employee_id ?? ""}` : undefined} />
                <span>
                  <strong>{displayName.split(" ").slice(-2).join(" ") || "…"}</strong>
                  <small>{subtitle}</small>
                </span>
                <ChevronDown
                  size={14}
                  aria-hidden="true"
                  className={userMenuOpen ? "chevron-open" : ""}
                />
              </button>

              {userMenuOpen && (
                <div className="user-popover" role="menu">
                  <div className="user-popover-header">
                    <strong>{displayName || "Đang tải…"}</strong>
                    <small>{me?.email ?? ""}</small>
                    <span className="user-popover-badge">
                      {[subtitle, me?.department].filter(Boolean).join(" · ")}
                    </span>
                  </div>
                  <div className="user-popover-links">
                    {role === "employee" ? (
                      <Link
                        href="/me/profile"
                        onClick={() => setUserMenuOpen(false)}
                      >
                        <User size={15} aria-hidden="true" />
                        <span>Hồ sơ của tôi</span>
                      </Link>
                    ) : (
                      <Link
                        href="/hr/employees"
                        onClick={() => setUserMenuOpen(false)}
                      >
                        <Users size={15} aria-hidden="true" />
                        <span>Danh sách nhân sự</span>
                      </Link>
                    )}
                    {role === "employee" && (
                      <Link href="/me/chat" onClick={() => setUserMenuOpen(false)}>
                        <MessageSquare size={15} aria-hidden="true" />
                        <span>Hỏi Buddy</span>
                      </Link>
                    )}
                    <button
                      type="button"
                      onClick={() => {
                        setUserMenuOpen(false);
                        setChangePasswordOpen(true);
                      }}
                    >
                      <KeyRound size={15} aria-hidden="true" />
                      <span>Đổi mật khẩu</span>
                    </button>
                  </div>
                  <div className="user-popover-footer">
                    <button type="button" className="logout-link" onClick={signOut}>
                      <LogOut size={15} aria-hidden="true" />
                      <span>Đăng xuất</span>
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>
        </header>
        <main key={pathname} id="main-content" className="main-content" tabIndex={-1}>
          {children}
        </main>
      </div>
      {role === "employee" && (
        <nav className="mobile-bottom-nav" aria-label="Điều hướng điện thoại">
          {/* Chọn theo href, không theo thứ tự: thêm một mục vào sidebar không được làm lệch
              thanh dưới của điện thoại. */}
          {["/me", "/me/checklist", "/me/chat", "/me/procedures"]
            .map((href) => employeeNavigation.find((item) => item.href === href)!)
            .map(({ href, label, Icon }) => (
              <Link
                key={href}
                href={href}
                className={pathname === href ? "active" : ""}
                aria-current={pathname === href ? "page" : undefined}
              >
                <Icon size={21} aria-hidden="true" />
                <span>{label}</span>
              </Link>
            ))}
        </nav>
      )}
      <ChangePasswordModal
        open={changePasswordOpen}
        onClose={() => setChangePasswordOpen(false)}
      />
    </div>
  );
}
