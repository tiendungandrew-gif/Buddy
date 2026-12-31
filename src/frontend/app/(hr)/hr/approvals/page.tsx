import { ApprovalList } from "@/components/hr/approval-list";
import { PageHeading } from "@/components/ui/page-heading";

export default function ApprovalsPage() {
  return (
    <>
      <PageHeading
        title="Phê duyệt yêu cầu"
        description="Đúng quyền, đúng người. Mỗi quyết định đều có căn cứ."
      />
      <ApprovalList />
    </>
  );
}
