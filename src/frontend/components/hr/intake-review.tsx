"use client";

import { useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import Image from "next/image";
import {
  Camera,
  CircleAlert,
  ClipboardCheck,
  FileText,
  FileUp,
  KeyRound,
  LoaderCircle,
  Lock,
  Mail,
  PenLine,
  Plus,
  RefreshCw,
  Trash2,
  UserPlus,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Modal } from "@/components/ui/modal";
import { ApiError } from "@/lib/api";
import {
  actionFor,
  commitBatch,
  FLAG_LABELS,
  formFor,
  getBatch,
  METHOD_LABELS,
  patchItem,
  sendWelcomeEmail,
  PHASE_LABELS,
  REJECT_LABELS,
  type Citation,
  type RequirementSource,
  type CommitRow,
  type DraftItem,
  type IntakeBatch,
  type IntakeItem,
  type ItemAction,
  type Phase,
} from "@/lib/intake";
import "./intake.css";

type Filter = "all" | "ready" | "attention";
const PHASES = Object.keys(PHASE_LABELS) as Phase[];
const WARNING_FLAGS = new Set(["fallback_requirement_set", "not_personalized", "requirement_backfilled",
  "item_rejected", "roster_cv_mismatch", "unknown_manager", "unreadable"]);
const ROSTER_FIELDS: [string, string][] = [
  ["ho_ten", "Họ tên"], ["email_ca_nhan", "Email cá nhân"], ["vi_tri", "Vị trí"], ["phong_ban", "Phòng ban"],
  ["chi_nhanh", "Chi nhánh"], ["loai_hd", "Loại HĐ"], ["ngay_bat_dau", "Ngày bắt đầu"], ["email_quan_ly", "Email quản lý"],
];
const HOW_LABELS = { standard: null, prior_cert: "↻ nộp bản gốc chứng chỉ", backfilled: "⊕ chèn bù (agent bỏ sót)" };

const processing = (i: IntakeItem) => i.status === "uploaded" || i.status === "extracting";
const ready = (i: IntakeItem) => i.status === "needs_review" && !i.blocked && !!i.draft_items;
const personName = (i: IntakeItem) => i.roster?.ho_ten ?? i.cv_filename ?? "—";

function message(error: unknown) {
  if (error instanceof ApiError && error.status === 401) return "login";
  return error instanceof Error ? error.message : "Có lỗi xảy ra.";
}

function dueDate(start: string | null | undefined, offset: number) {
  if (!start) return `ngày ${offset >= 0 ? "+" : ""}${offset}`;
  const date = new Date(`${start}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + offset);
  return date.toISOString().slice(0, 10).split("-").reverse().slice(0, 2).join("/");
}

export function IntakeReview({ batchId }: { batchId: string }) {
  const [batch, setBatch] = useState<IntakeBatch | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [openId, setOpenId] = useState<string | null>(null);
  const [results, setResults] = useState<CommitRow[] | null>(null);
  const [mailStates, setMailStates] = useState<Record<string, string>>({});
  const [mailingAll, setMailingAll] = useState(false);
  const [mailProgress, setMailProgress] = useState<string | null>(null);
  const [mailSummary, setMailSummary] = useState<{ sent: number; skipped: number; failed: number; total: number } | null>(null);
  const [showFinalReview, setShowFinalReview] = useState(false);
  const [finalReviewed, setFinalReviewed] = useState(false);
  const [busy, setBusy] = useState(false);

  const [version, setVersion] = useState(0);
  const reload = () => setVersion((v) => v + 1);

  useEffect(() => {
    let cancelled = false;
    getBatch(batchId).then(
      (fresh) => {
        if (cancelled) return;
        setBatch(fresh);
        setError(null);
      },
      (caught) => !cancelled && setError(message(caught)),
    );
    return () => {
      cancelled = true;
    };
  }, [batchId, version]);

  const stillProcessing = batch?.items.some(processing) ?? false;
  useEffect(() => {
    if (!stillProcessing) return;
    const timer = window.setTimeout(reload, 2000);
    return () => window.clearTimeout(timer);
  }, [batch, stillProcessing]);

  async function act(itemId: string, action: ItemAction) {
    setBusy(true);
    try {
      setBatch(await patchItem(batchId, itemId, action));
      setError(null);
    } catch (caught) {
      setError(message(caught));
    } finally {
      setBusy(false);
    }
  }

  async function create() {
    setBusy(true);
    try {
      const createdResults = await commitBatch(batchId);
      setResults(createdResults);
      setMailStates((current) => {
        const updated = { ...current };
        for (const row of createdResults) {
          if (row.status !== "created") continue;
          updated[row.item_id] = row.email_status === "sent" || row.email_status === "already_sent"
            ? "Đã gửi email" : row.email_error ?? "Chưa gửi được email";
        }
        return updated;
      });
      reload();
    } catch (caught) {
      setError(message(caught));
    } finally {
      setBusy(false);
    }
  }

  async function sendMail(itemId: string): Promise<"sent" | "already_sent" | "failed"> {
    setMailStates((current) => ({ ...current, [itemId]: "Đang gửi…" }));
    try {
      const result = await sendWelcomeEmail(batchId, itemId);
      setMailStates((current) => ({ ...current, [itemId]:
        result.email_status === "sent" ? "Đã gửi email" : result.email_status === "already_sent"
          ? "Đã gửi email" : result.email_error ?? "Chưa gửi được email" }));
      return result.email_status === "sent" || result.email_status === "already_sent"
        ? result.email_status : "failed";
    } catch (caught) {
      setMailStates((current) => ({ ...current, [itemId]: message(caught) }));
      return "failed";
    }
  }

  async function sendAllMail() {
    const items = batch?.items.filter((item) => item.status === "created") ?? [];
    if (!items.length || mailingAll) return;
    setMailingAll(true);
    setMailSummary(null);
    setMailProgress(`Đang gửi 0/${items.length}…`);
    let next = 0;
    let finished = 0;
    let sent = 0;
    let skipped = 0;
    let failed = 0;
    async function worker() {
      while (next < items.length) {
        const item = items[next++];
        const status = await sendMail(item.id);
        if (status === "sent") sent++;
        else if (status === "already_sent") skipped++;
        else failed++;
        finished++;
        setMailProgress(`Đang gửi ${finished}/${items.length}…`);
      }
    }
    try {
      await Promise.all(Array.from({ length: Math.min(5, items.length) }, worker));
      setMailProgress(null);
      setMailSummary({ sent, skipped, failed, total: items.length });
      setFinalReviewed(false);
      setShowFinalReview(true);
    } finally {
      setMailingAll(false);
    }
  }

  if (error === "login") {
    return (
      <section className="panel intake-empty" role="alert">
        <CircleAlert size={28} aria-hidden="true" />
        <h2>Cần đăng nhập bằng tài khoản HR</h2>
        <p>Phiên đăng nhập chưa có hoặc đã hết hạn.</p>
        <Link className="button primary" href="/login">Đăng nhập</Link>
      </section>
    );
  }
  if (!batch) {
    return (
      <section className="panel intake-empty" role={error ? "alert" : "status"}>
        {error ?? "Đang tải lô…"}
      </section>
    );
  }

  const readyCount = batch.items.filter(ready).length;
  const createdCount = batch.items.filter((item) => item.status === "created").length;
  const attention = batch.items.filter((i) => !ready(i) && !processing(i) && i.status === "needs_review");
  const visible = batch.items.filter(
    (i) => filter === "all" || (filter === "ready" ? ready(i) : attention.includes(i)),
  );
  const done = batch.items.filter((i) => !processing(i)).length;
  const open = batch.items.find((i) => i.id === openId) ?? null;

  return (
    <>
      <section className="panel">
        <div className="panel-heading">
          <div>
            <h2>
              {batch.roster_file} · {batch.items.length} dòng{" "}
              <span className="count-pill">đã xử lý {done}/{batch.items.length}</span>
            </h2>
            <p>
              {stillProcessing
                ? "Agent đang lập lộ trình — dòng nào xong sẽ hiện ngay."
                : "Mở từng dòng để xem lộ trình riêng và các yêu cầu bắt buộc đã được phủ."}
            </p>
          </div>
          <div className="intake-header-actions">
            <button type="button" className="button secondary small" disabled={!createdCount || busy || mailingAll || Object.values(mailStates).includes("Đang gửi…")}
              onClick={() => void sendAllMail()}>
              <Mail size={14} aria-hidden="true" /> Gửi các email còn thiếu
            </button>
            <button type="button" className="button primary" disabled={!readyCount || busy || mailingAll} onClick={create}>
              <UserPlus size={16} aria-hidden="true" />
              Tạo tài khoản cho {readyCount} nhân viên
            </button>
          </div>
        </div>
        <p className="intake-note">Email chào mừng được gửi tự động khi tạo tài khoản. Nút gửi email chỉ gửi cho những người chưa được gửi, tránh gửi trùng.</p>
        {mailProgress && <p className="intake-mail-progress" role="status">{mailProgress}</p>}
        {mailSummary && (
          <div className="intake-mail-summary" role="status" aria-live="polite">
            <strong>Kết quả gửi email chào mừng</strong>
            <div className="intake-mail-counts">
              <span>Đã gửi: <b>{mailSummary.sent + mailSummary.skipped}/{mailSummary.total}</b></span>
              <span>Chưa gửi được: <b>{mailSummary.failed}</b></span>
            </div>
            <p>{mailSummary.failed > 0
              ? "HR kiểm tra lỗi ở cột Email chào mừng và gửi lại từng trường hợp."
              : "Đã gửi email chào mừng cho tất cả nhân viên có tài khoản trong đợt này."}</p>
            <button type="button" className="button secondary small"
              disabled={busy || mailingAll || Object.values(mailStates).includes("Đang gửi…")}
              onClick={() => { setFinalReviewed(false); setShowFinalReview(true); }}>
              Xem lại tổng kết đợt
            </button>
          </div>
        )}
        {error && <p className="inline-notice danger intake-error" role="alert">{error}</p>}
        <div className="tabs intake-tabs" role="tablist">
          {([["all", `Tất cả ${batch.items.length}`], ["ready", `Sẵn sàng ${readyCount}`],
          ["attention", `Cần xử lý ${attention.length}`]] as [Filter, string][]).map(([key, label]) => (
            <button key={key} type="button" role="tab" aria-selected={filter === key}
              className={filter === key ? "active" : ""} onClick={() => setFilter(key)}>
              {label}
            </button>
          ))}
        </div>
        <div className="table-scroll">
          <table className="intake-table">
            <thead>
              <tr><th>Họ tên</th><th>Vị trí · Phòng ban</th><th>Bắt đầu</th><th>Lộ trình</th><th>Email chào mừng</th><th>Cờ</th></tr>
            </thead>
            <tbody>
              {visible.map((item) => (
                <tr key={item.id} className={item.id === openId ? "selected" : ""}
                  onClick={() => setOpenId(item.id === openId ? null : item.id)}>
                  <td>
                    <button type="button" className="row-link">{personName(item)}</button>
                    {item.row_number && <small>dòng {item.row_number}</small>}
                  </td>
                  <td>{item.roster ? `${item.roster.vi_tri ?? "—"} · ${item.roster.phong_ban ?? "—"}` : "—"}</td>
                  <td>{item.roster?.ngay_bat_dau ? dueDate(item.roster.ngay_bat_dau, 0) : "—"}</td>
                  <td><PlanSummary item={item} /></td>
                  <td>
                    {item.status === "created" ? (
                      <div className="intake-mail-cell">
                        <button type="button" className="button secondary small intake-mail-button"
                          aria-label={`Gửi email chào mừng cho ${personName(item)}`}
                          disabled={busy || mailingAll || mailStates[item.id] === "Đang gửi…"}
                          onClick={(event) => { event.stopPropagation(); void sendMail(item.id); }}>
                          <Mail size={14} aria-hidden="true" />
                          {mailStates[item.id] === "Đang gửi…" ? "Đang gửi…" : "Gửi email"}
                        </button>
                        {mailStates[item.id] && <span className="cell-subtitle" role="status">{mailStates[item.id]}</span>}
                      </div>
                    ) : <span className="cell-subtitle">Chờ tạo nhân viên</span>}
                  </td>
                  <td><Flags item={item} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {showFinalReview && mailSummary && (
        <Modal title="Kiểm tra kết quả tạo tài khoản và gửi email"
          className="intake-final-review" onClose={() => setShowFinalReview(false)}>
          <p>Đợt tuyển: <strong>{batch.roster_file}</strong></p>
          <dl className="intake-final-counts">
            <div><dt>Tài khoản đã tạo thành công</dt><dd>{createdCount}/{batch.items.length}</dd></div>
            <div><dt>Email chào mừng đã gửi</dt><dd>{mailSummary.sent + mailSummary.skipped}/{mailSummary.total}</dd></div>
            <div><dt>Email chưa gửi được</dt><dd>{mailSummary.failed}</dd></div>
            <div><dt>Hồ sơ chưa tạo tài khoản</dt><dd>{batch.items.length - createdCount}</dd></div>
          </dl>
          <p className="cell-subtitle">
            {mailSummary.failed > 0 || createdCount < batch.items.length
              ? "Đợt này còn trường hợp chưa hoàn tất. Bạn có thể quay lại danh sách để kiểm tra và xử lý trước khi rời trang."
              : "Đã tạo tài khoản và gửi email chào mừng cho tất cả nhân viên trong đợt này."}
          </p>
          <label className="intake-final-confirm">
            <input type="checkbox" checked={finalReviewed}
              onChange={(event) => setFinalReviewed(event.target.checked)} />
            <span>Tôi đã kiểm tra kết quả tạo tài khoản và gửi email.</span>
          </label>
          <div className="intake-final-actions">
            <button type="button" className="button secondary" onClick={() => setShowFinalReview(false)}>
              Quay lại kiểm tra
            </button>
            {finalReviewed ? (
              <Link href="/hr" className="button primary">Xác nhận · Về tổng quan</Link>
            ) : <button type="button" className="button primary" disabled>Xác nhận · Về tổng quan</button>}
          </div>
        </Modal>
      )}

      {results && <CommitResults results={results} batch={batch} onClose={() => setResults(null)} />}
      {open && <ItemPanel key={`${open.id}:${JSON.stringify(open.draft_items)}`} batchId={batchId} item={open} busy={busy} onAct={(a) => act(open.id, a)} />}
    </>
  );
}

function PlanSummary({ item }: { item: IntakeItem }) {
  if (item.status === "created") return <Badge tone="success">Đã tạo</Badge>;
  if (item.status === "rejected") return <Badge>Đã loại</Badge>;
  if (processing(item)) {
    return (
      <span className="intake-processing">
        <LoaderCircle className="agent-spinner" size={14} aria-hidden="true" />
        {item.status === "uploaded" ? "Chờ xử lý" : "Đang lập lộ trình"}
      </span>
    );
  }
  if (!item.draft_items) return <span className="cell-subtitle">Chưa lập được — thiếu quyết định</span>;
  const covered = item.coverage.filter((c) => c.covered_by !== null).length;
  return (
    <span>
      {item.draft_items.length} mục · {covered}/{item.coverage.length} yêu cầu ✓
    </span>
  );
}

function Flags({ item }: { item: IntakeItem }) {
  return (
    <span className="intake-flags">
      {item.blocked && <Badge tone="danger">Bị chặn</Badge>}
      {item.flags.map((flag) => (
        <Badge key={flag} tone={flag === "has_photo" ? "success" : WARNING_FLAGS.has(flag) || flag === "no_cv" || flag === "no_photo" ? "warning" : "danger"}>
          {FLAG_LABELS[flag] ?? flag}
        </Badge>
      ))}
    </span>
  );
}

function ItemPanel({ batchId, item, busy, onAct }: { batchId: string; item: IntakeItem; busy: boolean; onAct: (a: ItemAction) => void }) {
  const [draft, setDraft] = useState<DraftItem[]>(item.draft_items ?? []);
  const [dirty, setDirty] = useState(false);
  const editable = item.status === "needs_review";
  const start = item.roster?.ngay_bat_dau;

  function change(index: number, patch: Partial<DraftItem>) {
    setDraft((items) => items.map((d, i) => (i === index ? { ...d, ...patch } : d)));
    setDirty(true);
  }

  function remove(index: number) {
    setDraft((items) => items.filter((_, i) => i !== index));
    setDirty(true);
  }

  function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const title = String(data.get("title")).trim();
    if (!title) return;
    const verifyBy = (data.get("verify_by") as DraftItem["verify_by"]) || "self";
    setDraft((items) => [...items, {
      source_key: null, origin: "hr", title, description: String(data.get("description") ?? "").trim() || null,
      phase: data.get("phase") as Phase,
      offset_days: Number(data.get("offset")), owner_role: null, verify_by: verifyBy,
      // Cùng luật với server (`plan_draft.action_type_for`): tự xác nhận thì tích, người duyệt thì nộp minh chứng.
      action_type: verifyBy === "approver" ? "evidence" : verifyBy === "system" ? "system" : "check",
      required: data.get("required") === "on",
      weight: 1, topic_key: null, sort_order: 1000, rationale: { reason: "HR thêm" },
    }]);
    setDirty(true);
    event.currentTarget.reset();
  }

  return (
    <section className="panel intake-panel">
      <div className="panel-heading">
        <div>
          <h2>
            {personName(item)}
            {item.roster && ` · ${item.roster.vi_tri} · ${item.roster.phong_ban}`}
            {start && ` · Bắt đầu ${dueDate(start, 0)}`}
          </h2>
          <p>
            {item.row_number ? `Nguồn: dòng ${item.row_number} Excel` : "CV không có dòng Excel"}
            {item.cv_filename && ` · CV ${item.cv_filename}`}
            {item.match_method && ` (ghép theo ${item.match_method})`}
          </p>
        </div>
        <div className="intake-photo-status">
          {item.has_photo ? <Image unoptimized src={item.status === "created" && item.created_employee_id
            ? `/api/v1/hr/employees/${item.created_employee_id}/photo`
            : `/api/v1/hr/intake-batches/${batchId}/items/${item.id}/photo`}
            alt={`Ảnh thẻ ${personName(item)}`} width={72} height={88} /> : <Camera size={25} aria-hidden="true" />}
          <small>{item.has_photo ? "Đã có ảnh thẻ từ CV" : "Chưa có ảnh · việc bắt buộc trong lộ trình"}</small>
        </div>
      </div>

      {item.flags.includes("cv_ocr_low_confidence") && editable && (
        <p className="inline-notice danger">
          OCR chưa chắc chắn. Đối chiếu thông tin, các câu trích và lộ trình với CV gốc trước khi tạo nhân viên.
          <button type="button" className="button small secondary" disabled={busy}
            onClick={() => onAct({ action: "acknowledge_cv" })}>
            Tôi đã đối chiếu với CV
          </button>
        </p>
      )}

      {item.flags.includes("instruction_like_content") && !item.instruction_acknowledged && editable && (
        <p className="inline-notice danger">
          CV có đoạn văn giống lệnh gửi cho hệ thống. Đoạn này đã bị bỏ qua và không ảnh hưởng tới hồ sơ.
          <button type="button" className="button small secondary" disabled={busy}
            onClick={() => onAct({ action: "acknowledge_instruction" })}>
            Tôi đã xem
          </button>
        </p>
      )}

      {editable && (Object.keys(item.row_errors).length > 0 || !item.draft_items) && (
        <RosterForm item={item} busy={busy} onSave={(roster) => onAct({ action: "roster", roster })} />
      )}

      {item.draft_items && (
        <>
          <h3 className="intake-section">
            Yêu cầu bắt buộc{item.requirement_set && ` — bộ "${item.requirement_set}"`}
            <span className="count-pill">
              {item.coverage.filter((c) => c.covered_by !== null).length}/{item.coverage.length} đã phủ
            </span>
          </h3>
          <ul className="intake-coverage">
            {item.coverage.map((c) => (
              <li key={c.key}>
                <Lock size={13} aria-hidden="true" /> {c.title}
                <span className="cell-subtitle">
                  {c.covered_by !== null ? ` ← mục #${c.covered_by + 1}` : " — chưa phủ"}
                  {c.how === "backfilled" && item.flags.includes("not_personalized")
                    ? " · mục chuẩn (agent không chạy)"
                    : c.how && HOW_LABELS[c.how] && ` · ${HOW_LABELS[c.how]}`}
                </span>
              </li>
            ))}
          </ul>

          <h3 className="intake-section">Lộ trình riêng — {draft.length} mục</h3>
          {PHASES.filter((phase) => draft.some((d) => d.phase === phase)).map((phase) => (
            <div key={phase} className="intake-phase">
              <h4>{PHASE_LABELS[phase]}</h4>
              {draft.map((d, index) => d.phase !== phase ? null : (
                <div key={index} className={`intake-item ${d.origin}`}>
                  <div className="intake-item-head">
                    <span>#{index + 1} {d.origin === "requirement" && <Lock size={13} aria-label="bắt buộc" />}</span>
                    <strong>{d.title}</strong>
                    <span className="cell-subtitle">
                      {d.deadline_event ?? (d.offset_days == null ? "Chưa có hạn" : `hạn ${dueDate(start, d.offset_days)}`)}
                      {d.verify_by !== "self" && ` · xác nhận: ${d.verify_by === "approver" ? "người duyệt" : "hệ thống"}`}
                      {!d.required && " · không bắt buộc"}
                    </span>
                    {editable && (
                      <span className="intake-item-actions">
                        <label>
                          Hạn (ngày)
                          {d.deadline_event ? d.deadline_event : <input type="number" value={d.offset_days ?? 0} min={-60} max={365}
                            onChange={(e) => change(index, { offset_days: Number(e.target.value) })} />}
                        </label>
                        {d.origin !== "requirement" && (
                          <>
                            <label>
                              <input type="checkbox" checked={d.required}
                                onChange={(e) => change(index, { required: e.target.checked })} />
                              Bắt buộc
                            </label>
                            <button type="button" className="icon-button" aria-label={`Xoá mục ${d.title}`}
                              onClick={() => remove(index)}>
                              <Trash2 size={14} aria-hidden="true" />
                            </button>
                          </>
                        )}
                      </span>
                    )}
                  </div>
                  {/* Sửa chữ của mục. Tiêu đề mục phủ yêu cầu bắt buộc là tiêu đề chuẩn của bộ yêu
                      cầu nên chỉ đọc; mô tả thì mọi mục đều sửa được, đó là chỗ HR viết thêm cho
                      trường hợp quy trình chuẩn không nói tới. */}
                  {editable ? (
                    <div className="intake-item-text">
                      <label>
                        Tiêu đề
                        <input value={d.title} maxLength={500} readOnly={d.origin === "requirement"}
                          aria-describedby={d.origin === "requirement" ? `locked-${index}` : undefined}
                          onChange={(e) => change(index, { title: e.target.value })} />
                      </label>
                      {d.origin === "requirement" && (
                        <small id={`locked-${index}`}>Tiêu đề chuẩn của bộ yêu cầu — sửa mô tả và hạn thay vì tiêu đề.</small>
                      )}
                      <label>
                        Mô tả · các bước người mới phải làm
                        <textarea value={d.description ?? ""} rows={4} maxLength={5000}
                          placeholder="Ghi rõ từng bước, mỗi bước một dòng."
                          onChange={(e) => change(index, { description: e.target.value || null })} />
                      </label>
                    </div>
                  ) : (
                    d.description && <p style={{ whiteSpace: "pre-line" }}>{d.description}</p>
                  )}
                  {d.rationale?.citation ? (
                    <CitationLine citation={d.rationale.citation} />
                  ) : (
                    d.rationale?.reason && <p className="intake-reason">{d.rationale.reason}</p>
                  )}
                  {d.rationale?.requirement_source && (
                    <RequirementSourceLine source={d.rationale.requirement_source} />
                  )}
                  {d.rationale?.cv_quote && (
                    <p className="intake-reason">
                      <q>{d.rationale.cv_quote}</q>
                    </p>
                  )}
                  <ActionBlock item={d} roster={item.roster} />
                </div>
              ))}
            </div>
          ))}

          {item.rejected_items.length > 0 && (
            <details className="intake-rejected">
              <summary>⊘ {item.rejected_items.length} mục của agent bị loại</summary>
              <ul>
                {item.rejected_items.map((r, i) => (
                  <li key={i}>
                    {r.item.title ?? "Mục"} — {REJECT_LABELS[r.reason] ?? r.reason}
                  </li>
                ))}
              </ul>
            </details>
          )}

          {editable && (
            <>
              <form method="post" className="intake-add" onSubmit={add}>
                <input name="title" placeholder="Thêm mục…" maxLength={500} aria-label="Tiêu đề mục mới" />
                <select name="phase" defaultValue="week1" aria-label="Giai đoạn">
                  {PHASES.map((p) => <option key={p} value={p}>{PHASE_LABELS[p]}</option>)}
                </select>
                <input name="offset" type="number" defaultValue={7} min={-60} max={365} aria-label="Hạn (ngày so với ngày 1)" />
                <select name="verify_by" defaultValue="self" aria-label="Ai xác nhận">
                  <option value="self">Nhân viên tự xác nhận</option>
                  <option value="approver">Người phụ trách xác nhận</option>
                  <option value="system">Hệ thống xác nhận</option>
                </select>
                <label className="intake-add-required">
                  <input name="required" type="checkbox" />
                  Bắt buộc
                </label>
                <textarea name="description" rows={3} maxLength={5000} aria-label="Mô tả mục mới"
                  placeholder="Mô tả các bước người mới phải làm (không bắt buộc)" />
                <button type="submit" className="button secondary small"><Plus size={14} aria-hidden="true" />Thêm</button>
              </form>
              <div className="form-actions">
                <button type="button" className="button secondary" disabled={busy}
                  onClick={() => onAct({ action: "reject" })}>Loại dòng</button>
                <button type="button" className="button secondary" disabled={busy}
                  onClick={() => onAct({ action: "requirements_only" })}>Chỉ giữ yêu cầu bắt buộc</button>
                <button type="button" className="button secondary" disabled={busy}
                  onClick={() => onAct({ action: "regenerate" })}>
                  <RefreshCw size={14} aria-hidden="true" />Sinh lại
                </button>
                <button type="button" className="button primary" disabled={busy || !dirty}
                  onClick={() => onAct({ action: "draft_items", draft_items: draft })}>Lưu thay đổi</button>
              </div>
            </>
          )}
        </>
      )}
    </section>
  );
}

function RosterForm({ item, busy, onSave }: { item: IntakeItem; busy: boolean; onSave: (r: Record<string, string>) => void }) {
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const roster: Record<string, string> = {};
    ROSTER_FIELDS.forEach(([key]) => {
      const value = String(data.get(key) ?? "").trim();
      if (value) roster[key] = value;
    });
    onSave(roster);
  }
  return (
    <form method="post" className="intake-roster" onSubmit={submit}>
      <p className="inline-notice warning">
        Dòng này thiếu hoặc sai quyết định tuyển dụng. Sửa theo danh sách trúng tuyển — không lấy từ CV.
      </p>
      <div className="form-grid">
        {ROSTER_FIELDS.map(([key, label]) => (
          <label key={key}>
            {label}
            <input name={key} defaultValue={item.roster?.[key] ?? ""} aria-invalid={key in item.row_errors} />
            {item.row_errors[key] && <small className="intake-field-error">{item.row_errors[key]}</small>}
          </label>
        ))}
      </div>
      <div className="form-actions">
        <button type="submit" className="button primary" disabled={busy}>Lưu và lập lộ trình</button>
      </div>
    </form>
  );
}

const METHOD_ICONS = { photo: Camera, pdf: FileUp, manual: PenLine };

/** Thao tác của người mới: cách nộp tuỳ việc — ảnh, PDF, điền tay, hoặc không nộp gì. */
function ActionBlock({
  item,
  roster,
}: {
  item: DraftItem;
  roster: Record<string, string | null> | null;
}) {
  const action = actionFor(item);
  const form = action.methods.includes("manual") ? formFor(item, roster) : null;
  const prefilled = form?.filter((f) => f.value).length ?? 0;
  return (
    <div className="intake-action">
      <span className="intake-action-head">
        <ClipboardCheck size={13} aria-hidden="true" />
        Thao tác của người mới
      </span>
      <p>{action.instruction}</p>
      {action.methods.length > 0 && (
        <span className="intake-methods">
          Cách nộp:
          {action.methods.map((method) => {
            const Icon = METHOD_ICONS[method];
            return (
              <span key={method} className="intake-method">
                <Icon size={12} aria-hidden="true" />
                {METHOD_LABELS[method]}
              </span>
            );
          })}
        </span>
      )}
      {form && (
        <details className="intake-form">
          <summary>
            Xem phiếu — {prefilled}/{form.length} trường điền sẵn từ danh sách trúng tuyển
          </summary>
          <dl>
            {form.map((field) => (
              <div key={field.label}>
                <dt>{field.label}</dt>
                <dd className={field.value ? "filled" : ""}>{field.value ?? field.by}</dd>
              </div>
            ))}
          </dl>
        </details>
      )}
      {action.note && <small>{action.note}</small>}
    </div>
  );
}

function RequirementSourceLine({ source }: { source: RequirementSource }) {
  return (
    <details className="intake-excerpt">
      <summary>
        Bắt buộc theo {source.title || source.document_id}
      </summary>
      {source.quote && <blockquote>{source.quote}</blockquote>}
    </details>
  );
}

function CitationLine({ citation }: { citation: Citation }) {
  const effective = citation.effective_from?.split("-").reverse().join("/");
  return (
    <>
      <p className="intake-citation">
        <FileText size={13} aria-hidden="true" />
        <span>
          {citation.title}
          {citation.section && ` · mục ${citation.section}`}
          {citation.version && ` · v${citation.version}`}
          {effective && ` · hiệu lực ${effective}`}
        </span>
        {citation.synthetic && <Badge tone="warning">Giả lập — không phải quy định thật</Badge>}
      </p>
      {citation.excerpt && (
        <details className="intake-excerpt">
          <summary>Lý do: ({citation.document_id})</summary>
          <blockquote>{citation.excerpt}</blockquote>
        </details>
      )}
    </>
  );
}

function CommitResults({ results, batch, onClose }: { results: CommitRow[]; batch: IntakeBatch; onClose: () => void }) {
  const [rows, setRows] = useState(results);
  const [sending, setSending] = useState<string | null>(null);
  useEffect(() => setRows(results), [results]);
  async function retry(itemId: string) {
    setSending(itemId);
    try {
      const result = await sendWelcomeEmail(batch.id, itemId);
      setRows((current) => current.map((row) => row.item_id === itemId ? { ...row, ...result } : row));
    } catch (error) {
      setRows((current) => current.map((row) => row.item_id === itemId
        ? { ...row, email_status: "failed", email_error: message(error) } : row));
    } finally {
      setSending(null);
    }
  }
  const names = new Map(batch.items.map((i) => [i.id, personName(i)]));
  const created = rows.filter((r) => r.status === "created");
  return (
    <section className="panel intake-results" role="status">
      <div className="panel-heading">
        <div>
          <h2>Đã tạo {created.length} tài khoản</h2>
          <p>
            <KeyRound size={14} aria-hidden="true" /> Mật khẩu ban đầu đã gửi kèm trong email chào mừng.
            {" "}Nhân viên sẽ được yêu cầu đổi mật khẩu khi đăng nhập lần đầu.
          </p>
        </div>
        <button type="button" className="button secondary small" onClick={onClose}>Đóng</button>
      </div>
      <ul>
        {rows.map((r) => (
          <li key={r.item_id}>
            <strong>{names.get(r.item_id)}</strong>{" "}
            {r.status === "created" && <span className="cell-subtitle">{r.login_email ?? "đã có tài khoản"}</span>}
            {r.status === "created" && r.initial_password && <span className="cell-subtitle"> · Mật khẩu: <code>{r.initial_password}</code></span>}
            {r.status === "created" && r.email_status === "sent" && <span className="cell-subtitle"> · Đã gửi email chào mừng kèm mật khẩu</span>}
            {r.status === "created" && r.email_status === "already_sent" && <span className="cell-subtitle"> · Email đã gửi trước đó</span>}
            {r.status === "created" && (r.email_status === "failed" || r.email_status === "not_configured") && <span className="cell-subtitle"> · {r.email_error} <button type="button" className="button secondary small" disabled={sending === r.item_id} onClick={() => retry(r.item_id)}>Gửi lại email</button></span>}
            {r.status === "already_created" && <span className="cell-subtitle">đã tạo trước đó</span>}
            {r.status === "blocked" && <span className="cell-subtitle">còn cờ chặn</span>}
            {r.status === "error" && <span className="intake-field-error">{r.error}</span>}
          </li>
        ))}
      </ul>
    </section>
  );
}
