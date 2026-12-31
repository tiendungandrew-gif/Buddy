"use client";

import { useEffect, useState, type DragEvent, type FormEvent } from "react";
import { BookOpen, Check, ChevronDown, FileText, GripVertical, Quote } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { api, pollJob } from "@/lib/api";
import { PHASE_LABELS, type Phase } from "@/lib/intake";

type Item = {
  key: string;
  title: string;
  description: string | null;
  phase: Phase;
  offset_days: number | null;
  deadline_event: string | null;
  verify_by: "self" | "system" | "approver";
  owner_role: string | null;
  accepts_prior_cert: boolean;
  topic_key: string | null;
  source_document_id: string | null;
  source_document_title: string | null;
  source_quote: string | null;
};
type Proposal = {
  name: string;
  position: string | null;
  department: string | null;
  contract_type: string | null;
  as_of: string;
  documents: { id: string; title: string }[];
  items: Item[];
  rejected: { item: Record<string, unknown>; reason: string }[];
};
type RequirementSet = {
  id: string;
  name: string;
  position: string | null;
  department: string | null;
  contract_type: string | null;
  version: number;
  is_active: boolean;
  items: {
    key: string;
    title: string;
    phase: Phase;
    offset_days: number | null;
    deadline_event: string | null;
    source_document_title: string | null;
    source_document_status: string | null;
  }[];
};

const VERIFY = { self: "Nhân viên tự xác nhận", system: "Hệ thống xác nhận", approver: "Người duyệt xác nhận" };
const fetchSets = () => api<RequirementSet[]>("/hr/requirement-sets");
/** Bộ không giới hạn cột nào là bộ toàn nhân viên; còn lại là bộ riêng, cộng dồn lên bộ đó. */
const isCommon = (set: RequirementSet) => !set.position && !set.department && !set.contract_type;
type Column = "common" | "scoped" | "inactive";

const EXTRACT_TIMEOUT = "Trích xuất quá thời gian chờ. Bản nháp làm xong vẫn được lưu; tải lại trang sau để xem.";
const extractJob = (jobId: string) => `/hr/requirement-sets/refresh-common-draft/${jobId}`;

export function RequirementBuilder() {
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const [kept, setKept] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [sets, setSets] = useState<RequirementSet[] | null>(null);
  const [listError, setListError] = useState("");
  const [movingId, setMovingId] = useState<string | null>(null);
  const [draggedId, setDraggedId] = useState<string | null>(null);
  const [dropTarget, setDropTarget] = useState<Column | null>(null);

  useEffect(() => {
    let mounted = true;
    fetchSets()
      .then((found) => { if (mounted) setSets(found); })
      .catch((error) => { if (mounted) setListError(error instanceof Error ? error.message : "Không tải được danh sách."); });
    return () => { mounted = false; };
  }, []);

  async function refreshSets() {
    try {
      setSets(await fetchSets());
      setListError("");
    } catch (error) {
      setListError(error instanceof Error ? error.message : "Không tải được danh sách.");
    }
  }

  async function moveSet(setId: string, active: boolean) {
    if (movingId || !sets?.some((set) => set.id === setId && set.is_active !== active)) return;
    setMovingId(setId);
    setListError("");
    try {
      const result = await api<{ retired_older_versions: number }>(
        `/hr/requirement-sets/${setId}/active`,
        { method: "PATCH", body: JSON.stringify({ active }) },
      );
      await refreshSets();
      setMessage(active
        ? `Đã áp dụng bộ yêu cầu cho lộ trình mới.${result.retired_older_versions ? ` ${result.retired_older_versions} phiên bản cũ đã ngừng áp dụng.` : ""}`
        : "Đã ngừng áp dụng bộ yêu cầu cho lộ trình mới.");
    } catch (error) {
      setListError(error instanceof Error ? error.message : "Không đổi được trạng thái bộ yêu cầu.");
    } finally {
      setMovingId(null);
    }
  }

  function startDrag(event: DragEvent<HTMLElement>, setId: string) {
    if (movingId) { event.preventDefault(); return; }
    event.dataTransfer.setData("text/plain", setId);
    event.dataTransfer.effectAllowed = "move";
    setDraggedId(setId);
  }

  function dropSet(event: DragEvent<HTMLElement>, column: Column) {
    event.preventDefault();
    const setId = event.dataTransfer.getData("text/plain");
    setDraggedId(null);
    setDropTarget(null);
    if (setId && setId === draggedId) void moveSet(setId, column !== "inactive");
  }

  function showSavedDraft(found: Proposal, notice: string) {
    setProposal(found);
    setKept(new Set());
    setMessage(notice);
  }

  async function extractUploaded() {
    if (busy) return;
    setBusy(true);
    setMessage("AI đang đọc tài liệu. Trang sẽ tự hiện kết quả khi hoàn tất.");
    try {
      const started = await api<{ status: string; job_id: string }>(
        "/hr/requirement-sets/refresh-common-draft", { method: "POST" },
      );
      type Diagnostics = {
        considered: number;
        excluded_by_title: string[]; excluded_by_size: string[]; excluded_by_budget: string[];
      };
      type JobResult = {
        status: string; documents?: number; items?: number;
        reasons?: Record<string, number>; message?: string;
        document_titles?: string[]; diagnostics?: Diagnostics;
      };
      const REASON_LABELS: Record<string, string> = {
        quote_not_found: "câu trích không có nguyên văn trong tài liệu",
        missing_key_or_title: "thiếu mã/tiêu đề",
        prohibition_not_a_task: "là điều cấm, không phải việc hoàn thành được",
        duplicate_key: "trùng mã yêu cầu", duplicate_title: "trùng tiêu đề",
        duplicate_source_quote: "trùng câu trích",
        unknown_verify_by: "không rõ ai xác nhận",
        missing_deadline: "câu trích không nêu thời điểm",
        deadline_event_not_in_quote: "mốc sự kiện không có trong câu trích",
        deadline_not_in_quote: "số ngày không khớp câu trích",
        out_of_range: "hạn/mức ngoài biên cho phép",
        prior_cert_unsupported: "miễn chứng chỉ nhưng câu trích không nói",
        over_limit: "vượt 12 mục của bộ chung",
        unknown_document: "trích tài liệu không có trong nguồn",
      };
      const result = await pollJob<JobResult>(extractJob(started.job_id), EXTRACT_TIMEOUT);
      if (result.status === "no_documents") {
        setProposal(null);
        const d = result.diagnostics;
        const notes: string[] = [];
        const names = (list: string[]) => list.slice(0, 5).join("; ") + (list.length > 5 ? ` (và ${list.length - 5} tài liệu khác)` : "");
        if (d) {
          if (d.excluded_by_title.length) notes.push(`${d.excluded_by_title.length} tài liệu bị loại do tên chứa "khoa" hoặc thuộc nhóm loại trừ (${names(d.excluded_by_title)}) — đổi tên hoặc dùng trích xuất theo phạm vi.`);
          if (d.excluded_by_size.length) notes.push(`${d.excluded_by_size.length} tài liệu dài quá 40.000 ký tự (${names(d.excluded_by_size)}) — tách thành nhiều tài liệu nhỏ hơn rồi nhập lại.`);
          if (d.excluded_by_budget.length) notes.push(`${d.excluded_by_budget.length} tài liệu vượt ngân sách đọc (${names(d.excluded_by_budget)}) — hệ thống ưu tiên tài liệu khớp tên nhất, phần còn lại chờ đợt sau.`);
        }
        setMessage(
          `Kho có ${d?.considered ?? 0} tài liệu đã phát hành, nhưng không tài liệu nào lọt qua bộ lọc trích xuất chung.` +
          (notes.length ? ` ${notes.join(" ")}` : " Hãy tải quy định lên ở Kho tri thức và phát hành trước đã."),
        );
        return;
      }
      if (result.status !== "draft_saved") {
        setProposal(null);
        const reasons = Object.entries(result.reasons ?? {}).map(([reason, count]) => `${REASON_LABELS[reason] ?? reason}: ${count}`).join(", ");
        const titles = result.document_titles?.length ? ` (${result.document_titles.join("; ")})` : "";
        setMessage(`AI đã đọc ${result.documents ?? 0} tài liệu${titles} nhưng chưa tìm được việc bắt buộc chung có đủ căn cứ.${reasons ? ` Các lý do bị loại: ${reasons}.` : ""}`);
        return;
      }
      const found = await api<Proposal>("/hr/requirement-sets/latest-draft");
      showSavedDraft(found, `AI đã lưu ${result.items} đề xuất từ ${result.documents} tài liệu. Hãy kiểm từng câu trích trước khi duyệt.`);
      await refreshSets();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Không trích xuất được tài liệu.");
    } finally { setBusy(false); }
  }

  async function extractDepartments() {
    if (busy) return;
    setBusy(true);
    setMessage("AI đang tìm tài liệu riêng của từng khoa rồi trích xuất. Có thể mất vài phút.");
    try {
      const started = await api<{ job_id: string }>("/hr/requirement-sets/refresh-department-drafts", { method: "POST" });
      type Found = { department: string; position: string | null; items: number; document_titles: string[] };
      const result = await pollJob<{ status: string; documents: number; sets: Found[] }>(
        extractJob(started.job_id), EXTRACT_TIMEOUT,
      );
      const label = (found: Found) => [found.department, found.position].filter(Boolean).join(" · ");
      const saved = result.sets.filter((found) => found.items);
      const empty = result.sets.filter((found) => !found.items);
      if (!saved.length) {
        setMessage(result.sets.length
          ? `Tìm thấy tài liệu riêng của ${empty.map(label).join(", ")} nhưng không có việc bắt buộc nào có đủ căn cứ.`
          : `Đọc ${result.documents} tài liệu nhưng không tài liệu nào ghi rõ áp dụng riêng cho một khoa.`);
        return;
      }
      await refreshSets();
      setMessage(
        `Đã lưu ${saved.length} bản nháp: ${saved.map((found) => `${label(found)} (${found.items} mục)`).join("; ")}.` +
        (empty.length ? ` Chưa tìm được việc bắt buộc có căn cứ cho: ${empty.map(label).join(", ")}.` : "") +
        ' Mở từng bộ ở cột "Chưa áp dụng" để kiểm rồi kéo sang "Theo khoa".',
      );
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Không trích xuất được bộ của các khoa.");
    } finally { setBusy(false); }
  }

  async function loadSavedDraft() {
    if (busy) return;
    setBusy(true);
    setMessage("");
    try {
      const found = await api<Proposal>("/hr/requirement-sets/latest-draft");
      showSavedDraft(found, "Đề xuất AI đã lưu. Chỉ duyệt sau khi tài liệu nguồn được phát hành và bạn đã kiểm từng mục.");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Không tải được đề xuất AI.");
    } finally { setBusy(false); }
  }

  async function extract(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setMessage("");
    setProposal(null);
    try {
      const form = new FormData(event.currentTarget);
      const body = JSON.stringify({
        name: String(form.get("name") ?? "").trim(),
        position: String(form.get("position") ?? "").trim() || null,
        department: String(form.get("department") ?? "").trim() || null,
        contract_type: String(form.get("contract_type") ?? "").trim() || null,
      });
      const found = await api<Proposal>("/hr/requirement-sets/extract", { method: "POST", body });
      setProposal(found);
      setKept(new Set(found.items.map((item) => item.key)));
      if (found.items.length) {
        setMessage(`AI tìm thấy ${found.items.length} yêu cầu cho ${found.position ?? found.department ?? "phạm vi đã chọn"}. Kiểm từng câu trích rồi duyệt để lộ trình sử dụng.`);
      } else {
        setMessage(
          `Đọc ${found.documents.length} tài liệu (${found.documents.map((d) => d.title).join(", ")}) ` +
          "nhưng không có yêu cầu bắt buộc nào. Đây có thể là kết quả đúng: chỉ VIỆC PHẢI LÀM mà mọi " +
          "người trong phạm vi này đều phải hoàn thành, và có thời hạn, mới thành yêu cầu. Quy định về " +
          "điều kiện, quyền lợi hay điều cấm thì không. Nếu bạn chờ có yêu cầu, hãy kiểm phạm vi đã chọn " +
          "và xem tài liệu nêu nghĩa vụ đã phát hành chưa.",
        );
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Không rút trích được.");
    } finally { setBusy(false); }
  }

  async function approve() {
    if (!proposal || busy) return;
    setBusy(true);
    setMessage("");
    try {
      const result = await api<{ version: number; items: number; retired_older_versions: number }>(
        "/hr/requirement-sets",
        {
          method: "POST",
          body: JSON.stringify({
            name: proposal.name, position: proposal.position, department: proposal.department,
            contract_type: proposal.contract_type, as_of: proposal.as_of,
            items: proposal.items.filter((item) => kept.has(item.key)),
          }),
        },
      );
      setProposal(null);
      await refreshSets();
      setMessage(
        `Đã nạp bộ "${proposal.name}" phiên bản ${result.version} với ${result.items} yêu cầu.` +
        (result.retired_older_versions ? ` Thu hồi ${result.retired_older_versions} bản cũ.` : "") +
        " Từ giờ lộ trình sinh cho người thuộc phạm vi này phải phủ đủ các yêu cầu đó.",
      );
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Không nạp được bộ yêu cầu.");
    } finally { setBusy(false); }
  }

  const toggle = (key: string) => setKept((current) => {
    const next = new Set(current);
    if (!next.delete(key)) next.add(key);
    return next;
  });

  return <>
    <section aria-labelledby="requirement-extract-title">
      <div className="panel-heading requirement-section-heading">
        <div>
          <h2 id="requirement-extract-title">AI trích xuất</h2>
          <p>Hai việc: trích một bộ mọi nhân viên phải làm, rồi trích bộ riêng của từng khoa. Bộ riêng cộng thêm vào bộ toàn nhân viên, không thay nó.</p>
        </div>
      </div>
      <div className="requirement-extract">
    <details className="panel requirement-feature" open>
      <summary className="panel-heading requirement-feature-summary">
        <div>
          <h2>1. Bộ cho toàn nhân viên</h2>
          <p>Việc mọi nhân viên mới phải làm, không phụ thuộc khoa hay vị trí.</p>
        </div>
        <ChevronDown size={18} aria-hidden="true" />
      </summary>
      <div className="form-stack requirement-feature-body">
        <button className="button primary full" type="button" disabled={busy} onClick={extractUploaded}>
          <BookOpen size={17} /> {busy ? "AI đang đọc tài liệu, có thể mất vài phút…" : "Trích xuất phần áp dụng cho mọi nhân viên"}
        </button>
        <button className="button full" type="button" disabled={busy} onClick={loadSavedDraft}>
          <FileText size={17} /> Xem đề xuất AI đã lưu
        </button>
      </div>
    </details>

    <details className="panel requirement-feature" id="role-requirements" open>
      <summary className="panel-heading requirement-feature-summary">
        <div>
          <h2>2. Bộ riêng của từng khoa</h2>
          <p>Việc chỉ người thuộc khoa này phải làm thêm. Nhập vị trí nếu muốn hẹp hơn, VD văn bằng, giấy phép của Điều dưỡng.</p>
        </div>
        <ChevronDown size={18} aria-hidden="true" />
      </summary>
      <div className="form-stack requirement-feature-body">
        <button className="button primary full" type="button" disabled={busy} onClick={extractDepartments}>
          <BookOpen size={17} /> {busy ? "AI đang đọc tài liệu, có thể mất vài phút…" : "Trích xuất nhanh tất cả khoa"}
        </button>
        <p className="form-status">AI tìm tài liệu ghi rõ áp dụng riêng cho một khoa, lấy đúng tên khoa trong tài liệu, rồi lưu mỗi khoa một bản nháp. Hoặc nhập một khoa cụ thể bên dưới.</p>
      </div>
      <form method="post" className="form-stack requirement-feature-body" onSubmit={extract}>
        <label>Tên bộ yêu cầu<input name="name" required maxLength={200} placeholder="VD: Khoa Cấp cứu" /></label>
        <div className="form-grid">
          <label>Khoa<input name="department" required maxLength={200} placeholder="VD: Khoa Cấp cứu — khớp cột Phòng ban khi nhập nhân sự" /></label>
          <label>Vị trí<input name="position" maxLength={200} placeholder="Để trống = mọi vị trí trong khoa" /></label>
        </div>
        <label>Loại hợp đồng
          <select name="contract_type" defaultValue="">
            <option value="">Mọi loại hợp đồng</option>
            {["fulltime", "probation", "intern", "parttime", "collaborator"].map((value) =>
              <option key={value} value={value}>{value}</option>)}
          </select>
        </label>
        <button className="button full" type="submit" disabled={busy}>
          <BookOpen size={17} /> {busy ? "Đang đọc tài liệu…" : "Trích xuất một khoa"}
        </button>
      </form>
    </details>
      </div>
    </section>

    {message && <p role="status" className="form-status">{message}</p>}

    {proposal && <details className="panel requirement-feature" open>
      <summary className="panel-heading requirement-feature-summary">
        <div>
          <h2>Đề xuất <span className="count-pill">{kept.size}/{proposal.items.length}</span></h2>
          <p>Đọc từng câu trích. Bỏ chọn mục nào bạn không muốn làm nghĩa vụ bắt buộc.</p>
        </div>
        <ChevronDown size={18} aria-hidden="true" />
      </summary>
      <div className="requirement-feature-body">
        <div className="requirement-proposal-actions">
        <button className="button primary" onClick={approve} disabled={busy || !kept.size}>
          <Check size={17} /> {busy ? "Đang nạp…" : `Duyệt và nạp ${kept.size} yêu cầu`}
        </button>
        </div>

      <p className="inline-notice">
        Đọc từ {proposal.documents.length} tài liệu: {proposal.documents.map((d) => d.title).join(", ")}.
        Lúc nạp, server kiểm lại từng câu trích trên chính các tài liệu này — sửa tay ở trình duyệt không qua được.
      </p>

      {proposal.items.map((item) => <article className={`requirement-card${kept.has(item.key) ? "" : " dropped"}`} key={item.key}>
        <div className="requirement-head">
          <label className="checkbox-field">
            <input type="checkbox" checked={kept.has(item.key)} onChange={() => toggle(item.key)} />
            <strong>{item.title}</strong>
          </label>
          <span className="requirement-meta">
            <Badge tone="neutral">{PHASE_LABELS[item.phase] ?? item.phase}</Badge>
            <Badge tone="neutral">{item.deadline_event ?? `hạn ${item.offset_days! >= 0 ? `+${item.offset_days}` : item.offset_days} ngày`}</Badge>
            <Badge tone="neutral">{VERIFY[item.verify_by]}</Badge>
            {item.accepts_prior_cert && <Badge tone="warning">Nhận chứng chỉ sẵn có</Badge>}
          </span>
        </div>
        {item.description && <p className="requirement-desc">{item.description}</p>}
        {item.source_quote && <blockquote className="requirement-quote">
          <Quote size={14} aria-hidden="true" /> {item.source_quote}
          <cite><FileText size={13} aria-hidden="true" /> {item.source_document_title ?? item.source_document_id}</cite>
        </blockquote>}
      </article>)}

      {proposal.rejected.length > 0 && <details className="intake-excerpt">
        <summary>{proposal.rejected.length} đề xuất bị luật loại trước khi tới đây</summary>
        <ul>{proposal.rejected.map((row, index) =>
          <li key={index}><strong>{String(row.item.title ?? "—")}</strong> — {row.reason}</li>)}</ul>
      </details>}
      </div>
    </details>}

    <section className="requirement-overview" aria-labelledby="requirement-overview-title">
      <div className="panel-heading">
        <div>
          <h2 id="requirement-overview-title">Danh sách bộ yêu cầu</h2>
          <p>Kéo bộ yêu cầu sang cột khác, hoặc dùng nút trong từng bộ. Người thuộc một khoa làm cả bộ toàn nhân viên lẫn bộ của khoa mình; mục trùng chỉ tính một lần.</p>
        </div>
      </div>
      {listError && <p role="alert" className="form-status">{listError}</p>}
      {sets === null ? <p className="form-status">Đang tải danh sách…</p> :
        <div className="requirement-columns">
          {([
            ["common", "Toàn nhân viên", "Đang áp dụng cho mọi nhân viên mới", (set: RequirementSet) => set.is_active && isCommon(set)],
            ["scoped", "Theo khoa", "Đang áp dụng, cộng thêm cho người thuộc khoa / vị trí đó", (set: RequirementSet) => set.is_active && !isCommon(set)],
            ["inactive", "Chưa áp dụng", "Bản nháp hoặc phiên bản đã ngừng hiệu lực", (set: RequirementSet) => !set.is_active],
          ] as const).map(([column, title, description, belongs]) =>
            <RequirementSetColumn key={column} column={column} title={title} description={description}
              sets={sets.filter(belongs).sort((a, b) => column === "scoped" ? (a.department ?? "").localeCompare(b.department ?? "", "vi") : 0)}
              movingId={movingId} dropTarget={dropTarget}
              onMove={moveSet} onDragStart={startDrag} onDragEnd={() => { setDraggedId(null); setDropTarget(null); }}
              onDragOver={(event) => { if (draggedId) { event.preventDefault(); setDropTarget(column); } }}
              onDrop={dropSet} />)}
        </div>}
    </section>
  </>;
}

function RequirementSetColumn({ column, title, description, sets, movingId, dropTarget, onMove, onDragStart, onDragEnd, onDragOver, onDrop }: {
  column: Column; title: string; description: string; sets: RequirementSet[];
  movingId: string | null; dropTarget: Column | null;
  onMove: (setId: string, active: boolean) => Promise<void>;
  onDragStart: (event: DragEvent<HTMLElement>, setId: string) => void;
  onDragEnd: () => void;
  onDragOver: (event: DragEvent<HTMLElement>) => void;
  onDrop: (event: DragEvent<HTMLElement>, column: Column) => void;
}) {
  const active = column !== "inactive";
  const itemCount = sets.reduce((count, set) => count + set.items.length, 0);
  return <section className={`panel requirement-column${dropTarget === column ? " drop-target" : ""}`}
    onDragOver={onDragOver} onDrop={(event) => onDrop(event, column)}>
    <div className="panel-heading">
      <div>
        <h2>{title} <span className="count-pill">{sets.length} bộ · {itemCount} mục</span></h2>
        <p>{description}</p>
      </div>
    </div>
    <div className="requirement-column-body">
      {sets.length === 0 ? <p className="form-status">Chưa có bộ yêu cầu nào.</p> : sets.map((set) =>
        <details className="requirement-set-entry" key={set.id} onDragEnd={onDragEnd}>
          <summary>
            <strong><span className="requirement-drag-handle" draggable title="Kéo sang cột khác"
              onDragStart={(event) => onDragStart(event, set.id)} aria-hidden="true">
              <GripVertical size={14} /> Kéo
            </span> {set.name}</strong>
            <span>v{set.version} · {set.items.length} mục</span>
          </summary>
          <p>{[set.position, set.department, set.contract_type].filter(Boolean).join(" · ") || "Áp dụng mọi vị trí, phòng ban"}</p>
          <button className="button requirement-move-button" type="button" disabled={movingId !== null}
            onClick={() => void onMove(set.id, !active)}>
            {movingId === set.id ? "Đang cập nhật…" : active ? "Ngừng áp dụng" : "Áp dụng"}
          </button>
          <ul>{set.items.map((item) => <li key={item.key}>
            <strong>{item.title}</strong>
            <span>{PHASE_LABELS[item.phase] ?? item.phase} · {item.deadline_event ?? `hạn ${item.offset_days! >= 0 ? "+" : ""}${item.offset_days} ngày`}</span>
            {item.source_document_title && <small>
              {item.source_document_title}{item.source_document_status === "staging" ? " · Tài liệu chờ phát hành" : ""}
            </small>}
          </li>)}</ul>
        </details>)}
    </div>
  </section>;
}
