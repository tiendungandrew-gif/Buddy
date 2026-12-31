"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const groups: { title: string; items: { href: string; label: string; badge?: number }[] }[] = [
  {
    title: "Hằng ngày",
    items: [
      { href: "/hr", label: "Dashboard" },
      { href: "/hr/readiness", label: "Sẵn sàng hôm nay" },
    ],
  },
  {
    title: "Con người",
    items: [
      { href: "/hr/employees", label: "Đang onboarding" },
      { href: "/hr/approvals", label: "Chờ duyệt", badge: 3 },
      { href: "/hr/inbox", label: "Câu hỏi escalate", badge: 2 },
    ],
  },
  {
    title: "Tri thức",
    items: [
      { href: "/hr/knowledge", label: "Kho tri thức" },
      { href: "/hr/notices/new", label: "Thông báo nhanh" },
    ],
  },
];

export function HrNav() {
  const pathname = usePathname();
  return (
    <nav aria-label="Điều hướng HR" className="space-y-5">
      {groups.map((g) => (
        <div key={g.title}>
          <p className="eyebrow mb-1.5 px-3">{g.title}</p>
          <ul className="space-y-0.5">
            {g.items.map((it) => {
              const active = pathname === it.href || (it.href !== "/hr" && pathname.startsWith(it.href));
              return (
                <li key={it.href}>
                  <Link
                    href={it.href}
                    aria-current={active ? "page" : undefined}
                    className={`flex items-center justify-between gap-2 rounded-md px-3 py-1.5 text-sm font-medium ${
                      active ? "bg-brand-wash text-brand-ink" : "text-ink-2 hover:bg-surface-2"
                    }`}
                  >
                    {it.label}
                    {it.badge ? (
                      <span className="tnum rounded-full bg-surface-2 px-1.5 text-[11px] font-bold text-ink-2">
                        {it.badge}
                      </span>
                    ) : null}
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </nav>
  );
}
