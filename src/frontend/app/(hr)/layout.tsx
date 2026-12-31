import { AppShell } from "@/components/layout/app-shell";
import "@/components/hr/hr.css";

export default function HrLayout({ children }: { children: React.ReactNode }) {
  return <AppShell role="hr">{children}</AppShell>;
}
