"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { FileCheck2, RefreshCw, ShieldCheck, Upload } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import type { PlanItem } from "@/lib/plan";
import { emitRobotOcrError, emitRobotTaskCompleted } from "@/lib/robot-events";
import "./credentials.css";


type Fields = Record<string, string | null>;
type Source = { id: string; name: string; mode: string; enabled: boolean; coverage: string; url: string | null };
type Entry = { id: string; employee_id: string; full_name?: string; document_type: string; is_simulation: boolean; revision: number; state: Record<string, string | null>; checklist_item_id: string | null };
type ChecklistEvidence = { file_id: string; filename: string; item_id: string; document_id: string | null; employee_id: string; full_name: string; item_title: string; status: string; created_at: string };
type CredentialFile = { id: string; kind: string; available: boolean; sha256: string; metadata: { flags: string[] }; created_at: string };
type ComparisonField = { field: string; values: { document: string | null; issuer_source: string | null; employee: string | null }; pairs: Record<string, string> };
type Payload = {
  fields?: Fields | ComparisonField[]; draft_fields?: Record<string, { value: string | null; candidates: { value: string; ocr_confidence: number | null; page: number; line_id?: string }[]; validation_warnings?: string[] }>;
  file_ids?: string[]; technical_status?: string; error_code?: string; outcome?: string; mode?: string;
  source?: Source; recorded_by?: string; observed_at?: string; source_updated_at?: string | null; evidence_ids?: string[];
  matched_source_id?: string; sources_checked?: { source_id: string; outcome: string; technical_status: string }[];
  overall?: string; license_status?: string; decision?: string; reason?: string; method?: string;
  identity_assessment?: string; routing?: string; source_recommendation?: { source_id: string; reason: string };
  lines?: { text: string; page: number; confidence: number }[];
  llm?: { technical_status: string; error_code: string | null; model?: string; provider_host?: string; redacted_lines?: number };
};
type RecordRow = { id: string; kind: string; payload: Payload; created_at: string; created_by: string; actor_name: string; actor_role: string; is_current: boolean };
type EmployeeProfile = { id: string; full_name: string; date_of_birth: string | null; identity_document_type: string | null; identity_document_number: string | null; identity_document_issued_on: string | null; identity_document_issuer: string | null; position: string; department: string; profile_version: number; provenance: string };
type Detail = Entry & { records: RecordRow[]; files: CredentialFile[]; employee_profile: EmployeeProfile };
type CredentialTask = { itemId: string; documentType: "HMU_UNIVERSITY_DIPLOMA" | "KCB_PRACTICE_LICENSE" | "LEGACY_KCB_CERTIFICATE" };

const FIELD_LABELS: Record<string, string> = {
  license_number: "Số giấy phép / chứng chỉ", diploma_number: "Số hiệu văn bằng", issuer: "Cơ quan cấp (đúng tên trên giấy)", full_name: "Họ và tên",
  date_of_birth: "Ngày sinh", issued_on: "Ngày cấp", expires_on: "Ngày hết hạn",
  identity_document_type: "Loại giấy tờ định danh", identity_document_number: "Số CMND/CCCD",
  identity_document_issued_on: "Ngày cấp CMND/CCCD", identity_document_issuer: "Nơi cấp CMND/CCCD",
  professional_title: "Chức danh chuyên môn", practice_scope: "Phạm vi hành nghề",
};
const LABELS: Record<string, string> = {
  EXACT_MATCH: "Khớp nguyên văn", NORMALIZED_MATCH: "Khớp sau chuẩn hóa", POSSIBLE_MATCH: "Gần giống · cần kiểm tra",
  CONFLICT: "Có sai lệch", MISSING: "Thiếu dữ liệu", FOUND: "Tìm thấy bản ghi", NOT_FOUND: "Không tìm thấy",
  AMBIGUOUS: "Nhiều kết quả", UNAVAILABLE: "Nguồn không truy cập được", PENDING_MANUAL: "Chờ HR ghi nhận",
  ACTIVE: "Nguồn ghi còn hiệu lực", SUSPENDED: "Đình chỉ", REVOKED: "Thu hồi", EXPIRED: "Nguồn ghi hết hạn", UNKNOWN: "Chưa rõ hiệu lực",
  NO_CONFLICT_IN_AVAILABLE_FIELDS: "Chưa thấy sai lệch trong các trường có dữ liệu", INSUFFICIENT_DATA: "Chưa đủ dữ liệu",
  SAME_PERSON_SUPPORTED: "Ba nguồn hỗ trợ cùng một người", IDENTITY_CONFLICT: "Mâu thuẫn danh tính",
  INSUFFICIENT_IDENTITY_DATA: "Chưa đủ dữ liệu nối danh tính", READY_FOR_PROFESSIONAL_REVIEW: "Sẵn sàng chuyển phụ trách chuyên môn",
  ESCALATE_TO_APPROVER: "Chuyển người có thẩm quyền xác minh",
  ACCEPT_DOCUMENT: "Đã xác minh", REQUEST_MORE_INFO: "Yêu cầu bổ sung", ESCALATE: "Chuyển xác minh", REJECT_DOCUMENT: "Không chấp thuận",
  OCR_NOT_CONFIGURED: "OCR chưa được cấu hình. Có thể nhập lại thông tin từ ảnh và ghi rõ nhập thủ công.",
  OCR_ENGINE_FAILED: "OCR không chạy được. Kiểm tra môi trường OCR hoặc nhập thủ công.",
  OCR_TIMEOUT: "OCR quá thời gian xử lý. Thử ảnh nhỏ hơn hoặc nhập thủ công.", OCR_BUSY: "OCR đang bận. Thử lại sau.",
  OCR_FIELDS_MISSING: "Nguồn cấp chưa thể tra tự động từ các trường OCR; cần kiểm tra thông tin trên ảnh.",
  LOW_RESOLUTION: "Ảnh độ phân giải thấp", POSSIBLY_BLURRY: "Ảnh có thể bị mờ", CHECK_ALL_CORNERS_AND_PAGES: "Kiểm tra đủ góc và trang/mặt",
  VERSION: "Nộp phiên bản ảnh", OCR: "Đọc OCR", EXTRACTION: "Xác nhận thông tin", LOOKUP: "Tra cứu", COMPARISON: "Đối chiếu", DECISION: "Quyết định chuyên môn",
};
const label = (value?: string) => value ? LABELS[value] ?? value : "Chưa thực hiện";
const current = (detail: Detail, kind: string) => detail.records.find(r => r.kind === kind && r.is_current);
const fieldsOf = (record?: RecordRow): Fields => record?.payload.fields && !Array.isArray(record.payload.fields) ? record.payload.fields : {};
const fileUrl = (doc: string, file: string) => `/api/v1/credentials/documents/${doc}/files/${file}`;

function FieldInputs({ values, setValues, documentType }: { values: Fields; setValues: (values: Fields) => void; documentType: string }) {
  return <div className="credential-fields">{Object.entries(FIELD_LABELS).filter(([key]) =>
    key !== (documentType === "HMU_UNIVERSITY_DIPLOMA" ? "license_number" : "diploma_number")
  ).map(([key, title]) => <label key={key}>
    <span>{title}</span>
    {key === "identity_document_type" ? <select value={values[key] ?? ""} onChange={e => setValues({ ...values, [key]: e.target.value || null })}>
      <option value="">Không có / chưa đọc được</option><option value="CMND">CMND</option><option value="CCCD">CCCD</option>
    </select> : key === "practice_scope" ? <textarea value={values[key] ?? ""} maxLength={3000} onChange={e => setValues({ ...values, [key]: e.target.value || null })} /> :
      <input type={key.includes("_on") || key === "date_of_birth" ? "date" : "text"} value={values[key] ?? ""}
        maxLength={key === "license_number" || key === "diploma_number" ? 100 : 200} onChange={e => setValues({ ...values, [key]: e.target.value || null })} />}
  </label>)}</div>;
}

type Write = (suffix: string, body: object | FormData) => Promise<void>;

function ExtractionForm({ detail, write, busy }: { detail: Detail; write: Write; busy: boolean }) {
  const extraction = current(detail, "EXTRACTION");
  const ocr = current(detail, "OCR");
  const draft = Object.fromEntries(Object.entries(ocr?.payload.draft_fields ?? {}).map(([k, v]) => [k, v.value]));
  const original = extraction ? fieldsOf(extraction) : draft;
  const [values, setValues] = useState<Fields>(original);
  const [reason, setReason] = useState("");
  const [complete, setComplete] = useState(false);
  const changed = Object.keys(FIELD_LABELS).some(key => (values[key] ?? "") !== (original[key] ?? ""));
  async function submit(event: FormEvent) {
    event.preventDefault();
    await write("extractions", {
      fields: values,
      pages_complete: complete,
      reason: reason.trim() || "Đã đối chiếu các trường OCR với ảnh, không cần sửa.",
    });
  }
  return <section className="credential-panel"><h2>2. Xác nhận thông tin từ ảnh</h2>
    <p>OCR điền gợi ý vào biểu mẫu này. Kiểm tra từng trường với ảnh, sửa chỗ đọc sai rồi lưu bản xác nhận để HR có thể chọn nguồn tra cứu. Để trống trường không đọc được; số quyết định và mã hồ sơ không phải số giấy phép.</p>
    {ocr && <p role="status" className={ocr.payload.error_code ? "credential-alert" : "credential-note"}>
      {ocr.payload.error_code ? label(ocr.payload.error_code) : "OCR đã đọc xong. Kiểm tra từng trường với ảnh trước khi xác nhận."}
    </p>}
    {ocr?.payload.llm && <p role="status" className={ocr.payload.llm.technical_status === "SUCCEEDED" ? "credential-note" : "credential-alert"}>
      {ocr.payload.llm.technical_status === "SUCCEEDED" ? "LLM đã chọn các đoạn OCR làm bằng chứng. Kiểm tra lại với ảnh; chữ sai hoặc thiếu không được tự sửa." : `LLM chưa tạo được kết quả (${ocr.payload.llm.error_code}). Đang hiển thị gợi ý rule để nhập/xác nhận thủ công.`}
      {ocr.payload.llm.model && <> Model: {ocr.payload.llm.model} · {ocr.payload.llm.provider_host}.</>}
    </p>}
    {ocr?.payload.draft_fields && <details><summary>Ứng viên OCR và điểm đọc chữ</summary><ul>
      {Object.entries(ocr.payload.draft_fields).map(([key, field]) => <li key={key}><strong>{FIELD_LABELS[key]}</strong>: {field.candidates.length ? field.candidates.map((c, i) => <span key={i}> {c.value} (trang {c.page}; {c.line_id ? `${c.line_id}; ` : ""}điểm OCR {c.ocr_confidence?.toFixed(2) ?? "không có"}) </span>) : "không đọc được"}
        {!!field.validation_warnings?.length && <p className="credential-alert">Chưa điền giá trị vì bằng chứng không đạt kiểm tra: {field.validation_warnings.join(", ")}</p>}</li>)}
    </ul><p>Điểm đọc chữ không phải mức độ xác thực giấy tờ.</p></details>}
    {ocr?.payload.lines && <details><summary>Toàn bộ chữ OCR để kiểm tra trường chưa nhận diện</summary>{ocr.payload.lines.map((line, i) => <p key={i}>Trang {line.page}: {line.text}</p>)}</details>}
    <form method="post" onSubmit={submit}><fieldset disabled={busy || !detail.state.version_id}>
      <FieldInputs values={values} setValues={setValues} documentType={detail.document_type} />
      <label>{changed ? "Lý do sửa thông tin" : "Ghi chú xác nhận (không bắt buộc)"}<textarea required={changed} minLength={changed ? 3 : undefined} maxLength={1000} value={reason} onChange={e => setReason(e.target.value)} placeholder={changed ? "Nêu trường đã sửa và căn cứ trên ảnh" : "Để trống nếu thông tin OCR đã đúng"} /></label>
      <label className="credential-check"><input type="checkbox" required checked={complete} onChange={e => setComplete(e.target.checked)} />Tôi đã kiểm tra đủ trang/mặt, đối chiếu các trường với ảnh.</label>
      <button type="submit">{changed ? "Lưu thông tin đã sửa" : "Xác nhận thông tin đúng"}</button>
    </fieldset></form>
    {extraction && <p className="credential-note">Bản hiện tại: {extraction.payload.method === "AUTO_OCR" ? "OCR tự động, chờ người kiểm tra" : extraction.payload.method === "MANUAL_TRANSCRIPTION" ? "Nhập thủ công từ ảnh" : "OCR có người xác nhận"} · {new Date(extraction.created_at).toLocaleString("vi-VN")}</p>}
  </section>;
}

function ExtractionSummary({ detail }: { detail: Detail }) {
  const extraction = current(detail, "EXTRACTION");
  const fields = fieldsOf(extraction);
  return <section className="credential-panel"><h2>2. Dữ liệu đã xác nhận từ ảnh</h2>
    {!extraction ? <p>Chưa có bản xác nhận dữ liệu từ ảnh.</p> : <div className="credential-table-wrap"><table><tbody>
      {Object.entries(FIELD_LABELS).map(([key, title]) => <tr key={key}><th>{title}</th><td>{fields[key] ?? "Không có"}</td></tr>)}
    </tbody></table></div>}
  </section>;
}

function ManualForm({ detail, write, busy }: { detail: Detail; write: Write; busy: boolean }) {
  const lookup = current(detail, "LOOKUP")!;
  const [values, setValues] = useState<Fields>({});
  const [outcome, setOutcome] = useState("FOUND");
  const [status, setStatus] = useState("UNKNOWN");
  const [selected, setSelected] = useState<string[]>([]);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    await write("manual-result", { lookup_id: lookup.id, outcome, fields: outcome === "FOUND" ? values : {},
      license_status: outcome === "FOUND" ? status : "UNKNOWN", status_quote: form.get("status_quote") || null,
      source_url: form.get("source_url") || null, reference: form.get("reference"), note: form.get("note"),
      observed_at: new Date(String(form.get("observed_at"))).toISOString(),
      source_updated_at: form.get("source_updated_at") ? new Date(String(form.get("source_updated_at"))).toISOString() : null,
      evidence_ids: selected, permitted_use_confirmed: true });
  }
  return <form method="post" onSubmit={submit}><fieldset disabled={busy}><h3>Thông tin do HR ghi nhận</h3>
    <p>Nhập độc lập từ văn bản xác nhận. Không sao chép các trường OCR sang đây để tạo kết quả khớp.</p>
    <label>Kết quả<select value={outcome} onChange={e => setOutcome(e.target.value)}>{["FOUND", "NOT_FOUND", "AMBIGUOUS", "UNAVAILABLE"].map(v => <option key={v} value={v}>{label(v)}</option>)}</select></label>
    {outcome === "FOUND" && <><FieldInputs values={values} setValues={setValues} documentType={detail.document_type} /><label>Trạng thái do nguồn nêu<select value={status} onChange={e => setStatus(e.target.value)}>{["UNKNOWN", "ACTIVE", "SUSPENDED", "REVOKED", "EXPIRED"].map(v => <option key={v} value={v}>{label(v)}</option>)}</select></label>
      <label>Trích nội dung xác nhận trạng thái<textarea name="status_quote" required={status !== "UNKNOWN"} maxLength={1000} /></label></>}
    <label>Số văn bản / cơ quan xác nhận / tham chiếu<input name="reference" required minLength={3} maxLength={1000} /></label>
    <label>URL nguồn (không bắt buộc; chỉ nguồn trong danh mục)<input name="source_url" type="url" maxLength={1500} /></label>
    <div className="credential-fields"><label>Thời điểm HR quan sát<input name="observed_at" type="datetime-local" required /></label>
      <label>Nguồn ghi cập nhật lúc nào? (để trống nếu không có)<input name="source_updated_at" type="datetime-local" /></label></div>
    <label>Ghi chú, giới hạn của nguồn<textarea name="note" required minLength={3} maxLength={2000} /></label>
    <p>Chọn bằng chứng đã tải lên:</p>
    {detail.files.filter(f => f.kind === "EVIDENCE" && f.available).map((f, i) => <label className="credential-check" key={f.id}>
      <input type="checkbox" checked={selected.includes(f.id)} onChange={e => setSelected(e.target.checked ? [...selected, f.id] : selected.filter(id => id !== f.id))} />
      Bằng chứng {i + 1} · {new Date(f.created_at).toLocaleString("vi-VN")}
    </label>)}
    <label className="credential-check"><input type="checkbox" required />Tôi đã kiểm tra xuất xứ và quyền sử dụng/lưu bằng chứng cho hồ sơ này.</label>
    <button disabled={!selected.length}>Lưu kết quả do HR ghi nhận</button>
  </fieldset></form>;
}

function DecisionForm({ detail, write, busy }: { detail: Detail; write: Write; busy: boolean }) {
  const comparison = current(detail, "COMPARISON");
  const [choice, setChoice] = useState("REQUEST_MORE_INFO");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    await write("decisions", { comparison_id: comparison!.id, decision: choice, reason: form.get("reason"),
      identity_check: form.get("identity_check") || null, scope_review: form.get("scope_review") || null,
      validity_review: form.get("validity_review") || null });
  }
  const acceptable = comparison?.payload.overall === "NO_CONFLICT_IN_AVAILABLE_FIELDS"
    && comparison?.payload.identity_assessment === "SAME_PERSON_SUPPORTED" && !detail.is_simulation;
  return <section className="credential-panel"><h2>5. Người phụ trách chuyên môn xem xét</h2><p>Quyết định phải dựa trên bằng chứng hiện hành, phạm vi hành nghề và văn bản phân quyền của cơ sở. AI và HR không được thực hiện bước này.</p>
    <form method="post" onSubmit={submit}><fieldset disabled={busy || !comparison}><label>Quyết định<select value={choice} onChange={e => setChoice(e.target.value)}>
      {["REQUEST_MORE_INFO", "ESCALATE", "REJECT_DOCUMENT", "ACCEPT_DOCUMENT"].map(v => <option value={v} key={v} disabled={v === "ACCEPT_DOCUMENT" && !acceptable}>{label(v)}</option>)}</select></label>
      <label>Lý do<textarea name="reason" required minLength={3} maxLength={2000} /></label>
      {choice === "ACCEPT_DOCUMENT" && <>
        <label>Căn cứ kiểm tra người nộp là chủ giấy phép<textarea name="identity_check" required maxLength={1500} /></label>
        <label>Người phụ trách chuyên môn và căn cứ đánh giá phạm vi<textarea name="scope_review" required maxLength={1500} /></label>
        <label>Căn cứ kiểm tra hiệu lực, gia hạn/chuyển tiếp nếu có<textarea name="validity_review" required maxLength={1500} /></label>
      </>}
      <button type="submit">Ghi quyết định chuyên môn</button></fieldset></form>
    {!comparison && <p className="credential-note">Cần kết quả đối chiếu hiện hành trước khi quyết định.</p>}
  </section>;
}

function ProfileForm({ detail, save, busy }: { detail: Detail; save: (data: object) => Promise<void>; busy: boolean }) {
  const p = detail.employee_profile;
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    await save({ expected_version: p.profile_version, date_of_birth: form.get("dob") || null,
      identity_document_type: form.get("identity_type") || null,
      identity_document_number: form.get("identity_number") || null,
      identity_document_issued_on: form.get("identity_issued_on") || null,
      identity_document_issuer: form.get("identity_issuer") || null,
      provenance: form.get("provenance"), reason: form.get("reason") });
  }
  return <details className="credential-panel"><summary>Thông tin nhân viên để đối chiếu · phiên bản {p.profile_version}</summary>
    <p>{p.full_name} · {p.position} · {p.department}. Họ tên/vị trí lấy từ hồ sơ tuyển dụng, không do OCR suy đoán.</p>
    <form method="post" onSubmit={submit}><fieldset disabled={busy}><div className="credential-fields">
      <label>Ngày sinh trong hồ sơ nhân viên<input name="dob" type="date" defaultValue={p.date_of_birth ?? ""} /></label>
      <label>Loại giấy tờ định danh<select name="identity_type" defaultValue={p.identity_document_type ?? ""}><option value="">Chưa có</option><option value="CMND">CMND</option><option value="CCCD">CCCD</option></select></label>
      <label>Số CMND/CCCD<input name="identity_number" inputMode="numeric" pattern="[0-9]{9,12}" minLength={9} maxLength={12} defaultValue={p.identity_document_number ?? ""} /></label>
      <label>Ngày cấp CMND/CCCD<input name="identity_issued_on" type="date" defaultValue={p.identity_document_issued_on ?? ""} /></label>
      <label>Nơi cấp CMND/CCCD<input name="identity_issuer" maxLength={250} defaultValue={p.identity_document_issuer ?? ""} /></label>
    </div>
      <label>Nguồn thông tin<select name="provenance" defaultValue={p.provenance}><option value="SELF_DECLARED">Tự khai</option><option value="HR_CHECKED">HR đã đối chiếu</option></select></label>
      <label>Căn cứ / lý do cập nhật<textarea name="reason" required minLength={3} maxLength={1000} /></label>
      <button>Cập nhật hồ sơ nhân viên</button><p>Thay đổi sẽ làm kết quả đối chiếu cũ hết khả năng áp dụng.</p></fieldset></form>
  </details>;
}

export function CredentialWorkspace({ role, task }: { role: "employee" | "hr" | "approver"; task?: CredentialTask }) {
  const checklist = useApi<PlanItem[]>(role === "employee" ? "/me/checklist" : "");
  const taskItemId = task?.itemId;
  const [simulation, setSimulation] = useState(false);
  const router = useRouter();
  const [entries, setEntries] = useState<Entry[]>([]);
  const [checklistEvidence, setChecklistEvidence] = useState<ChecklistEvidence[]>([]);
  const [sources, setSources] = useState<Source[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(true);
  const [actorEmail, setActorEmail] = useState("");
  const [llmEnabled, setLlmEnabled] = useState(false);
  const requestKeys = useRef(new Map<string, string>());
  const fetchBundle = useCallback(async (id?: string | null) => {
    const session = await api<{ email: string; role: string; credential_llm_enabled: boolean }>("/credentials/session");
    if (session.role !== role) {
      window.location.replace(session.role === "approver" ? "/approver/credentials" : session.role === "hr" ? "/hr/credentials" : "/me/checklist");
      throw new Error("Đang chuyển tới trang phù hợp với quyền đăng nhập.");
    }
    const [allDocuments, registry, evidence] = await Promise.all([
      api<Entry[]>("/credentials/documents"),
      api<Source[]>("/credentials/sources"),
      role === "hr" ? api<ChecklistEvidence[]>("/credentials/checklist-evidence") : Promise.resolve([]),
    ]);
    const list = taskItemId ? allDocuments.filter(entry => entry.checklist_item_id === taskItemId) : allDocuments;
    const query = new URLSearchParams(window.location.search);
    const item = query.get("item");
    const documentId = query.get("document");
    const next = (id && list.some(entry => entry.id === id) ? id : null) ?? list.find(entry => entry.id === documentId)?.id
      ?? list.find(entry => entry.checklist_item_id === item)?.id ?? list[0]?.id ?? null;
    const document = next ? await api<Detail>(`/credentials/documents/${next}`) : null;
    return { list, registry, evidence, next, document, email: session.email, llmEnabled: session.credential_llm_enabled };
  }, [role, taskItemId]);
  const load = useCallback(async (id?: string | null) => {
    const data = await fetchBundle(id);
    setEntries(data.list); setSources(data.registry); setChecklistEvidence(data.evidence); setSelected(data.next); setDetail(data.document); setActorEmail(data.email); setLlmEnabled(data.llmEnabled);
  }, [fetchBundle]);
  useEffect(() => {
    let cancelled = false;
    fetchBundle().then(data => {
      if (!cancelled) { setEntries(data.list); setSources(data.registry); setChecklistEvidence(data.evidence); setSelected(data.next); setDetail(data.document); setActorEmail(data.email); setLlmEnabled(data.llmEnabled); }
    }).catch(e => { if (!cancelled) setError(e.message); }).finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [fetchBundle]);
  useEffect(() => {
    if (detail?.state.auto_status !== "PROCESSING") return;
    const timer = window.setInterval(() => { void load(detail.id).catch(() => {}); }, 2500);
    return () => window.clearInterval(timer);
  }, [detail?.id, detail?.state.auto_status, load]);
  const reloadChecklist = checklist.reload;
  useEffect(() => {
    if (role === "employee" && detail?.state.auto_status === "VERIFIED") reloadChecklist();
  }, [role, detail?.id, detail?.state.auto_status, reloadChecklist]);

  async function perform(path: string, body: object | FormData, method = "POST") {
    const signature = `${method}:${path}:${body instanceof FormData ? JSON.stringify([...body.entries()].map(([k, v]) => [k, v instanceof File ? [v.name, v.size, v.lastModified] : v])) : JSON.stringify(body)}`;
    if (!requestKeys.current.has(signature)) requestKeys.current.set(signature, crypto.randomUUID());
    const result = await api<{ id?: string; revision?: number }>(path, { method, headers: { "Idempotency-Key": requestKeys.current.get(signature)! }, body: body instanceof FormData ? body : JSON.stringify(body) });
    requestKeys.current.delete(signature);
    return result;
  }
  async function action(run: () => Promise<void>) {
    if (busy) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await run();
      setNotice("Đã lưu. Kết quả và lịch sử đã được cập nhật.");
      emitRobotTaskCompleted("Cập nhật hồ sơ giấy tờ");
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Không thực hiện được thao tác";
      setError(msg);
      emitRobotOcrError("Ảnh hơi mờ hoặc chưa đúng chuẩn, bạn thử chụp lại góc thẳng và đủ sáng hơn nhé!");
      if (e instanceof ApiError && e.status === 409) await load(selected).catch(() => {});
    } finally {
      setBusy(false);
    }
  }
  const write: Write = async (suffix, body) => action(async () => {
    if (!detail) return;
    if (body instanceof FormData) body.set("expected_revision", String(detail.revision));
    const payload = body instanceof FormData ? body : { ...body, expected_revision: detail.revision };
    await perform(`/credentials/documents/${detail.id}/${suffix}`, payload);
    await load(detail.id);
  });
  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = new FormData(event.currentTarget);
    await action(async () => { const result = await perform("/credentials/documents", { document_type: form.get("type"), is_simulation: form.get("simulation") === "on", checklist_item_id: form.get("item") || null }); await load(result.id); checklist.reload(); });
  }
  async function upload(event: FormEvent<HTMLFormElement>, kind: string) {
    event.preventDefault(); await write(kind, new FormData(event.currentTarget));
  }
  async function uploadTask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!task) return;
    const files = new FormData(event.currentTarget);
    const images = files.getAll("files").filter((file): file is File => file instanceof File);
    if (images.length < 1 || images.length > 4 || images.some(file => !["image/png", "image/jpeg"].includes(file.type) || file.size > 5 * 1024 * 1024)) {
      setError("Chọn từ 1 đến 4 ảnh PNG/JPEG, tối đa 5 MB mỗi ảnh.");
      emitRobotOcrError("Ảnh chưa đúng định dạng. Hãy chọn từ 1 đến 4 ảnh PNG/JPEG dưới 5 MB nhé!");
      return;
    }

    await action(async () => {
      let documentId = detail?.id;
      let revision = detail?.revision ?? 0;
      if (!documentId) {
        const created = await perform("/credentials/documents", {
          document_type: task.documentType, checklist_item_id: task.itemId, is_simulation: false,
        });
        if (!created.id) throw new Error("Máy chủ chưa trả mã hồ sơ giấy tờ.");
        documentId = created.id;
        revision = created.revision ?? 0;
        await load(documentId);
      }
      files.set("expected_revision", String(revision));
      await perform(`/credentials/documents/${documentId}/versions`, files);
      await load(documentId);
    });
  }
  const version = detail && current(detail, "VERSION");
  const extraction = detail && current(detail, "EXTRACTION");
  const lookup = detail && current(detail, "LOOKUP");
  const comparison = detail && current(detail, "COMPARISON");
  const decision = detail && current(detail, "DECISION");

  return <div className={`credential-workspace${task ? " credential-task" : ""}`}>
    {!task && <header className="credential-heading"><div><p className="credential-eyebrow"><ShieldCheck size={16} /> Hồ sơ chuyên môn</p><h1>Xác minh văn bằng và giấy phép</h1>
      <p>Ảnh được OCR và đối chiếu với nguồn cấp tương ứng. Hồ sơ chưa khớp chuyển người phụ trách xác minh.</p></div>
      <button className="credential-secondary" disabled={busy} onClick={() => action(() => load(selected))}><RefreshCw size={16} />Tải lại</button></header>}
    {!task && <p className="credential-note">Kết quả xác minh dựa trên dữ liệu công khai của nguồn cấp và ảnh đã nộp.</p>}
    {!task && actorEmail && <p className="credential-note">Đang đăng nhập: {actorEmail} · {role === "approver" ? "Phụ trách chuyên môn" : role === "hr" ? "HR" : "Nhân viên"} <button className="credential-secondary" disabled={busy} onClick={() => action(async () => { await api("/credentials/logout", { method: "POST" }); setDetail(null); setEntries([]); setActorEmail(""); router.replace("/credentials-login"); })}>Đăng xuất</button></p>}
    {error && <div className="credential-alert" role="alert">{error} <Link href="/credentials-login">Đăng nhập</Link></div>}
    {notice && <p className="credential-success" role="status">{notice}</p>}
    {busy && <p role="status">Đang xử lý, vui lòng chờ…</p>}
    {loading ? <p>Đang tải hồ sơ…</p> : <div className="credential-layout">{!task && <aside>
      <section className="credential-panel"><h2>Hồ sơ OCR và đối chiếu</h2>{entries.length === 0 && <p>Chưa có hồ sơ được nộp qua luồng OCR.</p>}
        <div className="credential-list">{entries.map(entry => <button key={entry.id} disabled={busy} className={selected === entry.id ? "selected" : ""} onClick={() => action(() => load(entry.id))}>
          <FileCheck2 size={18} /><span><strong>{entry.full_name ?? "Giấy tờ của tôi"}</strong><small>{entry.is_simulation ? "MÔ PHỎNG" : entry.document_type === "HMU_UNIVERSITY_DIPLOMA" ? "Bằng Đại học Y Hà Nội" : entry.document_type === "LEGACY_KCB_CERTIFICATE" ? "Chứng chỉ cũ" : "Giấy phép KCB"}</small><small>{entry.state.auto_status === "VERIFIED" ? "Đã tự xác minh" : entry.state.decision_id ? "Đã có quyết định" : entry.state.auto_status === "PROCESSING" ? "Đang OCR và tra cứu" : entry.state.auto_status === "PENDING" ? "Chờ người xác minh" : "Đang xử lý hồ sơ"}</small></span>
        </button>)}</div></section>
      {role === "hr" && checklistEvidence.length > 0 && <section className="credential-panel">
        <h2>Ảnh giấy tờ từ checklist</h2>
        <p>Ảnh nộp qua checklist được quét OCR tại đây. Kết quả OCR cần được kiểm tra trước khi xác nhận giấy tờ.</p>
        <div className="credential-list">{checklistEvidence.map(file => <div className="credential-evidence-row" key={file.file_id}>
          <strong>{file.full_name}</strong><small>{file.item_title}</small>
          <a href={`/api/v1/evidence-files/${file.file_id}`} target="_blank" rel="noreferrer">Mở ảnh: {file.filename}</a>
          {file.document_id
            ? <button className="credential-secondary" disabled={busy} onClick={() => action(() => load(file.document_id))}>Xem kết quả OCR</button>
            : <button className="credential-secondary" disabled={busy} onClick={() => action(async () => {
              const result = await perform(`/credentials/checklist-evidence/${file.item_id}/ocr`, {});
              await load(result.id);
            })}>Quét OCR ảnh đã nộp</button>}
          <Link href={`/hr/employees/${file.employee_id}`}>Mở hồ sơ nhân viên để xác nhận</Link>
        </div>)}</div>
      </section>}
      {role === "employee" && <section className="credential-panel"><h2>Nộp hồ sơ mới</h2><form method="post" onSubmit={create}><fieldset disabled={busy}>
        <label>Loại giấy<select name="type" defaultValue={typeof window !== "undefined" && new URLSearchParams(window.location.search).get("type") === "LEGACY_KCB_CERTIFICATE" ? "LEGACY_KCB_CERTIFICATE" : "HMU_UNIVERSITY_DIPLOMA"}><option value="HMU_UNIVERSITY_DIPLOMA">Bằng đại học — Đại học Y Hà Nội</option><option value="KCB_PRACTICE_LICENSE">Giấy phép hành nghề — Sở Y tế Hà Nội</option><option value="LEGACY_KCB_CERTIFICATE">Chứng chỉ hành nghề KCB cũ</option></select></label>
        <label>Công việc cần hoàn tất<select name="item" disabled={simulation} key={checklist.data ? "loaded" : "loading"} defaultValue={typeof window === "undefined" ? "" : new URLSearchParams(window.location.search).get("item") ?? ""}>
          <option value="">Tạo công việc đối chiếu riêng</option>
          {checklist.data?.filter(item => ["upload", "evidence"].includes(item.action_type) && item.verify_by === "approver" && !item.credential_review && !["done", "skipped"].includes(item.status)).map(item => <option key={item.id} value={item.id}>{item.title}</option>)}
        </select></label>
        <label className="credential-check"><input type="checkbox" name="simulation" checked={simulation} onChange={event => setSimulation(event.target.checked)} />Hồ sơ mô phỏng để kiểm thử</label><button>Tạo hồ sơ</button>
      </fieldset></form></section>}
    </aside>}<div className="credential-content">{detail ? <>
      <section className="credential-panel"><h2>{detail.employee_profile.full_name}</h2><p>{detail.employee_profile.position} · {detail.employee_profile.department}</p>
        {detail.is_simulation && <p className="credential-alert">MÔ PHỎNG — không có giá trị xác minh; không hoàn thành checklist thật.</p>}
        {detail.document_type === "LEGACY_KCB_CERTIFICATE" && <p className="credential-note">Chứng chỉ cũ: HR kiểm tra quy định chuyển tiếp, không lấy ngày cấp cộng 5 năm.</p>}
        {detail.state.auto_status === "PROCESSING" && <p className="credential-note" role="status">Đang đọc ảnh và tra cứu nguồn cấp…</p>}
        {detail.state.auto_status === "VERIFIED" && <p className="credential-success" role="status">Đã tự xác minh và hoàn thành checklist.</p>}
        {detail.state.auto_status === "PENDING" && !decision && <p className="credential-alert" role="status">Chờ người xác minh: {label(detail.state.auto_reason ?? undefined)}.</p>}
        {role === "employee" && !detail.is_simulation && !decision && detail.state.version_id && detail.state.auto_status !== "VERIFIED" &&
          <button className="credential-secondary" disabled={busy} onClick={() => write("auto-check", {})}>Chạy lại OCR và tra cứu</button>}
        {decision && <p className="credential-success">{label(decision.payload.decision)} · {decision.payload.reason}</p>}
        <small>{detail.checklist_item_id ? "Đã liên kết nhiệm vụ xác minh chuyên môn trong checklist." : "Chưa gắn checklist thật (mô phỏng hoặc chưa có lộ trình đang chạy)."}</small>
      </section>
      <section className="credential-panel"><h2>1. Ảnh giấy tờ</h2><p>Tải PNG/JPEG, tối đa 4 ảnh, 5 MB/ảnh. Mỗi lần nộp mới cần đủ các trang/mặt theo đúng thứ tự.</p>
        {role === "employee" && <form method="post" onSubmit={task ? uploadTask : e => upload(e, "versions")}><fieldset disabled={busy}><label>Chọn ảnh giấy tờ<input name="files" type="file" accept="image/png,image/jpeg" multiple required /></label><button><Upload size={16} />{task ? "Nộp lại ảnh và quét OCR" : "Nộp phiên bản ảnh mới"}</button></fieldset></form>}
        <div className="credential-images">{version?.payload.file_ids?.map((id, index) => {
          const file = detail.files.find(f => f.id === id);
          return <figure key={id}>{file?.available ? <>
            {/* Authenticated private images must bypass the public Next image optimizer. */}
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={fileUrl(detail.id, id)} alt={`Giấy tờ, trang ${index + 1}`} />
            <a href={fileUrl(detail.id, id)} target="_blank" rel="noreferrer">Mở ảnh trang {index + 1}</a></> : <p>Ảnh đã hết thời hạn lưu.</p>}
            <figcaption>{file?.metadata.flags.map(label).join(" · ")}</figcaption></figure>;
        })}</div>
        {(role === "employee" || role === "hr") && <button className="credential-secondary" disabled={busy || !version} onClick={() => write("ocr", {})}>Quét OCR và điền gợi ý</button>}
        {role === "employee" && llmEnabled && <><p>LLM chỉ nhận text và vị trí chữ OCR để gợi ý trường. Hãy dùng khi đơn vị đã cho phép nhà cung cấp xử lý dữ liệu; kết quả mới sẽ yêu cầu xác nhận và đối chiếu lại.</p>
          <button className="credential-secondary" disabled={busy || current(detail, "OCR")?.payload.technical_status !== "SUCCEEDED"} onClick={() => write("llm-extraction", {})}>Gợi ý trường bằng LLM từ OCR</button></>}
      </section>
      {role === "employee" || role === "hr" ? <ExtractionForm key={`${detail.id}:${detail.state.extraction_id}:${detail.state.ocr_id}:${detail.state.version_id}`} detail={detail} write={write} busy={busy} /> : <ExtractionSummary detail={detail} />}
      {role === "hr" && <ProfileForm key={`${detail.employee_id}:${detail.employee_profile.profile_version}`} detail={detail} busy={busy} save={data => action(async () => { await perform(`/credentials/profile/${detail.employee_id}`, data, "PUT"); await load(detail.id); })} />}
      <section className="credential-panel"><h2>3. Nguồn đối chiếu</h2>
        <p>Hệ thống tự tra cổng HMU hoặc Sở Y tế Hà Nội. Khi thiếu dữ liệu, HR có thể ghi nhận kết quả thủ công kèm bằng chứng.</p>
        {role === "hr" && extraction?.payload.method === "AUTO_OCR" && <p className="credential-alert">Kiểm tra và lưu bản xác nhận thông tin OCR ở bước 2 để chọn nguồn tra cứu.</p>}
        {extraction?.payload.source_recommendation && <p className="credential-note">Nguồn do rule đề xuất theo cơ quan cấp: <strong>{sources.find(source => source.id === extraction.payload.source_recommendation?.source_id)?.name ?? extraction.payload.source_recommendation.source_id}</strong>. Agent không được tự chọn URL khác.</p>}
        {role === "hr" && <div className="credential-sources">{sources.filter(source => detail.is_simulation || ["issuer-confirmation", detail.document_type === "HMU_UNIVERSITY_DIPLOMA" ? "hmu-diploma-manual" : "hanoi-health-manual"].includes(source.id)).map(source => <div key={source.id}><strong>{source.name}</strong><p>{source.coverage}</p>
          <button className="credential-secondary" disabled={busy || !detail.state.extraction_id || extraction?.payload.method === "AUTO_OCR" || !source.enabled || (source.mode === "MOCK" && !detail.is_simulation)} onClick={() => write("lookups", { source_id: source.id })}>{source.mode === "MOCK" ? "Chạy fixture mô phỏng" : source.mode === "EXPERIMENTAL_PUBLIC_LOOKUP" ? "Tra cứu hai cổng" : "Chọn nguồn ghi nhận"}</button></div>)}</div>}
        {lookup && <div className="credential-note"><strong>{lookup.payload.source?.name}</strong><p>{label(lookup.payload.outcome)} · {label(lookup.payload.license_status)}</p>
          <p>{lookup.payload.mode === "MOCK" ? "Kết quả MÔ PHỎNG" : lookup.payload.mode === "AUTOMATED_PUBLIC_LOOKUP" ? "Kết quả máy từ cổng tra cứu công khai" : lookup.payload.mode === "EXPERIMENTAL_PUBLIC_LOOKUP" ? "Kết quả máy từ biểu mẫu website công khai" : "Kết quả do HR ghi nhận"}</p>
          {lookup.payload.matched_source_id && <p>Nguồn khớp: <strong>{lookup.payload.matched_source_id}</strong></p>}
          {lookup.payload.sources_checked && <p>Đã kiểm tra: {lookup.payload.sources_checked.map(item => `${item.source_id}: ${label(item.outcome)}`).join(" · ")}</p>}
          {lookup.payload.observed_at && <p>Quan sát: {new Date(lookup.payload.observed_at).toLocaleString("vi-VN")}</p>}
          <p>Nguồn cập nhật: {lookup.payload.source_updated_at ? new Date(lookup.payload.source_updated_at).toLocaleString("vi-VN") : "không công bố/chưa xác nhận"}</p>
        </div>}
        {role === "hr" && lookup?.payload.mode === "MANUAL_LOOKUP" && <>
          <form method="post" onSubmit={e => upload(e, "evidence")}><fieldset disabled={busy}><label>Ảnh bằng chứng được phép lưu<input name="files" type="file" accept="image/png,image/jpeg" multiple required /></label><button>Tải bằng chứng</button></fieldset></form>
          <ManualForm key={lookup.id} detail={detail} write={write} busy={busy} />
        </>}
        <ul>{detail.files.filter(f => f.kind === "EVIDENCE").map((f, i) => <li key={f.id}>{f.available ? <a href={fileUrl(detail.id, f.id)} target="_blank" rel="noreferrer">Bằng chứng {i + 1}</a> : "Bằng chứng hết hạn lưu"} · SHA-256 <code>{f.sha256.slice(0, 12)}…</code></li>)}</ul>
      </section>
      <section className="credential-panel"><h2>4. Đối chiếu ba nguồn</h2>
        {role === "hr" && lookup && lookup.payload.outcome !== "PENDING_MANUAL" && !comparison && <button disabled={busy} onClick={() => write("comparisons", {})}>Tạo lại kết quả đối chiếu cũ</button>}
        {comparison ? <><p className="credential-note">{label(comparison.payload.overall)} · {label(comparison.payload.identity_assessment)} · {label(comparison.payload.routing)} · {label(comparison.payload.license_status)}</p>
          <div className="credential-table-wrap"><table><thead><tr><th>Trường</th><th>Ảnh đã xác nhận</th><th>Nguồn cấp / xác nhận</th><th>Hồ sơ nhân viên</th><th>Kết quả từng cặp</th></tr></thead>
            <tbody>{Array.isArray(comparison.payload.fields) && comparison.payload.fields.map(field => <tr key={field.field}><th>{FIELD_LABELS[field.field]}</th>
              <td>{field.values.document ?? "Không có"}</td><td>{field.values.issuer_source ?? "Không có"}</td><td>{field.values.employee ?? "Không có"}</td>
              <td>{Object.entries(field.pairs).map(([pair, result]) => <p key={pair} className={result === "CONFLICT" ? "credential-conflict" : ""}>{({ document_source: "Ảnh ↔ nguồn", document_employee: "Ảnh ↔ hồ sơ", source_employee: "Nguồn ↔ hồ sơ" } as Record<string, string>)[pair]}: {label(result)}</p>)}</td>
            </tr>)}</tbody></table></div></> : <div className="credential-note" role="status">
          {detail.state.auto_status === "PROCESSING" ? <p>Đang đọc ảnh và tìm nguồn xác minh. Kết quả sẽ cập nhật sau khi xử lý xong.</p>
            : !extraction || extraction.payload.method === "AUTO_OCR" ? <p>Chưa có thông tin từ ảnh được người phụ trách kiểm tra. Xác nhận các trường OCR ở bước 2 trước khi chuyển hồ sơ.</p>
            : <>
              <strong>{lookup?.payload.outcome === "NOT_FOUND" ? "Không tìm thấy hồ sơ khớp tại nguồn đã tra." : "Chưa tìm thấy kết quả xác minh từ nguồn cấp."}</strong>
              <p>Hồ sơ cần chuyển đến phòng chuyên môn của khoa để người phụ trách xác nhận. HR tiếp nhận và chuẩn bị bằng chứng đối chiếu; công việc vẫn chờ xác nhận.</p>
              {role === "hr" && <p>Ghi nhận kết quả tra cứu hoặc văn bản xác nhận tại bước 3 để người phụ trách chuyên môn xem xét.</p>}
            </>}
        </div>}
      </section>
      {role === "approver" && <DecisionForm key={`${detail.id}:${detail.state.comparison_id}`} detail={detail} write={write} busy={busy} />}
      <section className="credential-panel"><details><summary>Lịch sử xử lý ({detail.records.length} bản ghi)</summary><ol className="credential-history">{detail.records.map(record => <li key={record.id}>
        <strong>{record.kind === "EXTRACTION" && record.payload.method === "AUTO_OCR" ? "Gợi ý thông tin tự động" : label(record.kind)}</strong> · {new Date(record.created_at).toLocaleString("vi-VN")} · {record.is_current ? "Bản đang dùng" : "Bản cũ đã lưu"}
        <small>{record.kind === "OCR" || record.payload.method === "AUTO_OCR" ? "Hệ thống xử lý" : "Người thực hiện"}: {record.actor_name}{record.actor_role === "hr" ? " · HR" : record.actor_role === "employee" ? " · Nhân viên" : ""}</small>{record.payload.reason && <p>{record.payload.reason}</p>}
      </li>)}</ol></details></section>
    </> : task ? <section className="credential-panel"><h2>Nộp ảnh giấy tờ</h2>
      <p>Chọn PNG/JPEG, tối đa 4 ảnh và 5 MB mỗi ảnh. Sau khi nộp, OCR sẽ quét và điền gợi ý để bạn kiểm tra.</p>
      <form method="post" onSubmit={uploadTask}><fieldset disabled={busy}><label>Chọn ảnh giấy tờ<input name="files" type="file" accept="image/png,image/jpeg" multiple required /></label><button><Upload size={16} />Nộp ảnh và quét OCR</button></fieldset></form>
    </section> : <section className="credential-panel"><h2>Chọn một hồ sơ để bắt đầu</h2><p>{role === "approver" ? "Hồ sơ đủ dữ liệu đối chiếu sẽ được chuyển tới người phụ trách chuyên môn." : role === "hr" ? "Nhân viên nộp ảnh từ tài khoản của mình; HR tiếp nhận và chuẩn bị bằng chứng đối chiếu." : "Tạo hồ sơ rồi tải ảnh giấy phép. Bạn có thể xem và sửa thông tin trước khi HR tra cứu."}</p></section>}</div></div>}
  </div>;
}
