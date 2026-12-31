/** Lộ trình onboarding như backend trả về, cùng các phép suy ra mà UI cần.
 *
 * HR (`/hr/employees/{id}`) và nhân viên (`/me/checklist`) đọc cùng một truy vấn
 * (`repositories/onboarding.list_checklist`), nên hai bên dùng chung kiểu ở đây — không có
 * phiên bản camelCase riêng cho FE. Thứ gì server đã suy ra (`overdue`, `action_type`) thì
 * FE không suy lại.
 */

import { daysBetween, dateOf, timeOf, today } from "./dates.ts";
import type { Citation, Phase, RequirementSource } from "./intake.ts";

type DocumentReference = { document_id: string; title: string; version: string };
type QuizReview = { question_index: number; correct: boolean; correct_index: number; explanation: string; source_quote: string; source_document_id: string };

export type PlanEvidence = {
  note?: string;
  review_note?: string;
  files?: { id?: string; name: string; size: number }[];
  submitted_at?: string;
  reading_receipt?: { document_id: string; title: string; version: string; progress: number; acknowledged_at: string };
  learning_quiz?: { id: string; questions: { question: string; choices: string[] }[]; sources: DocumentReference[] };
  learning_quiz_result?: { quiz_id?: string; decision: "passed" | "retry" | "manual_review"; score?: number; total?: number; feedback: string; review?: QuizReview[]; sources?: DocumentReference[]; evaluated_at: string };
  learning_assessment?: { reflection: string; decision: "ready" | "revise" | "insufficient_source"; feedback: string; covered_points: string[]; missing_points: string[]; sources: DocumentReference[]; evaluated_at: string };
  department_review?: { requested_at: string; note: string; decision: "approved" | "needs_changes" | null; feedback_text: string | null; audio_file_id: string | null; reviewed_at: string | null; reviewed_by: string | null; reviewer_name: string | null };
};

export const PHASE_ORDER: Phase[] = ["preboarding", "day1", "week1", "day30", "day60", "day90"];

/** `rationale` là căn cứ agent/bộ yêu cầu để lại lúc sinh lộ trình. */
export type PlanItem = {
  id: string;
  title: string;
  description: string | null;
  phase: Phase;
  status: string;
  due_at: string | null;
  verify_by: "self" | "system" | "approver";
  action_type: string;
  // Khu thực hiện server quyết định: reading | quiz | department_review | form | upload | note | external.
  surface: string;
  // Nhóm việc server quyết định (`plan_guidance.GROUP_LABELS`): vì sao mục nhận cách minh chứng đó.
  group: string;
  origin: "requirement" | "agent" | "hr";
  required: boolean;
  credential_review?: boolean;
  overdue: boolean;
  owner_name: string | null;
  owner_title: string | null;
  rationale: {
    reason?: string;
    portrait_upload?: boolean;
    cv_quote?: string | null;
    citation?: Citation;
    requirement_source?: RequirementSource | null;
    credential_document_type?: "HMU_UNIVERSITY_DIPLOMA" | "KCB_PRACTICE_LICENSE" | "LEGACY_KCB_CERTIFICATE";
  } | null;
  evidence: PlanEvidence | null;
};

export type Profile = {
  id: string;
  full_name: string;
  email: string | null;
  position: string;
  department: string;
  branch: string;
  contract_type: string;
  start_date: string;
  shift: string;
  status: string;
  consent_at?: string | null;
  has_photo: boolean;
  manager_name: string | null;
  mentor_name: string | null;
};

/** Bốn trạng thái người mới cần phân biệt, gộp từ sáu trạng thái của `plan_items.status`.
 *
 * `blocked` nằm cùng nhóm "chờ": với người mới thì cả hai đều là "không phải việc của bạn lúc
 * này". Lý do chặn nằm ở description, không phải ở màu nhãn.
 */
export type ItemState = "done" | "waiting" | "overdue" | "pending";

export function stateOf(item: PlanItem): ItemState {
  if (item.status === "done" || item.status === "skipped") return "done";
  if (item.status === "waiting_approval" || item.status === "blocked") return "waiting";
  return item.overdue ? "overdue" : "pending";
}

export const STATE_LABELS: Record<ItemState, string> = {
  done: "Đã hoàn thành",
  waiting: "Chờ xác nhận",
  overdue: "Cần bổ sung",
  pending: "Cần thực hiện",
};

/** Chặng của hành trình: lời dẫn cố định cho GIAI ĐOẠN, không phải cho người.
 *
 * Phần riêng của từng người nằm ở `item.rationale.reason` do agent sinh, nên đoạn này không
 * nhắc tên, vị trí hay khoa — viết sẵn vào đây là bịa một thứ dữ liệu không có.
 */
export const PHASES: Record<Phase, { title: string; days: string; description: string; reason: string }> = {
  preboarding: {
    title: "Trước ngày đầu",
    days: "Chuẩn bị",
    description: "Hồ sơ đầy đủ, lịch trình rõ ràng trước ngày nhận việc.",
    reason: "Để HR xác nhận thông tin và chuẩn bị những điều bạn cần trước ngày đầu tiên.",
  },
  day1: {
    title: "Ngày đầu tiên",
    days: "Ngày 1",
    description: "Nhận chỗ làm việc, gặp người đồng hành và biết hỏi ai khi cần.",
    reason: "Để ngày đầu không phải tự mò: có người đón, có chỗ ngồi, có việc rõ ràng.",
  },
  week1: {
    title: "Tuần đầu tiên",
    days: "Ngày 2–7",
    description: "Làm quen đội ngũ, công cụ và những quy trình quan trọng.",
    reason: "Để bạn biết nhờ ai hỗ trợ, dùng đúng công cụ và nắm nguyên tắc an toàn trước khi thực hành.",
  },
  day30: {
    title: "Tháng đầu tiên",
    days: "Ngày 8–30",
    description: "Tìm nhịp làm việc và thực hành cùng người hướng dẫn.",
    reason: "Để chuyển kiến thức thành kỹ năng thực tế, có người hướng dẫn góp ý ngay từ đầu.",
  },
  day60: {
    title: "Tự tin hơn",
    days: "Ngày 31–60",
    description: "Củng cố kiến thức, làm việc chủ động và nhận phản hồi.",
    reason: "Để nhận ra phần cần cải thiện và tăng dần mức độ chủ động trong công việc.",
  },
  day90: {
    title: "Sẵn sàng đồng hành",
    days: "Ngày 61–90",
    description: "Nhìn lại hành trình và cùng quản lý xác định bước tiếp theo.",
    reason: "Để bạn và quản lý cùng xem lại kết quả và thống nhất hướng phát triển tiếp theo.",
  },
};

/** Ngày thứ bao nhiêu của hành trình. Trước ngày nhận việc trả số ≤ 0. */
export function dayOfJourney(startDate: string, now = today()) {
  return daysBetween(startDate, now) + 1;
}

/** Chặng hiện tại theo ngày nhận việc, suy ra giống `services/requirement_extract.phase_for`. */
export function currentPhase(startDate: string, now = today()): Phase {
  const offset = daysBetween(startDate, now);
  if (offset < 0) return "preboarding";
  if (offset === 0) return "day1";
  if (offset <= 7) return "week1";
  if (offset <= 30) return "day30";
  if (offset <= 60) return "day60";
  return "day90";
}

/** Các chặng kèm mục của chặng đó, theo đúng thứ tự hành trình. Chặng rỗng vẫn giữ lại để
 * người mới thấy toàn bộ đường đi, không chỉ phần đã có việc. */
export function phaseGroups(items: PlanItem[], startDate: string, now = today()) {
  const active = currentPhase(startDate, now);
  const activeIndex = PHASE_ORDER.indexOf(active);
  return PHASE_ORDER.map((phase, index) => {
    const phaseItems = items.filter((item) => item.phase === phase);
    const allDone = phaseItems.length > 0 && phaseItems.every((item) => stateOf(item) === "done");
    return {
      phase,
      ...PHASES[phase],
      items: phaseItems,
      current: index === activeIndex,
      status: index < activeIndex && allDone ? "done" : index === activeIndex ? "current" : allDone ? "done" : "future",
    };
  });
}

export function progressOf(items: PlanItem[]) {
  return items.length
    ? Math.round((items.filter((item) => stateOf(item) === "done").length / items.length) * 100)
    : 0;
}

/** Việc nên làm tiếp: quá hạn trước, rồi theo hạn gần nhất. Mục đang chờ người khác không tính. */
export function nextItem(items: PlanItem[]) {
  return items
    .filter((item) => ["pending", "overdue"].includes(stateOf(item)))
    .sort(
      (a, b) =>
        Number(stateOf(b) === "overdue") - Number(stateOf(a) === "overdue") ||
        (a.due_at ?? "9999").localeCompare(b.due_at ?? "9999"),
    )[0];
}

/** Mục người mới tự thực hiện rồi ghi lại / nộp minh chứng ngay trong trang công việc.
 * Khớp `EVIDENCE_ACTIONS` ở backend: `check` cũng phải ghi lại đã làm gì, không còn ô tự tích. */
export function needsEvidence(item: PlanItem) {
  return ["upload", "evidence", "check"].includes(item.action_type);
}

/** Tiến độ học tập, do server tính một lần (`services/learning_progress`). FE chỉ hiển thị:
 *  nhân viên và HR phải thấy cùng một con số, nên không có bản tính lại ở đây. */
export type LearningProgress = {
  total: number;
  done: number;
  overdue: number;
  reading_done: number;
  reading_total: number;
  quiz_passed: number;
  quiz_attempted: number;
  quiz_attempts: number;
  correct_answers: number;
  answered_questions: number;
  coverage_percent: number;
  /** null = chưa làm bài nào, nên chưa đo được mức hiểu. */
  accuracy_percent: number | null;
  score: number;
  basis: "full" | "coverage_only" | "no_data";
  level: "ready" | "on_track" | "needs_support" | "no_data";
  reason: string;
  needs_support: { item_id: string; title: string; group: string; reason: string }[];
};

export const LEARNING_LEVELS: Record<LearningProgress["level"], { label: string; tone: "success" | "warning" | "danger" | "neutral" }> = {
  ready: { label: "Sẵn sàng", tone: "success" },
  on_track: { label: "Đang đúng nhịp", tone: "neutral" },
  needs_support: { label: "Cần người kèm", tone: "warning" },
  no_data: { label: "Chưa có việc học", tone: "neutral" },
};

/** Hai nhóm việc mang nội dung phải học, khớp `services/learning_progress.LEARNING_GROUPS`. */
export const LEARNING_GROUPS = ["dao-tao", "kien-thuc-quy-trinh"];

/** Việc học: đào tạo, tập huấn và quy định, quy trình phải nắm. Luồng riêng ở /me/training. */
export function learningItems(items: PlanItem[]) {
  return items.filter((item) => LEARNING_GROUPS.includes(item.group));
}

/** Mục thuộc nhóm "thủ tục": có giấy tờ, phiếu hoặc minh chứng phải nộp.
 *
 * Lọc theo `action_type` một mình thì biên bản đào tạo (`action_type='upload'`) cũng là thủ tục,
 * nên việc học lọt vào trang giấy tờ. Nhóm việc do server quyết định mới là đường biên thật.
 */
export function procedureItems(items: PlanItem[]) {
  return items.filter(
    (item) => ["form", "upload", "evidence"].includes(item.action_type) && !LEARNING_GROUPS.includes(item.group),
  );
}

/** Chữ trên nút mở một mục: tả đúng thao tác ở khu thực hiện server đã chọn (`item.surface`). */
export function actionLabelOf(item: PlanItem): string {
  const state = stateOf(item);
  if (state === "done") return "Xem chi tiết";
  if (state === "waiting") return "Xem trạng thái";
  if (item.surface === "reading") return "Đọc tài liệu";
  if (item.surface === "quiz") return "Làm bài ôn tập";
  if (item.surface === "department_review") return "Gửi người phụ trách";
  if (item.surface === "form") return "Điền phiếu";
  if (item.surface === "external") return "Xem hướng dẫn";
  return needsEvidence(item) ? "Nộp minh chứng" : "Thực hiện";
}

/** Hướng dẫn thực hiện của một mục, tách thành đoạn để hiện nguyên văn ở đầu trang công việc.
 *
 * Server đã sinh sẵn các bước trong `description` (xem `services/plan_guidance.detailed_guidance`),
 * nên FE không dựng lại quy trình: không còn ba bước chung "đọc → làm → ghi nhận" kèm ô tự tích.
 */
export function guidanceFor(item: PlanItem): string[] {
  const text = (item.description || "").trim();
  if (!text) return ["Mục này chưa có hướng dẫn chi tiết. Hỏi người phụ trách hoặc Buddy trước khi làm."];
  return text.split(/\n\s*\n/).map((block) => block.trim()).filter(Boolean);
}

/** Ngày và giờ của một mục, đã đổi về múi giờ vận hành. */
export function scheduleOf(item: PlanItem) {
  return { date: dateOf(item.due_at), time: timeOf(item.due_at) };
}
