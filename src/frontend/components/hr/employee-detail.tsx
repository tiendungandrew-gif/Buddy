"use client";

import Link from "next/link";
import Image from "next/image";
import { useState, type FormEvent } from "react";
import { ArrowLeft, Ban, CalendarDays, ChevronDown, PenLine, Plus, Trash2 } from "lucide-react";
import { Avatar } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import {
  addPlanItem,
  deactivateAccount,
  deletePlanItem,
  patchPlanItem,
  useApi,
  type ChecklistRow,
  type EmployeeDetail as Detail,
} from "@/lib/hr";
import { api } from "@/lib/api";
import { PHASE_LABELS, type Phase } from "@/lib/intake";
import { dateOf, dueAtFromDate, formatDate } from "@/lib/dates";
import { LEARNING_LEVELS } from "@/lib/plan";
import { isDepartmentReviewTask } from "@/lib/task-guidance";

const STATUS_LABELS: Record<string, string> = {
  pending: "Chưa làm",
  in_progress: "Đang làm",
  waiting_approval: "Chờ duyệt",
  done: "Hoàn thành",
  skipped: "Bỏ qua",
  blocked: "Đang vướng",
};
const PHASES = Object.keys(PHASE_LABELS) as Phase[];

const closed = (item: ChecklistRow) => item.status === "done" || item.status === "skipped";
const overdue = (item: ChecklistRow) => !closed(item) && !!item.due_at && new Date(item.due_at) < new Date();

/** Hồ sơ một người mới. Dùng cho cả console HR và console trưởng khoa.
 *
 * `basePath` đổi nguồn dữ liệu: `/hr` thấy mọi người, `/dept` chỉ thấy khoa của chính mình và trả
 * 404 cho người khoa khác (phạm vi thực thi trong SQL — xem `routes/department.py`).
 *
 * `canEdit=false` bỏ hẳn các form ghi: sửa lộ trình, thêm việc, chốt hoàn tất onboarding và vô
 * hiệu hoá tài khoản đều là việc HR. Server vẫn là nơi chặn thật (`/hr/*` trả 403 cho trưởng
 * khoa); cờ này chỉ để không hiện ra nút bấm vào là lỗi.
 */
export function EmployeeDetail({
  employeeId,
  basePath = "/hr",
  canEdit = true,
}: {
  employeeId: string;
  basePath?: string;
  canEdit?: boolean;
}) {
  const { data, error, reload } = useApi<Detail>(`${basePath}/employees/${employeeId}`);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);

  /** Mọi lần ghi đi qua đây: một chỗ bật cờ busy, báo kết quả và nạp lại hồ sơ. */
  async function run(done: string, work: () => Promise<unknown>) {
    if (busy) return;
    setBusy(true);
    setMessage("");
    try {
      await work();
      setMessage(done);
      reload();
    } catch (cause) {
      setMessage(cause instanceof Error ? cause.message : "Không cập nhật được công việc.");
    } finally {
      setBusy(false);
    }
  }

  async function decide(itemId: string, event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const status = String(form.get("status"));
    const reason = String(form.get("reason"));
    if (!data?.plan_id) return;
    await run(status === "done" ? "Đã xác nhận công việc." : "Đã yêu cầu nhân viên bổ sung minh chứng.", () =>
      patchPlanItem(data.plan_id!, itemId, { status, reason }),
    );
  }

  /** Cắt quyền đăng nhập của người này. `reload()` trong `run` đổi panel sang "Đã khóa". */
  async function deactivate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const reason = String(new FormData(event.currentTarget).get("reason") ?? "").trim();
    await run("Đã vô hiệu hoá tài khoản.", () => deactivateAccount(employeeId, reason));
  }

  /** ONB-01 + ONB-02: sửa tiêu đề, mô tả và hạn của một mục đang chạy. Không đổi trạng thái. */
  async function edit(item: ChecklistRow, event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const due = String(form.get("due_date") ?? "");
    if (!data?.plan_id) return;
    const patch = {
      description: String(form.get("description") ?? "").trim() || null,
      due_at: due ? dueAtFromDate(due) : null,
      // Tiêu đề mục phủ yêu cầu bắt buộc là tiêu đề chuẩn của bộ yêu cầu; server từ chối nếu gửi.
      ...(item.origin === "requirement" ? {} : { title: String(form.get("title") ?? "").trim() }),
    };
    await run("Đã lưu thay đổi công việc.", () => patchPlanItem(data.plan_id!, item.id, patch));
  }

  /** ONB-03: thêm một công việc ngoài quy trình có sẵn. */
  async function addTask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    const due = String(values.get("due_date") ?? "");
    if (!data?.plan_id) return;
    await run("Đã thêm công việc vào lộ trình.", async () => {
      await addPlanItem(data.plan_id!, {
        title: String(values.get("title") ?? "").trim(),
        description: String(values.get("description") ?? "").trim() || null,
        phase: values.get("phase") as Phase,
        due_at: due ? dueAtFromDate(due) : null,
        verify_by: values.get("verify_by") as "self" | "system" | "approver",
        required: values.get("required") === "on",
        reason: String(values.get("reason") ?? "").trim(),
      });
      form.reset();
    });
  }

  async function removeTask(itemId: string) {
    if (!data?.plan_id) return;
    setConfirmDelete(null);
    await run("Đã xoá công việc khỏi lộ trình.", () => deletePlanItem(data.plan_id!, itemId));
  }

  async function finish(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const reason = String(new FormData(event.currentTarget).get("reason"));
    await run("Đã chốt hoàn tất onboarding.", () =>
      api(`/hr/employees/${employeeId}/complete`, { method: "POST", body: JSON.stringify({ reason }) }),
    );
  }

  if (error) return <p role="status" className="form-status">{error}</p>;
  if (!data) return <p className="empty-state">Đang tải hồ sơ…</p>;

  const items = data.checklist;
  const learning = data.learning;
  const overdueCount = items.filter(overdue).length;
  const progress = items.length ? Math.round((100 * items.filter(closed).length) / items.length) : 0;

  return (
    <>
      <Link href={`${basePath}/employees`} className="back-link">
        <ArrowLeft size={16} aria-hidden="true" />
        Danh sách nhân viên
      </Link>
      <section className="panel employee-profile-heading">
        {data.has_photo ? <Image unoptimized src={`/api/v1${basePath}/employees/${employeeId}/photo`} alt={`Ảnh thẻ ${data.full_name}`} width={68} height={68} className="employee-detail-photo" /> : <Avatar name={data.full_name} />}
        <div>
          <h1>{data.full_name}</h1>
          <p>
            {data.position} · {data.department}
          </p>
          <span className="soft-label">
            <CalendarDays size={15} aria-hidden="true" />
            Bắt đầu {formatDate(data.start_date, { day: "numeric", month: "long", year: "numeric" })}
          </span>
        </div>
        <Badge tone={overdueCount ? "warning" : "success"}>{overdueCount ? "Cần hỗ trợ" : "Đúng tiến độ"}</Badge>
      </section>
      <div className="detail-grid">
        <section className="panel detail-plan">
          <div className="panel-heading">
            <div>
              <h2>Tiến độ onboarding</h2>
              <p>
                {overdueCount} công việc quá hạn
                {data.revision !== null && ` · lộ trình bản ${data.revision}`}
              </p>
            </div>
          </div>
          <Progress value={progress} />
          <p className="detail-plan-hint">Chọn một công việc để xem minh chứng và xử lý.</p>
          {items.length ? (
            PHASES.filter((phase) => items.some((item) => item.phase === phase)).map((phase) => (
              <div className="phase-summary" key={phase}>
                <h3>{PHASE_LABELS[phase]}</h3>
                {items
                  .filter((item) => item.phase === phase)
                  .map((item) => (
                    <details className="summary-task" key={item.id}>
                      <summary className="summary-task-heading">
                        <span>
                          <strong>{item.title}</strong>
                          <small>
                            {item.due_at ? `Hạn ${formatDate(item.due_at)}` : "Chưa đặt hạn"} ·{" "}
                            {isDepartmentReviewTask(item) ? "Phụ trách khoa đánh giá" : item.verify_by === "self" ? "Nhân viên tự xác nhận" : item.verify_by === "system" ? "Hệ thống xác nhận" : "Người duyệt xác nhận"}
                          </small>
                        </span>
                        <Badge tone={item.status === "done" ? "success" : overdue(item) ? "danger" : "neutral"}>
                          {overdue(item) ? "Quá hạn" : (STATUS_LABELS[item.status] ?? item.status)}
                        </Badge>
                        <ChevronDown size={16} aria-hidden="true" />
                      </summary>
                      <div className="summary-task-details">
                        {/* Mô tả là phần người mới đọc để biết phải làm gì — HR phải thấy được nó
                            trước khi sửa, nên nó hiện ngay đầu, trước mọi căn cứ và minh chứng. */}
                        {item.description && <p className="task-description">{item.description}</p>}
                        {item.rationale?.requirement_source && (
                          <details className="intake-excerpt">
                            <summary>
                              Bắt buộc theo{" "}
                              {item.rationale.requirement_source.title || item.rationale.requirement_source.document_id}
                            </summary>
                            {item.rationale.requirement_source.quote && (
                              <blockquote>{item.rationale.requirement_source.quote}</blockquote>
                            )}
                          </details>
                        )}
                        {!item.required && item.rationale?.reason && <small>{item.rationale.reason}</small>}
                        {item.evidence?.note && <small>Minh chứng: {item.evidence.note}</small>}
                        {item.evidence?.reading_receipt && <small>Đã ghi nhận xem {item.evidence.reading_receipt.progress}% đoạn văn bản “{item.evidence.reading_receipt.title}” · phiên bản {item.evidence.reading_receipt.version} · {new Date(item.evidence.reading_receipt.acknowledged_at).toLocaleString("vi-VN")}. Nhân viên đã xác nhận đọc; kiểm tra bước ký riêng nếu có yêu cầu.</small>}
                        {item.evidence?.learning_assessment && <details className="intake-excerpt">
                          <summary>Phần đã học · AI: {item.evidence.learning_assessment.decision === "ready" ? "đáp ứng" : item.evidence.learning_assessment.decision === "revise" ? "cần bổ sung" : "thiếu tài liệu đối chiếu"}</summary>
                          <p>{item.evidence.learning_assessment.reflection}</p>
                          <p>Nhận xét: {item.evidence.learning_assessment.feedback}</p>
                          {item.evidence.learning_assessment.sources.map(source => <small key={source.document_id}>Căn cứ: {source.title} · bản {source.version}</small>)}
                        </details>}
                        {item.evidence?.learning_quiz_result && <details className="intake-excerpt">
                          <summary>Quiz ôn tập · {item.evidence.learning_quiz_result.decision === "passed" ? `${item.evidence.learning_quiz_result.score}/${item.evidence.learning_quiz_result.total} câu đúng` : item.evidence.learning_quiz_result.decision === "retry" ? "đang làm lại" : "thiếu tài liệu, cần người phụ trách xem"}</summary>
                          <p>{item.evidence.learning_quiz_result.feedback}</p>
                          {item.evidence.learning_quiz_result.sources?.map(source => <small key={source.document_id}>Căn cứ: {source.title} · bản {source.version}</small>)}
                        </details>}
                        {isDepartmentReviewTask(item) && <small>{item.status === "waiting_approval" ? "Đang chờ người phụ trách khoa đánh giá." : item.evidence?.department_review?.decision === "needs_changes" ? "Người phụ trách khoa yêu cầu trao đổi thêm." : item.status === "done" ? "Khoa đã xác nhận hoàn thành." : "Nhân viên chưa gửi yêu cầu đánh giá."}</small>}
                        {item.evidence?.files?.map((file) => file.id && <a key={file.id} className="text-link" href={`/api/v1/evidence-files/${file.id}`} target="_blank" rel="noreferrer">Tải {file.name}</a>)}
                        {item.credential_review ? (canEdit && <Link className="text-link" href="/hr/credentials">Mở hồ sơ giấy phép</Link>) : item.action_type === "form" ? <Link className="text-link" href={`${basePath}/approvals`}>Xử lý phiếu cấp quyền</Link> : canEdit && !isDepartmentReviewTask(item) && !closed(item) && data.plan_id && <form method="post" className="form-stack" onSubmit={event => decide(item.id, event)}>
                          <label>Ghi nhận công việc<select name="status"><option value="done">Xác nhận hoàn thành</option><option value="pending">Yêu cầu bổ sung</option>{!item.required && <option value="skipped">Bỏ qua mục tự chọn</option>}</select></label>
                          <label>Căn cứ hoặc yêu cầu bổ sung<textarea name="reason" required minLength={10} maxLength={2000} placeholder={item.verify_by === "system" ? "Ghi kết quả đã đối chiếu trên hệ thống học tập" : "Ghi minh chứng đã kiểm tra"} /></label>
                          <button type="submit" className="button primary" disabled={busy}>Lưu xác nhận</button>
                        </form>}
                        {/* ONB-01 + ONB-02: sửa nội dung công việc, tách khỏi form chốt trạng thái
                            ở trên — sửa chữ và xác nhận hoàn thành là hai quyết định khác nhau. */}
                        {canEdit && !closed(item) && data.plan_id && (
                          <details className="task-edit">
                            <summary><PenLine size={13} aria-hidden="true" /> Sửa nội dung công việc</summary>
                            <form method="post" className="form-stack" onSubmit={(event) => edit(item, event)}>
                              <label>
                                Tiêu đề
                                <input name="title" defaultValue={item.title} maxLength={500} required
                                  readOnly={item.origin === "requirement"} />
                              </label>
                              {item.origin === "requirement" && (
                                <small>Mục bắt buộc giữ tiêu đề chuẩn của bộ yêu cầu. Sửa mô tả hoặc hạn thay vì tiêu đề.</small>
                              )}
                              <label>
                                Mô tả · các bước người mới phải làm
                                <textarea name="description" defaultValue={item.description ?? ""} rows={5} maxLength={5000}
                                  placeholder="Ghi rõ từng bước, mỗi bước một dòng." />
                              </label>
                              <label>
                                Hạn
                                <input name="due_date" type="date" defaultValue={dateOf(item.due_at) ?? ""} />
                              </label>
                              <div className="task-edit-actions">
                                <button type="submit" className="button primary" disabled={busy}>Lưu thay đổi</button>
                                {item.origin === "hr" && item.status === "pending" && !item.evidence && (
                                  confirmDelete === item.id ? (
                                    <>
                                      <button type="button" className="button secondary task-delete" disabled={busy}
                                        onClick={() => void removeTask(item.id)}>Xoá thật</button>
                                      <button type="button" className="button secondary"
                                        onClick={() => setConfirmDelete(null)}>Huỷ</button>
                                    </>
                                  ) : (
                                    <button type="button" className="button secondary" disabled={busy}
                                      onClick={() => setConfirmDelete(item.id)}>
                                      <Trash2 size={14} aria-hidden="true" /> Xoá công việc
                                    </button>
                                  )
                                )}
                              </div>
                            </form>
                          </details>
                        )}
                      </div>
                    </details>
                  ))}
              </div>
            ))
          ) : (
            <div className="empty-state">
              <CalendarDays size={28} aria-hidden="true" />
              <h3>Chưa có lộ trình đang chạy</h3>
              <p>Hồ sơ này chưa có lộ trình ở trạng thái active.</p>
            </div>
          )}
          {/* ONB-03: quy trình chuẩn không phủ hết mọi trường hợp — HR thêm việc riêng ở đây.
              Mục thêm tay mang origin='hr', không chiếm chỗ của một yêu cầu bắt buộc nào. */}
          {canEdit && data.plan_id && data.status !== "completed" && (
            <details className="task-add">
              <summary><Plus size={14} aria-hidden="true" /> Thêm công việc ngoài quy trình</summary>
              <form method="post" className="form-stack" onSubmit={addTask}>
                <label>
                  Tiêu đề
                  <input name="title" required maxLength={500} placeholder="VD: Bàn giao chìa khoá tủ thuốc khoa" />
                </label>
                <label>
                  Mô tả · các bước người mới phải làm
                  <textarea name="description" rows={4} maxLength={5000}
                    placeholder="Ghi rõ từng bước, mỗi bước một dòng." />
                </label>
                <div className="task-add-grid">
                  <label>
                    Giai đoạn
                    <select name="phase" defaultValue="week1">
                      {PHASES.map((phase) => <option key={phase} value={phase}>{PHASE_LABELS[phase]}</option>)}
                    </select>
                  </label>
                  <label>
                    Hạn
                    <input name="due_date" type="date" />
                  </label>
                  <label>
                    Ai xác nhận
                    <select name="verify_by" defaultValue="self">
                      <option value="self">Nhân viên tự xác nhận</option>
                      <option value="approver">Người phụ trách xác nhận</option>
                      <option value="system">Hệ thống xác nhận</option>
                    </select>
                  </label>
                  <label className="task-add-required">
                    <input name="required" type="checkbox" />
                    Bắt buộc hoàn thành
                  </label>
                </div>
                <label>
                  Lý do thêm việc này
                  <textarea name="reason" required minLength={10} maxLength={2000}
                    placeholder="VD: Khoa yêu cầu riêng cho ca trực đêm, chưa có trong bộ yêu cầu chuẩn." />
                </label>
                <button type="submit" className="button primary" disabled={busy}>Thêm vào lộ trình</button>
              </form>
            </details>
          )}
          {data.status === "completed" ? (
            <p className="inline-notice success">Onboarding đã được HR chốt hoàn tất.</p>
          ) : canEdit && items.length > 0 && items.every(closed) ? (
            <form method="post" className="form-stack completion-form" onSubmit={finish}>
              <label>Nhận xét tổng kết<textarea name="reason" required minLength={3} maxLength={2000} /></label>
              <button className="button primary" disabled={busy}>Chốt hoàn tất onboarding</button>
            </form>
          ) : null}
          {message && <p role="status" className="form-status">{message}</p>}
        </section>
        <aside>
          {learning && learning.level !== "no_data" && (
            <section className="panel account-summary">
              {/* Cùng con số nhân viên thấy ở /me/training: server tính một lần. */}
              <h2>Đào tạo và hội nhập</h2>
              <dl className="request-details">
                <div>
                  <dt>Mức hội nhập</dt>
                  <dd>
                    {learning.basis === "coverage_only" ? learning.coverage_percent : learning.score}%{" "}
                    <Badge tone={LEARNING_LEVELS[learning.level].tone}>{LEARNING_LEVELS[learning.level].label}</Badge>
                  </dd>
                </div>
                <div>
                  <dt>Nội dung đã học</dt>
                  <dd>{learning.done}/{learning.total} việc · đã đọc {learning.reading_done}/{learning.reading_total} tài liệu</dd>
                </div>
                <div>
                  <dt>Bài ôn tập</dt>
                  <dd>
                    {learning.answered_questions
                      ? `Đúng ${learning.correct_answers}/${learning.answered_questions} câu · ${learning.quiz_attempts} lượt làm`
                      : "Chưa làm bài nào, chưa đo được mức hiểu"}
                  </dd>
                </div>
              </dl>
              <p className="detail-plan-hint">{learning.reason}</p>
              {learning.needs_support.map((entry) => (
                <p className="inline-notice warning" key={entry.item_id}>
                  {entry.title}: {entry.reason}
                </p>
              ))}
            </section>
          )}
          <section className="panel account-summary">
            <h2>Tài khoản Buddy</h2>
            {data.login_email ? (
              <dl className="request-details">
                <div>
                  <dt>Email đăng nhập</dt>
                  <dd>{data.login_email}</dd>
                </div>
                <div>
                  <dt>Trạng thái</dt>
                  <dd>{data.account_active ? "Đang hoạt động" : "Đã khóa"}</dd>
                </div>
                <div>
                  <dt>Lần đăng nhập cuối</dt>
                  <dd>{data.last_login_at ? formatDate(data.last_login_at, { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "Chưa đăng nhập"}</dd>
                </div>
              </dl>
            ) : (
              <p>Hồ sơ này chưa được cấp tài khoản đăng nhập.</p>
            )}
            {canEdit && data.login_email && data.account_active && (
              <details className="account-deactivate">
                <summary>
                  <Ban size={14} aria-hidden="true" /> Vô hiệu hoá tài khoản
                </summary>
                <form onSubmit={(event) => void deactivate(event)}>
                  <p>
                    Người này sẽ không đăng nhập được nữa. Hồ sơ, lộ trình và minh chứng đã nộp vẫn
                    giữ nguyên.
                  </p>
                  <label>
                    Lý do
                    <input name="reason" required minLength={3} maxLength={2000}
                      placeholder="Ví dụ: đã nghỉ việc từ 10/10" />
                  </label>
                  <button type="submit" className="button secondary task-delete" disabled={busy}>
                    Vô hiệu hoá
                  </button>
                </form>
              </details>
            )}
          </section>
          <section className="panel contact-summary">
            <h2>Thông tin hợp đồng</h2>
            <dl className="request-details">
              <div>
                <dt>Chi nhánh</dt>
                <dd>{data.branch}</dd>
              </div>
              <div>
                <dt>Loại hợp đồng</dt>
                <dd>{data.contract_type}</dd>
              </div>
              <div>
                <dt>Ca làm</dt>
                <dd>{data.shift}</dd>
              </div>
              <div>
                <dt>Email liên hệ</dt>
                <dd>{data.email ?? "Chưa có"}</dd>
              </div>
            </dl>
            {canEdit && (
              <Link href="/hr/inbox" className="button secondary full">
                Mở hộp thư hỗ trợ
              </Link>
            )}
          </section>
        </aside>
      </div>
    </>
  );
}
