import { BuddyChat } from "@/components/employee/buddy-chat";
import { PageHeading } from "@/components/ui/page-heading";

export const metadata = { title: "Hỏi Buddy" };

export default function ChatPage() {
  return (
    <>
      <PageHeading
        title="Hỏi Buddy"
        description="Buddy trả lời dựa trên tài liệu onboarding HR đã duyệt và luôn dẫn nguồn. Chưa có căn cứ thì Buddy nói thẳng và chuyển bạn sang HR."
      />
      <BuddyChat />
    </>
  );
}
