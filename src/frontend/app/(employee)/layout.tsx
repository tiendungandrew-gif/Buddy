import { AppShell } from "@/components/layout/app-shell";
import { BuddyChatLauncher } from "@/components/employee/buddy-chat-launcher";
import { OnboardingEntry } from "@/components/employee/onboarding-entry";
import "@/components/employee/employee.css";

export default function EmployeeLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <AppShell role="employee">
      <OnboardingEntry>{children}<BuddyChatLauncher /></OnboardingEntry>
    </AppShell>
  );
}
