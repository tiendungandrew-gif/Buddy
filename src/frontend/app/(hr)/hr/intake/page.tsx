import { IntakeUpload } from "@/components/hr/intake-upload";
import { PageHeading } from "@/components/ui/page-heading";

export default function IntakePage() {
  return (
    <>
      <PageHeading
        title="Nhập đợt tuyển"
        description="Tải Excel và CV — ảnh thẻ có sẵn được lấy từ CV, người thiếu ảnh sẽ có việc bổ sung trong lộ trình."
      />
      <IntakeUpload />
    </>
  );
}
