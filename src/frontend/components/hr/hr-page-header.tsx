import Link from "next/link";
import { ChevronRight } from "lucide-react";
import type { ReactNode } from "react";

export function HrPageHeader({
  title,
  description,
  children,
}: {
  title: string;
  description: string;
  children?: ReactNode;
}) {
  return (
    <header className="hr-page-header">
      <div>
        <nav className="hr-page-breadcrumbs" aria-label="Đường dẫn">
          <Link href="/hr">Tổng quan</Link>
          <ChevronRight size={15} aria-hidden="true" />
          <span aria-current="page">{title}</span>
        </nav>
        <h1 className="sr-only">{title}</h1>
        <p>{description}</p>
      </div>
      {children && <div className="heading-actions">{children}</div>}
    </header>
  );
}
