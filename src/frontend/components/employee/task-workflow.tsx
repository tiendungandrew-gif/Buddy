"use client";

import Link from "next/link";
import { useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  Clock3,
  ShieldCheck,
  Sprout,
  UserRound,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { PageHeading } from "@/components/ui/page-heading";
import { formatDate } from "@/lib/dates";
import { useMe } from "@/lib/employee";
import { api } from "@/lib/api";
import { emitRobotTaskCompleted, emitRobotOcrError } from "@/lib/robot-events";
import {
  PHASES,

  STATE_LABELS,
  guidanceFor,
  needsEvidence,
  scheduleOf,
  stateOf,
  type PlanItem,
} from "@/lib/plan";
import { TaskEvidenceForm } from "./task-evidence-form";
import { TaskSourcePreview } from "./task-source-preview";
import { LearningQuiz } from "./learning-quiz";
import { DepartmentReviewFeedback, DepartmentReviewStep } from "./department-review-step";
import { AccessRequestForm } from "./access-request-form";
import { CredentialWorkspace } from "@/components/credentials/credential-workspace";
import { isDepartmentReviewTask, isGuidedLearningTask, isReadingTask } from "@/lib/task-guidance";
import "./task-workflow.css";

function credentialDocumentType(item: PlanItem) {
  if (item.rationale?.credential_document_type) return item.rationale.credential_document_type;
  if (/chứng chỉ hành nghề|cchn/i.test(item.title)) return "LEGACY_KCB_CERTIFICATE";
  if (/giấy phép hành nghề/i.test(item.title)) return "KCB_PRACTICE_LICENSE";
  if (/bằng (đại học|tốt nghiệp)/i.test(item.title)) return "HMU_UNIVERSITY_DIPLOMA";
  return item.credential_review ? "KCB_PRACTICE_LICENSE" : null;
}

export function TaskWorkflow({ itemId }: { itemId: string }) {
  const { items, loading, error, submitEvidence, reload } = useMe();
  const [failure, setFailure] = useState("");
  const [portrait, setPortrait] = useState<File | null>(null);
  const [savingPortrait, setSavingPortrait] = useState(false);

  const item = items.find((candidate) => candidate.id === itemId);

  if (loading) return <p className="empty-state">Đang tải công việc…</p>;
  if (!item)
    return (
      <div className="task-workflow">
        <Link className="back-link" href="/me/checklist">
          <ArrowLeft size={16} aria-hidden="true" />
          Trở về lịch công việc
        </Link>
        <p role="alert" className="inline-notice warning">
          {error || "Không tìm thấy công việc này trong lộ trình của bạn."}
        </p>
      </div>
    );

  if (item.rationale?.portrait_upload) return <div className="task-workflow">
    <Link className="back-link" href="/me/checklist"><ArrowLeft size={16} aria-hidden="true" /> Trở về lịch công việc</Link>
    <PageHeading title={item.title} description="Công việc bắt buộc để hoàn thiện hồ sơ nhân viên." />
    <section className="panel form-stack">
      {item.status === "done" ? <p role="status">Đã lưu ảnh thẻ vào hồ sơ nhân viên.</p> : <form className="form-stack" onSubmit={async event => {
        event.preventDefault();
        if (!portrait) return;
        setSavingPortrait(true);
        setFailure("");
        try {
          const form = new FormData();
          form.append("photo", portrait);
          await api(`/me/checklist/${item.id}/photo`, { method: "POST", body: form });
          emitRobotTaskCompleted(item.title);
          reload();
        } catch (cause) {
          emitRobotOcrError("Ảnh chân dung chưa đúng yêu cầu (tối thiểu 200 × 200 px, tối đa 5 MB).");
          setFailure(cause instanceof Error ? cause.message : "Không lưu được ảnh thẻ.");
        } finally { setSavingPortrait(false); }

      }}>
        <p>Chọn ảnh chân dung rõ mặt, JPG/PNG, tối thiểu 200 × 200 px và tối đa 5 MB.</p>
        <label>Ảnh thẻ của bạn<input type="file" accept="image/jpeg,image/png" required onChange={event => setPortrait(event.target.files?.[0] ?? null)} /></label>
        <button className="button primary" type="submit" disabled={!portrait || savingPortrait}>{savingPortrait ? "Đang lưu…" : "Lưu ảnh và hoàn thành"}</button>
        {failure && <p role="alert">{failure}</p>}
      </form>}
    </section>
  </div>;

  const documentType = credentialDocumentType(item);
  if (documentType) return <div className="task-workflow">
    <Link className="back-link" href="/me/checklist">Trở về lịch công việc</Link>
    <PageHeading title={item.title} description="Tải ảnh giấy tờ, quét OCR và kiểm tra thông tin trước khi HR đối chiếu." />
    <CredentialWorkspace role="employee" task={{ itemId: item.id, documentType }} />
  </div>;

  if (isReadingTask(item)) return <div className="task-workflow">
    <Link className="back-link" href="/me/checklist">Trở về lịch công việc</Link>
    <PageHeading title={item.title} description="Mở văn bản, xem hết phần được giao rồi xác nhận đã đọc ngay trong hệ thống." />
    <TaskSourcePreview item={item} onAcknowledged={reload} />
    <p className="inline-notice">{item.status === "done" ? "Công việc đã hoàn thành." : item.evidence?.reading_receipt ? "Người phụ trách đang kiểm tra xác nhận đọc." : "Bạn không cần chụp ảnh màn hình làm minh chứng đọc tài liệu."}</p>
  </div>;

  if (item.action_type === "form") return <div className="task-workflow">
    <Link className="back-link" href="/me/checklist">Trở về lịch công việc</Link>
    <PageHeading title={item.title} description={item.description ?? "Gửi phiếu và theo dõi kết quả phê duyệt."} />
    <AccessRequestForm item={item} onSubmitted={reload} />
  </div>;

  const guidance = guidanceFor(item);
  const state = stateOf(item);
  const { date, time } = scheduleOf(item);
  const done = state === "done";
  const waiting = state === "waiting";
  const guidedLearning = isGuidedLearningTask(item);
  const departmentReview = isDepartmentReviewTask(item);
  // Việc gì làm được ngay trong trang thì khu thực hiện nằm ngay dưới hướng dẫn. Việc do hệ thống
  // nguồn ghi nhận thì không có khu thực hiện — và người mới không khai thay nó.
  const showEvidence = !done && !guidedLearning && !departmentReview && needsEvidence(item);

  return (
    <div className="task-workflow">
      <Link className="back-link" href="/me/checklist">
        <ArrowLeft size={16} aria-hidden="true" />
        Trở về lịch công việc
      </Link>
      <PageHeading
        title={item.title}
        description={`${PHASES[item.phase].title} · ${date ? `Hạn ${formatDate(date)}` : "Chưa ấn định hạn"}${time ? ` · ${time}` : ""}`}
      />
      <TaskSourcePreview item={item} />
      {showEvidence && item.verify_by === "approver" && <p className="inline-notice">
        Phần bạn gửi ở dưới sẽ chờ HR kiểm tra và xác nhận.
      </p>}
      <div className="workflow-layout">
        <section className="panel workflow-main">
          {!done && (
            <div className="workflow-guide">
              <h2>Hướng dẫn thực hiện</h2>
              {guidance.map((block, index) => (
                <p key={index}>{block}</p>
              ))}
              {item.rationale?.reason && (
                <details className="personal-plan-reason">
                  <summary>Vì sao việc này dành cho bạn?</summary>
                  <p>{item.rationale.reason}</p>
                  {item.rationale.cv_quote && <p className="workflow-quote">«{item.rationale.cv_quote}»</p>}
                </details>
              )}
            </div>
          )}

          {showEvidence && (
            <TaskEvidenceForm
              key={item.id}
              item={item}
              onSubmit={(evidence) => submitEvidence(item.id, evidence)}
            />
          )}

          {done ? (
            <div className="workflow-complete" role="status">
              <span>
                <Check size={31} aria-hidden="true" />
              </span>
              <h2>Công việc đã hoàn thành</h2>
              {departmentReview && <DepartmentReviewFeedback item={item} />}
              <p>{item.evidence?.learning_quiz_result?.feedback || item.evidence?.learning_assessment?.feedback || "Lịch và tiến độ của bạn đã được cập nhật."}</p>
              {item.evidence?.learning_quiz_result?.sources?.length ? <small>
                Câu hỏi từ: {item.evidence.learning_quiz_result.sources.map(source => `${source.title} (bản ${source.version})`).join("; ")}
              </small> : null}
              <Link className="button primary" href="/me">
                Xem việc tiếp theo
                <ArrowRight size={16} aria-hidden="true" />
              </Link>
            </div>
          ) : showEvidence ? null : departmentReview ? (
            <DepartmentReviewStep item={item} onSubmitted={reload} />
          ) : guidedLearning ? (
            <LearningQuiz item={item} onEvaluated={reload} />
          ) : (
            <div className="workflow-waiting">
              <ShieldCheck size={22} aria-hidden="true" />
              <h3>Chờ {item.verify_by === "system" ? "hệ thống ghi nhận" : "người phụ trách xác nhận"}</h3>
              <p>
                {item.verify_by === "system"
                  ? "Chưa kết nối hệ thống học tập. Hoàn thành ở hệ thống được giao, rồi nhờ HR kiểm tra và ghi nhận kết quả."
                  : "Buddy theo dõi và nhắc. Người phụ trách sẽ xác nhận sau khi kiểm tra."}
              </p>
              <Badge tone={waiting ? "warning" : "neutral"}>{STATE_LABELS[state]}</Badge>
            </div>
          )}

          {failure && (
            <p role="alert" className="inline-notice warning">
              {failure}
            </p>
          )}
        </section>

        <aside className="workflow-assistant">
          <div className="workflow-buddy">
            <Sprout size={23} aria-hidden="true" />
            <strong>Buddy hướng dẫn bạn</strong>
          </div>
          <p>
            {done
              ? "Bạn đã hoàn thành một bước trong hành trình. Xem lịch để biết việc tiếp theo nhé."
              : guidance[0]}
          </p>
          <div className="workflow-owner">
            <UserRound size={16} aria-hidden="true" />
            <span>
              {departmentReview ? "Người phụ trách khoa" : item.owner_name
                ? `${item.owner_name}${item.owner_title ? ` · ${item.owner_title}` : ""}`
                : "Chưa gán người phụ trách"}
            </span>
          </div>
          <div className="workflow-owner">
            <Clock3 size={16} aria-hidden="true" />
            <span>
              {date ? formatDate(date) : "Chưa ấn định hạn"}
              {time ? ` · ${time}` : " · Không ấn định giờ"}
            </span>
          </div>
          <Link className="text-link" href="/me/contacts">
            Liên hệ người phụ trách
            <ArrowRight size={14} aria-hidden="true" />
          </Link>
          <small className="workflow-demo-note">
            Khi lịch hoặc quy trình thay đổi, xác nhận lại với HR hoặc người phụ trách.
          </small>
        </aside>
      </div>
    </div>
  );
}
