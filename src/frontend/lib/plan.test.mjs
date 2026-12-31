/** Phép suy ra của phía nhân viên, chạy trên dữ liệu đúng hình dạng backend trả về.
 *
 * Chạy: npm test (node --experimental-strip-types, không cần framework).
 */

import assert from "node:assert/strict";
import { addDays, dateOf, daysBetween, timeOf, weekDates } from "./dates.ts";
import {
  PHASES,
  currentPhase,
  dayOfJourney,
  needsEvidence,
  nextItem,
  phaseGroups,
  guidanceFor,
  learningItems,
  procedureItems,
  progressOf,
  scheduleOf,
  stateOf,
} from "./plan.ts";
import { parseEvents } from "./chat.ts";
import { errorMessage } from "./api.ts";
import { evidenceFileError, MAX_EVIDENCE_BYTES } from "./task-evidence.ts";
import { actionFor, formFor } from "./intake.ts";
import { evidenceGuidance, isDepartmentReviewTask, isGuidedLearningTask, isReadingTask } from "./task-guidance.ts";

/** Một mục lộ trình như `/me/checklist` trả về. */
function item(overrides = {}) {
  return {
    id: "item-1",
    title: "Khám sức khoẻ",
    description: "Nộp giấy khám tại phòng nhân sự",
    phase: "preboarding",
    status: "pending",
    due_at: "2026-10-01T09:30:00+07:00",
    verify_by: "self",
    action_type: "check",
    surface: "note",
    group: "khac",
    origin: "requirement",
    required: true,
    overdue: false,
    owner_name: null,
    owner_title: null,
    rationale: null,
    evidence: null,
    ...overrides,
  };
}

// --- Trạng thái: sáu giá trị của plan_items.status gộp còn bốn thứ người mới cần phân biệt ---

assert.equal(stateOf(item({ status: "pending" })), "pending");
assert.equal(stateOf(item({ status: "in_progress" })), "pending");
assert.equal(stateOf(item({ status: "done" })), "done");
assert.equal(stateOf(item({ status: "skipped" })), "done", "mục được bỏ qua không còn là việc phải làm");
assert.equal(stateOf(item({ status: "waiting_approval" })), "waiting");
assert.equal(stateOf(item({ status: "blocked" })), "waiting");
// Cờ quá hạn do server tính; mục đã chốt thì server không bật cờ, và FE cũng không tự suy lại.
assert.equal(stateOf(item({ status: "pending", overdue: true })), "overdue");
assert.equal(stateOf(item({ status: "done", overdue: true })), "done");

// --- Việc nào làm được ngay trong trang công việc ---

// Không còn ô tự tích: mục `check` cũng phải ghi lại đã làm gì, nên nó cũng có khu thực hiện.
assert.equal(needsEvidence(item({ action_type: "check" })), true);
assert.equal(needsEvidence(item({ action_type: "evidence" })), true);
assert.equal(needsEvidence(item({ action_type: "upload" })), true);
// Phiếu có biểu mẫu riêng, còn `system` do hệ thống nguồn ghi nhận — người mới không khai thay.
assert.equal(needsEvidence(item({ action_type: "form" })), false);
assert.equal(needsEvidence(item({ action_type: "system" })), false);
// Khu thực hiện do server quyết định và trả về trong `surface` (test ở tests/test_intake/
// test_surface.py). FE chỉ kiểm mình đọc đúng field, không đoán lại từ tiêu đề.
assert.equal(isReadingTask(item({ surface: "reading" })), true);
assert.equal(isReadingTask(item({ surface: "note", title: "Đọc và ký xác nhận nội quy" })), false);
assert.equal(isGuidedLearningTask(item({ surface: "quiz" })), true);
assert.equal(isGuidedLearningTask(item({ surface: "note" })), false);
assert.equal(isDepartmentReviewTask(item({ surface: "department_review" })), true);
assert.equal(isDepartmentReviewTask(item({ surface: "reading" })), false);
assert.equal(evidenceGuidance(item({ title: "Xác nhận phạm vi công việc", action_type: "evidence", description: null })).fileLabel, null);
assert.match(evidenceGuidance(item({ title: "Hoàn thành đào tạo an toàn người bệnh" })).fileLabel, /biên bản/);

// --- Tiến độ và việc tiếp theo ---

assert.equal(progressOf([]), 0);
assert.equal(progressOf([item({ status: "done" }), item({ id: "b" })]), 50);
assert.equal(progressOf([item({ status: "done" }), item({ id: "b", status: "skipped" })]), 100);

const queue = [
  item({ id: "late", due_at: "2026-10-05T00:00:00+07:00", overdue: true }),
  item({ id: "soon", due_at: "2026-10-02T00:00:00+07:00" }),
  item({ id: "later", due_at: "2026-10-09T00:00:00+07:00" }),
  item({ id: "closed", due_at: "2026-09-01T00:00:00+07:00", status: "done" }),
  item({ id: "held", due_at: "2026-09-02T00:00:00+07:00", status: "waiting_approval" }),
];
assert.equal(nextItem(queue).id, "late", "quá hạn ưu tiên trước cả mục có hạn gần hơn");
assert.equal(nextItem(queue.filter((entry) => entry.id !== "late")).id, "soon");
assert.equal(nextItem([item({ status: "done" })]), undefined);
assert.equal(nextItem([item({ status: "waiting_approval" })]), undefined, "đang chờ người khác thì không phải việc của bạn");
// Mục chưa có hạn xếp sau mục đã có hạn, không phải lên đầu.
assert.equal(nextItem([item({ id: "no-due", due_at: null }), item({ id: "dated" })]).id, "dated");

// --- Chặng của hành trình ---

assert.equal(currentPhase("2026-10-01", "2026-09-28"), "preboarding");
assert.equal(currentPhase("2026-10-01", "2026-10-01"), "day1");
assert.equal(currentPhase("2026-10-01", "2026-10-08"), "week1");
assert.equal(currentPhase("2026-10-01", "2026-10-09"), "day30");
assert.equal(currentPhase("2026-10-01", "2026-10-31"), "day30");
assert.equal(currentPhase("2026-10-01", "2026-11-30"), "day60");
assert.equal(currentPhase("2026-10-01", "2026-12-31"), "day90");
assert.equal(dayOfJourney("2026-10-01", "2026-10-01"), 1, "ngày nhận việc là ngày 1");
assert.equal(dayOfJourney("2026-10-01", "2026-09-29"), -1, "trước ngày nhận việc thì không dương");

const groups = phaseGroups(
  [item({ id: "a", phase: "preboarding", status: "done" }), item({ id: "b", phase: "week1" })],
  "2026-10-01",
  "2026-10-03",
);
assert.equal(groups.length, 6, "giữ đủ sáu chặng, kể cả chặng chưa có việc");
assert.deepEqual(
  groups.map((group) => group.phase),
  ["preboarding", "day1", "week1", "day30", "day60", "day90"],
);
assert.equal(groups.find((group) => group.current).phase, "week1");
assert.equal(groups.find((group) => group.phase === "preboarding").status, "done");
assert.equal(groups.find((group) => group.phase === "day1").status, "future", "chặng rỗng đã qua không tính là xong");
assert.equal(groups.find((group) => group.phase === "day90").items.length, 0);
assert.equal(
  groups.reduce((total, group) => total + group.items.length, 0),
  2,
  "mỗi mục thuộc đúng một chặng",
);
// Mỗi chặng đều có lời dẫn; thiếu một chặng là UI hiện undefined.
assert.ok(groups.every((group) => PHASES[group.phase].title && PHASES[group.phase].reason));

// --- Thủ tục: nhóm mục có giấy tờ hoặc minh chứng ---

assert.deepEqual(
  procedureItems([
    item({ id: "form", action_type: "form" }),
    item({ id: "upload", action_type: "upload" }),
    item({ id: "evidence", action_type: "evidence" }),
    item({ id: "check", action_type: "check" }),
    item({ id: "system", action_type: "system" }),
  ]).map((entry) => entry.id),
  ["form", "upload", "evidence"],
);
assert.deepEqual(procedureItems([]), []);

// Hai luồng không được chồng nhau. `action_type` nói "làm bằng cách nào", `group` nói "loại việc
// gì" — lọc thủ tục theo `action_type` một mình thì biên bản tập huấn (phải tải tệp lên) lọt vào
// trang giấy tờ. Đây đúng là mục từng rò: "Hoàn thành tập huấn phòng ngừa nhiễm khuẩn".
const lanes = [
  item({ id: "chung-chi", action_type: "upload", group: "giay-to-hanh-nghe" }),
  item({ id: "bien-ban-tap-huan", action_type: "upload", group: "dao-tao" }),
  item({ id: "doc-quy-trinh", action_type: "check", group: "kien-thuc-quy-trinh", surface: "reading" }),
  item({ id: "phieu-quyen", action_type: "form", group: "tai-khoan-quyen" }),
];
assert.deepEqual(
  procedureItems(lanes).map((entry) => entry.id),
  ["chung-chi", "phieu-quyen"],
  "việc đào tạo không được hiện ở trang thủ tục, dù nó cũng phải tải tệp lên",
);
assert.deepEqual(
  learningItems(lanes).map((entry) => entry.id),
  ["bien-ban-tap-huan", "doc-quy-trinh"],
  "và nó phải hiện ở luồng đào tạo",
);
// Không mục nào thuộc cả hai luồng: giao của hai tập phải rỗng.
const inBoth = procedureItems(lanes).filter((entry) => learningItems(lanes).includes(entry));
assert.deepEqual(inBoth, [], "một mục chỉ thuộc đúng một luồng");

// --- Hướng dẫn hiện nguyên văn ở đầu trang, không dựng lại thành các bước ---

assert.deepEqual(
  guidanceFor(item({ description: "Việc cần làm: X\n\nCách thực hiện:\n1. A\n2. B\n\nHạn: hôm nay" })),
  ["Việc cần làm: X", "Cách thực hiện:\n1. A\n2. B", "Hạn: hôm nay"],
  "mỗi đoạn của hướng dẫn server sinh ra là một đoạn, các bước trong đoạn giữ nguyên dòng",
);
assert.equal(guidanceFor(item({ description: null })).length, 1, "thiếu hướng dẫn vẫn phải ra chữ");

// --- Ngày giờ theo múi giờ vận hành (Asia/Ho_Chi_Minh) ---

assert.equal(addDays("2024-02-28", 1), "2024-02-29");
assert.deepEqual(weekDates("2026-01-01"), [
  "2025-12-29", "2025-12-30", "2025-12-31", "2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04",
]);
assert.equal(daysBetween("2026-10-01", "2026-10-08"), 7);
// 23:30 UTC là 06:30 sáng hôm sau ở Việt Nam: ngày phải đổi theo múi của tổ chức, không theo UTC.
assert.equal(dateOf("2026-09-30T23:30:00Z"), "2026-10-01");
assert.equal(timeOf("2026-09-30T23:30:00Z"), "06:30");
assert.equal(timeOf("2026-09-30T17:00:00Z"), null, "00:00 = chỉ ấn định ngày, chưa ấn định giờ");
assert.equal(dateOf(null), null);
assert.equal(timeOf(null), null);
assert.deepEqual(scheduleOf(item({ due_at: "2026-10-01T09:30:00+07:00" })), { date: "2026-10-01", time: "09:30" });
assert.deepEqual(scheduleOf(item({ due_at: null })), { date: null, time: null });

console.log("Plan checks passed: states, progress, next item, phases, procedures and operational-timezone dates.");

// --- Khung SSE của chat: chunk của fetch cắt ở đâu là chuyện của mạng ---

const whole = parseEvents('event: token\ndata: {"text":"Xin "}\n\nevent: token\ndata: {"text":"chào"}\n\n');
assert.deepEqual(whole.events.map((entry) => entry.data.text), ["Xin ", "chào"]);
assert.equal(whole.rest, "");

// Khung cuối bị đứt giữa thì giữ lại chờ chunk sau, không phát ra nửa câu.
const split = parseEvents('event: token\ndata: {"text":"a"}\n\nevent: token\ndata: {"te');
assert.equal(split.events.length, 1);
assert.equal(split.rest, 'event: token\ndata: {"te');
const joined = parseEvents(split.rest + 'xt":"b"}\n\n');
assert.deepEqual(joined.events.map((entry) => entry.data.text), ["b"]);

// JSON hỏng thì bỏ đúng khung đó, các khung sau vẫn đọc được.
const damaged = parseEvents('event: token\ndata: {broken\n\nevent: complete\ndata: {"response":"ok"}\n\n');
assert.equal(damaged.events.length, 1);
assert.equal(damaged.events[0].event, "complete");
assert.equal(damaged.events[0].data.response, "ok");
// Khung thiếu tên sự kiện hoặc thiếu dữ liệu đều không phát ra.
assert.deepEqual(parseEvents("data: {}\n\n").events, []);
assert.deepEqual(parseEvents("event: token\n\n").events, []);
assert.deepEqual(parseEvents("").events, []);

console.log("Chat stream checks passed: framing, split chunks and damaged frames.");

// --- Minh chứng: kiểm tệp trước khi gửi ---

const photo = new File(["image"], "minh-chung.png", { type: "image/png" });
assert.equal(evidenceFileError([photo]), "");
assert.equal(evidenceFileError([new File(["pdf"], "bao-cao.pdf", { type: "application/pdf" })]), "");
assert.ok(evidenceFileError([]));
assert.ok(evidenceFileError(Array(6).fill(photo)));
assert.ok(evidenceFileError([new File([], "rong.png", { type: "image/png" })]));
assert.ok(evidenceFileError([new File(["html"], "anh.png", { type: "text/html" })]));
assert.ok(evidenceFileError([new File(["text"], "ghi-chu.txt")]));
assert.ok(
  evidenceFileError([new File([new Uint8Array(MAX_EVIDENCE_BYTES + 1)], "qua-lon.jpg", { type: "image/jpeg" })]),
);

console.log("Evidence checks passed: file limits and file types.");

// --- Hợp đồng với luồng nhập lô của HR (không đổi) ---

// `check` không còn là "không nộp gì": người mới ghi lại việc đã làm ngay trong trang.
assert.deepEqual(actionFor({ action_type: "check" }).methods, ["manual"]);
assert.deepEqual(actionFor({ action_type: "evidence" }).methods, ["photo", "pdf", "manual"]);
assert.deepEqual(actionFor({ action_type: "form" }).methods, ["manual"]);
assert.deepEqual(actionFor({ action_type: "system" }).methods, []);
assert.deepEqual(actionFor({ action_type: "upload" }).methods, ["photo", "pdf"]);
// Thao tác lạ rơi về `check`, tức vẫn phải ghi lại — giống mặc định "note" của server.
assert.deepEqual(actionFor({ action_type: undefined }).methods, ["manual"]);

const accessForm = formFor(
  { topic_key: "tai-khoan-quyen" },
  { ho_ten: "Trần Thị B", vi_tri: "Điều dưỡng", phong_ban: "Khoa Nội" },
);
assert.equal(accessForm.length, 7);
assert.equal(accessForm.filter((field) => field.value).length, 3);
assert.deepEqual(accessForm[0], { label: "Họ tên", value: "Trần Thị B", by: "thiếu trong Excel" });
assert.equal(accessForm.find((field) => field.label === "Chi nhánh").value, null);
assert.equal(accessForm.find((field) => field.label === "Lý do").by, "agent soạn nháp, người mới sửa");
assert.equal(formFor({ topic_key: "xac-nhan-dao-tao" }, {}), null);
assert.equal(formFor({ topic_key: null }, null), null);

console.log("Intake contract checks passed: action widgets and manual forms.");

// --- Lỗi máy chủ: người dùng luôn đọc được câu chữ, không bao giờ thấy mã số trần ---
assert.equal(errorMessage(403, "Bạn không có quyền truy cập hồ sơ này"), "Bạn không có quyền truy cập hồ sơ này");
for (const status of [400, 403, 404, 418, 500, 502, 503, 504, 599]) {
  const text = errorMessage(status);
  assert.ok(text.length > 10 && !/\d{3}/.test(text), `${status} → ${text}`);
}
assert.match(errorMessage(504, "  "), /quá lâu/);

console.log("Error message checks passed: server text kept, every status has words.");
