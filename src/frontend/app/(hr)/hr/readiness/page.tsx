import { ReadinessCheck } from "@/components/hr/readiness-check";
import { PageHeading } from "@/components/ui/page-heading";

export default function ReadinessPage() {
  return (
    <>
      <PageHeading
        title="Sẵn sàng cho ngày mới"
        description="Kiểm tra lộ trình, tài liệu và những thông tin đang cập nhật."
      />
      <ReadinessCheck />
    </>
  );
}
