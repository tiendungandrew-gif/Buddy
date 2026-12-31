"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const items = [
  { href: "/me", label: "Hôm nay", icon: "🏠" },
  { href: "/me/checklist", label: "Checklist", icon: "☑️" },
  { href: "/me/chat", label: "Hỏi Buddy", icon: "💬" },
  { href: "/me/contacts", label: "Liên hệ", icon: "👥" },
] as const;

export function EmployeeNav() {
  const pathname = usePathname();
  return (
    <nav
      aria-label="Điều hướng chính"
      className="sticky bottom-0 z-20 border-t border-line bg-surface"
      style={{ paddingBottom: "env(safe-area-inset-bottom, 0px)" }}
    >
      <ul className="mx-auto grid max-w-[520px] grid-cols-4">
        {items.map((it) => {
          const active = pathname === it.href;
          return (
            <li key={it.href}>
              <Link
                href={it.href}
                aria-current={active ? "page" : undefined}
                className={`flex flex-col items-center gap-0.5 py-2.5 text-[11px] font-semibold ${
                  active ? "text-brand-ink" : "text-ink-3"
                }`}
              >
                <span aria-hidden className="text-lg leading-none">
                  {it.icon}
                </span>
                {it.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
