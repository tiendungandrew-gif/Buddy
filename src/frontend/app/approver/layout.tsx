import { AppShell } from "@/components/layout/app-shell";
import "@/components/hr/hr.css";

/** Console trưởng khoa: cùng vỏ và cùng CSS với console HR, khác ở phạm vi dữ liệu.
 *
 * Trước đây `app/approver/` nằm ngoài `AppShell` nên hai trang đánh giá thực hành và đối chiếu
 * giấy phép không có sidebar, không có thông báo, không có đường về đâu. Giờ chúng ở trong vỏ.
 */
export default function ApproverLayout({ children }: { children: React.ReactNode }) {
  return <AppShell role="approver">{children}</AppShell>;
}
