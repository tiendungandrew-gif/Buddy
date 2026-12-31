import { RequirementBuilder } from "@/components/hr/requirement-builder";
import { PageHeading } from "@/components/ui/page-heading";

export default function RequirementsPage() {
  return (
    <>
      <PageHeading
        title="Bộ yêu cầu bắt buộc"
        description="AI đọc tài liệu đã nạp để đề xuất việc bắt buộc; HR kiểm câu trích và duyệt trước khi lộ trình sử dụng."
      />
      <RequirementBuilder />
    </>
  );
}
