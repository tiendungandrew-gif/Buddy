import { NoticeForm } from "@/components/hr/notice-form";
import { PageHeading } from "@/components/ui/page-heading";

export default function NewNoticePage() {
  return (
    <>
      <PageHeading
        title="Thông báo nhanh"
        description="Thông tin thay đổi được nhìn thấy kịp thời, đúng người."
      />
      <NoticeForm />
    </>
  );
}
