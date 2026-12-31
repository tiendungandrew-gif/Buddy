import { use } from "react";
import { EmployeeDetail } from "@/components/hr/employee-detail";

/** Hồ sơ một người của khoa. `canEdit={false}`: sửa lộ trình, thêm việc, chốt hoàn tất và vô
 *  hiệu hoá tài khoản là việc HR. Người khoa khác trả 404 ngay ở SQL. */
export default function DeptEmployeePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return <EmployeeDetail employeeId={id} basePath="/approver" canEdit={false} />;
}
