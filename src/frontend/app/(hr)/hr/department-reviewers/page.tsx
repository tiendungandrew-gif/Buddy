"use client";

import { useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import { useApi } from "@/lib/use-api";

type Reviewer = { id: string; email: string; full_name: string; department: string; is_active: boolean };
type Created = { id: string; email: string; department: string; initial_password: string };

export default function DepartmentReviewersPage() {
  const { data: reviewers, error: loadError, reload } = useApi<Reviewer[]>("/hr/department-reviewers");
  const { data: employees, error: employeesError } = useApi<{ department: string }[]>("/hr/employees");
  // Khoa đã có bộ yêu cầu đang dùng cũng chọn được: cấp người phụ trách trước khi khoa có người mới đầu tiên.
  const { data: sets, error: setsError } = useApi<{ department: string | null; is_active: boolean }[]>("/hr/requirement-sets");
  const departments = [...new Set([
    ...(employees ?? []).map(employee => employee.department),
    ...(sets ?? []).filter(set => set.is_active && set.department).map(set => set.department as string),
  ])].sort((a, b) => a.localeCompare(b, "vi"));
  const loading = (employees === null && !employeesError) || (sets === null && !setsError);
  const [created, setCreated] = useState<Created | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    setError(""); setCreated(null); setBusy(true);
    try {
      const account = await api<Created>("/hr/department-reviewers", { method: "POST", body: JSON.stringify({
        full_name: data.get("full_name"), email: data.get("email"), department: data.get("department"),
      }) });
      setCreated(account);
      form.reset();
      reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Chưa tạo được tài khoản.");
    } finally {
      setBusy(false);
    }
  }

  return <div className="department-reviewer-admin">
    <header className="page-heading"><h1>Tài khoản phụ trách khoa</h1>
      <p>Cấp quyền đánh giá công việc thực hành cho người phụ trách đúng khoa. Chọn được khoa đã có nhân viên hoặc đã có bộ yêu cầu đang dùng.</p></header>
    <section className="panel" style={{ padding: 28, maxWidth: 680 }}>
      <h2>Cấp tài khoản</h2>
      <form className="form-stack" onSubmit={submit}>
        <label>Họ tên người phụ trách<input name="full_name" required minLength={2} maxLength={200} /></label>
        <label>Email đăng nhập<input name="email" type="email" required /></label>
        <label>Khoa/phòng<select name="department" required defaultValue="" disabled={!departments.length}>
          <option value="">{loading ? "Đang tải danh sách khoa…" : departments.length ? "Chọn khoa" : "Chưa có khoa nào"}</option>
          {departments.map(department => <option key={department} value={department}>{department}</option>)}
        </select></label>
        {!loading && !departments.length && <p className="inline-notice warning" role="status">
          Chưa có khoa nào để chọn. Nạp bộ yêu cầu của khoa ở trang Bộ yêu cầu bắt buộc, hoặc nhập đợt tuyển có nhân viên thuộc khoa đó, rồi quay lại đây.
        </p>}
        <button className="button primary" type="submit" disabled={busy || !departments.length}>{busy ? "Đang tạo…" : "Cấp tài khoản"}</button>
      </form>
      {error && <p className="inline-notice warning" role="alert">{error}</p>}
      {created && <div className="inline-notice success" role="status">
        <strong>Đã cấp tài khoản cho {created.department}</strong>
        <p>Email: {created.email}</p><p>Mật khẩu khởi tạo: <code>{created.initial_password}</code></p>
        <small>Hãy chuyển trực tiếp cho người phụ trách. Mật khẩu chỉ hiển thị lần này.</small>
      </div>}
    </section>
    <section className="panel" style={{ padding: 28, marginTop: 24 }}>
      <h2>Người phụ trách đã có tài khoản</h2>
      {loadError && <p role="alert">{loadError}</p>}
      {reviewers?.length === 0 && <p>Chưa có tài khoản phụ trách khoa.</p>}
      {reviewers?.map(reviewer => <p key={reviewer.id} style={{ borderTop: "1px solid var(--border)", paddingTop: 14 }}>
        <strong>{reviewer.full_name}</strong> · {reviewer.department} · {reviewer.email} {reviewer.is_active ? "" : "· Đã khóa"}
      </p>)}
    </section>
  </div>;
}
