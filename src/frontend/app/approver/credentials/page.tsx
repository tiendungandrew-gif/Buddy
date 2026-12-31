import { CredentialWorkspace } from "@/components/credentials/credential-workspace";

/** Đối chiếu giấy phép hành nghề. Thanh điều hướng rời trước đây đã bỏ: trang này giờ nằm trong
 *  vỏ console (`app/approver/layout.tsx`) nên sidebar đã có đường sang các trang khác. */
export default function CredentialsApprovalPage() {
  return <CredentialWorkspace role="approver" />;
}
