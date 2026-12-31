/** Types and calls for /hr/intake-batches (PRD M2, UI flow §4.7–4.8). */

import { api } from "./api.ts";

export type Phase = "preboarding" | "day1" | "week1" | "day30" | "day60" | "day90";

/** Attached by the server from the retrieved chunk's metadata; never written by the model. */
/** Căn cứ của chính nghĩa vụ bắt buộc: tài liệu và câu đã kiểm lúc nạp bộ yêu cầu. */
export type RequirementSource = {
  document_id: string;
  title: string | null;
  quote: string | null;
};

export type Citation = {
  document_id: string;
  title: string;
  section: string | null;
  version: string | null;
  effective_from: string | null;
  synthetic: boolean;
  chunk_id: string;
  excerpt?: string;
};

/** Thao tác để đóng mục, do server quyết định (plan_items.action_type) — FE map sang widget. */
export type ActionType = "check" | "form" | "upload" | "evidence" | "system";

export type DraftItem = {
  source_key: string | null;
  origin: "requirement" | "agent" | "hr";
  title: string;
  description: string | null;
  phase: Phase;
  offset_days: number | null;
  deadline_event?: string | null;
  owner_role: string | null;
  verify_by: "self" | "system" | "approver";
  action_type: ActionType;
  required: boolean;
  weight: number;
  topic_key: string | null;
  sort_order: number;
  rationale: {
    reason?: string;
    cv_quote?: string | null;
    mode?: string;
    backfilled?: boolean;
    citation?: Citation;
    requirement_source?: RequirementSource | null;
  } | null;
};

export type Coverage = {
  key: string;
  title: string;
  covered_by: number | null;
  how: "standard" | "prior_cert" | "backfilled" | null;
};

export type IntakeItem = {
  id: string;
  row_number: number | null;
  roster: Record<string, string | null> | null;
  row_errors: Record<string, string>;
  cv_filename: string | null;
  has_photo: boolean;
  photo_source: "cv" | null;
  match_method: string | null;
  flags: string[];
  instruction_acknowledged: boolean;
  blocked: boolean;
  status: "uploaded" | "extracting" | "needs_review" | "created" | "rejected";
  created_employee_id: string | null;
  requirement_set: string | null;
  draft_items: DraftItem[] | null;
  rejected_items: { item: Partial<DraftItem>; reason: string }[];
  coverage: Coverage[];
};

export type IntakeBatch = {
  id: string;
  roster_file: string;
  status: "processing" | "ready" | "committed" | "cancelled";
  created_at: string;
  purge_after: string;
  items: IntakeItem[];
};

export type CommitRow = {
  item_id: string;
  status: "created" | "already_created" | "blocked" | "error";
  employee_id: string | null;
  login_email: string | null;
  initial_password: string | null;
  error: string | null;
  email_status: "sent" | "already_sent" | "not_configured" | "failed" | null;
  email_error: string | null;
};

export const sendWelcomeEmail = (batchId: string, itemId: string) =>
  api<Pick<CommitRow, "email_status" | "email_error" | "initial_password">>(
    `/hr/intake-batches/${batchId}/items/${itemId}/welcome-email`, { method: "POST" },
  );

export type ItemAction =
  | { action: "roster"; roster: Record<string, string> }
  | { action: "draft_items"; draft_items: DraftItem[] }
  | { action: "regenerate" | "requirements_only" | "acknowledge_instruction" | "acknowledge_cv" | "reject" };

export function uploadBatch(roster: File, cvs: File[]) {
  const form = new FormData();
  form.append("roster", roster);
  cvs.forEach((cv) => form.append("cvs", cv));
  return api<{ batch_id: string }>("/hr/intake-batches", { method: "POST", body: form });
}

export const getBatch = (id: string) => api<IntakeBatch>(`/hr/intake-batches/${id}`);

export const patchItem = (batchId: string, itemId: string, action: ItemAction) =>
  api<IntakeBatch>(`/hr/intake-batches/${batchId}/items/${itemId}`, {
    method: "PATCH",
    body: JSON.stringify(action),
  });

export const commitBatch = (id: string) =>
  api<CommitRow[]>(`/hr/intake-batches/${id}/commit`, { method: "POST" });

export const reprocessBatch = (id: string) =>
  api<{ released: number }>(`/hr/intake-batches/${id}/reprocess`, { method: "POST" });

export const FLAG_LABELS: Record<string, string> = {
  missing_decision: "Thiếu quyết định tuyển dụng",
  duplicate: "Trùng email / SĐT trong lô",
  possible_rehire: "Đã có tài khoản trong hệ thống",
  instruction_like_content: "CV có đoạn giống chỉ thị",
  roster_cv_mismatch: "Email / SĐT trong CV khác Excel",
  unknown_manager: "Không tìm thấy quản lý",
  fallback_requirement_set: "Chỉ có bộ yêu cầu chung · chưa có bộ cho khoa/vị trí này",
  no_cv: "Không có CV",
  has_photo: "Đã có ảnh thẻ từ CV",
  no_photo: "Chưa có ảnh thẻ · thêm việc bắt buộc",
  unreadable: "CV không đọc được",
  cv_ocr_used: "Đã đọc CV bằng OCR",
  cv_ocr_low_confidence: "OCR chưa chắc chắn — cần HR kiểm tra",
  cv_ocr_reviewed: "HR đã kiểm tra kết quả OCR",
  cv_blank_page: "Đã bỏ qua trang trắng",
  cv_read_timeout: "Đọc CV quá thời gian — tải lại bản rõ hơn",
  cv_read_failed: "File CV hỏng hoặc bị khóa",
  cv_page_limit: "CV vượt giới hạn số trang",
  cv_image_limit: "Ảnh CV vượt giới hạn kích thước",
  cv_ocr_disabled: "OCR đang tắt",
  cv_ocr_unavailable: "Máy chủ chưa cài OCR",
  cv_ocr_failed: "OCR lỗi — cần kiểm tra máy chủ",
  cv_ocr_unreadable: "OCR chưa đọc đủ chữ — cần bản CV rõ hơn",
  cv_docx_converter_unavailable: "Máy chủ chưa có bộ chuyển DOCX scan",
  not_personalized: "Chưa cá nhân hoá — không có CV hoặc agent lỗi",
  item_rejected: "Có mục bị loại",
  requirement_backfilled: "Đã chèn bù yêu cầu bị bỏ sót",
};

export const PHASE_LABELS: Record<Phase, string> = {
  preboarding: "Trước ngày 1",
  day1: "Ngày 1",
  week1: "Tuần 1",
  day30: "30 ngày",
  day60: "60 ngày",
  day90: "90 ngày",
};

export type SubmitMethod = "photo" | "pdf" | "manual";

export const METHOD_LABELS: Record<SubmitMethod, string> = {
  photo: "Ảnh (JPG/PNG)",
  pdf: "PDF",
  manual: "Điền tay",
};

/** UI cho mỗi action_type: server đã chọn loại thao tác, đây chỉ là phần hiển thị.
 * Gửi minh chứng chỉ chuyển sang chờ xác nhận, điểm trắc nghiệm không thay
 * cho xác nhận thực hành, và minh chứng không được chứa thông tin người bệnh. */
export const ACTION_UI: Record<ActionType, { instruction: string; methods: SubmitMethod[]; note?: string }> = {
  upload: {
    instruction: "Nộp bản gốc chứng chỉ đã có để HR xác minh, thay cho việc học lại.",
    methods: ["photo", "pdf"],
    note: "Chỉ ảnh/bản scan chứng chỉ — không kèm thông tin người bệnh.",
  },
  form: {
    instruction: "Điền phiếu yêu cầu tài khoản: mã nhân viên, vai trò, khoa, quyền cần dùng và lý do.",
    methods: ["manual"],
    note: "Tài khoản chỉ được cấp sau khi người phụ trách phê duyệt.",
  },
  system: {
    instruction: "Hoàn thành trên hệ thống học tập; kết quả do hệ thống ghi nhận, không cần nộp gì.",
    methods: [],
    note: "Ảnh điểm bài trắc nghiệm không thay cho kết quả của hệ thống.",
  },
  evidence: {
    instruction: "Gửi minh chứng, người hướng dẫn xác nhận theo tiêu chí đã duyệt.",
    methods: ["photo", "pdf", "manual"],
    note: "Gửi minh chứng chỉ chuyển mục sang chờ xác nhận, chưa phải hoàn thành.",
  },
  check: {
    instruction: "Người mới thực hiện rồi ghi lại ngay trong trang công việc: làm việc gì, với ai, khi nào.",
    methods: ["manual"],
    note: "Không còn mục nào đóng được chỉ bằng một ô tích. Việc đọc tài liệu và việc học có "
      + "bước riêng (xác nhận đọc đúng bản hiện hành, hoặc bài ôn tập).",
  },
};

export function actionFor(item: Pick<DraftItem, "action_type">) {
  return ACTION_UI[item.action_type] ?? ACTION_UI.check;
}

/** Phiếu cho các mục nhập tay. Danh sách trường cố định theo chủ đề quyền truy cập nên
 * agent không bịa thêm trường và không đòi dữ liệu người bệnh. `from` = cột Excel điền sẵn. */
const FORM_TEMPLATES: Record<string, { label: string; from?: string; by?: string }[]> = {
  "tai-khoan-quyen": [
    { label: "Họ tên", from: "ho_ten" },
    { label: "Mã nhân viên", by: "có sau khi tạo tài khoản" },
    { label: "Vai trò", from: "vi_tri" },
    { label: "Khoa / phòng ban", from: "phong_ban" },
    { label: "Chi nhánh", from: "chi_nhanh" },
    { label: "Quyền cần dùng", by: "người mới chọn" },
    { label: "Lý do", by: "agent soạn nháp, người mới sửa" },
  ],
};

export function formFor(
  item: Pick<DraftItem, "topic_key">,
  roster: Record<string, string | null> | null,
): { label: string; value: string | null; by: string }[] | null {
  const template = item.topic_key ? FORM_TEMPLATES[item.topic_key] : undefined;
  if (!template) return null;
  return template.map(({ label, from, by }) => ({
    label,
    value: (from && roster?.[from]) || null,
    by: from ? "thiếu trong Excel" : (by ?? "người mới điền"),
  }));
}

export const REJECT_LABELS: Record<string, string> = {
  unknown_requirement: "yêu cầu không tồn tại",
  duplicate_coverage: "phủ trùng yêu cầu",
  due_after_requirement: "hạn muộn hơn yêu cầu",
  cert_not_accepted: "yêu cầu không nhận chứng chỉ ngoài",
  quote_missing: "thiếu câu trích",
  quote_not_found: "câu trích không có trong CV",
  duplicate_title: "trùng tiêu đề",
  over_limit: "vượt 25 mục",
  evidence_not_found: "trích tài liệu không có trong bằng chứng",
};
