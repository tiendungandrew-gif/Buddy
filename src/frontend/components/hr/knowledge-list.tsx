"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { ChevronLeft, ChevronRight, FileText, FileUp, LoaderCircle, Search, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Modal } from "@/components/ui/modal";
import { DocumentPreview } from "./document-preview";
import { api, ApiError, pollJob } from "@/lib/api";

type Document = {
  id: string;
  changeset_id: string | null;
  title: string;
  topic: string;
  version: string;
  effective_from: string;
  status: "staging" | "active" | "superseded" | "failed";
  chunks: number;
};
type Topic = { key: string; name: string; document_count: number };
type Knowledge = {
  organization: string;
  documents: Document[];
  topics: Topic[];
  page: number;
  page_size: number;
  total: number;
  pending_count: number;
  pending_changeset_ids: string[];
};
const labels = { staging: "Chờ phát hành", active: "Đang sử dụng", superseded: "Bản cũ", failed: "Lỗi" };

/** Một tài liệu trong đợt đang soạn. `done` = đã nhập xong, lần bấm sau bỏ qua nó. */
type Row = {
  id: string; file: File; title: string; topic: string;
  error?: string; done?: boolean;
  /** Tệp trong ZIP bị bỏ qua vì định dạng chưa hỗ trợ — phải hiện ra, không được nuốt. */
  skipped?: string[];
  /** Server đang đọc thử tệp để điền sẵn tên và chủ đề. */
  scanning?: boolean;
  /** HR đã tự sửa ô này thì kết quả rà soát về sau không ghi đè. */
  edited?: boolean;
};

const titleFromName = (name: string) => name.replace(/\.[^.]+$/, "").slice(0, 150);
const isZip = (name: string) => name.toLowerCase().endsWith(".zip");

export function KnowledgeList() {
  const [data, setData] = useState<Knowledge | null>(null);
  // Tách khỏi `message`: lỗi tải trang chặn mọi thao tác, còn message chỉ là kết quả một thao tác.
  const [loadError, setLoadError] = useState("");
  const [query, setQuery] = useState("");
  const [topicKey, setTopicKey] = useState("");
  const [topicOptions, setTopicOptions] = useState<Topic[]>([]);
  const [page, setPage] = useState(1);
  const [uploadOpen, setUploadOpen] = useState(false);
  /** Tài liệu đang xem trước. Toàn văn và diff tải trong `DocumentPreview`, không tải sẵn ở đây. */
  const [previewId, setPreviewId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [mode, setMode] = useState<"file" | "text">("file");
  const [rows, setRows] = useState<Row[]>([]);
  const [dragging, setDragging] = useState(false);
  const [pasted, setPasted] = useState({ title: "", topic: "", body: "" });
  /** Ô phiên bản. Server gợi ý khi tài liệu đầu tiên trùng danh tính một bản đã có; HR sửa được. */
  const [version, setVersion] = useState("");
  const [versionHint, setVersionHint] = useState("");
  /** Danh tính một tài liệu gồm cả phạm vi, nên tra bản cũ phải tra đúng phạm vi HR đang nhập. */
  const [scope, setScope] = useState({ position: "", department: "" });
  // Giữ lại giữa hai lần bấm: tệp hỏng được sửa rồi nhập tiếp vẫn vào ĐÚNG đợt cũ, để cả nhóm
  // tài liệu vẫn phát hành được một lần. Tạo đợt mới mỗi lần thử là mất tính nguyên khối.
  const [changesetId, setChangesetId] = useState<string | null>(null);
  // Bộ đếm, không phải tên tệp: thả cùng một tệp hai lần vẫn phải ra hai dòng có id khác nhau.
  const nextRowId = useRef(0);
  const documentPath = `/hr/knowledge/documents?page=${page}&q=${encodeURIComponent(query.trim())}&topic=${encodeURIComponent(topicKey)}`;

  async function reload() {
    const result = await api<Knowledge>(documentPath);
    setData(result);
    setTopicOptions(result.topics);
    setLoadError("");
  }
  function goToPage(nextPage: number) {
    setPage(nextPage);
    setData(null);
    setLoadError("");
  }
  function selectTopic(key: string) {
    if (key === topicKey) return;
    setTopicKey(key);
    goToPage(1);
  }
  useEffect(() => {
    let mounted = true;
    api<Knowledge>(documentPath)
      .then((result) => { if (mounted) { setData(result); setTopicOptions(result.topics); setLoadError(""); } })
      .catch((error) => { if (mounted) setLoadError(error.message); });
    return () => { mounted = false; };
  }, [attempt, documentPath]);

  // Tài liệu đầu tiên trong đợt quyết định gợi ý phiên bản: ô này áp cho cả đợt, mà danh tính
  // thì theo từng tài liệu — đợt gồm nhiều tài liệu khác nhau thì không có một số nào đúng cho
  // tất cả, nên chỉ gợi ý và nói rõ gợi ý dựa vào tài liệu nào.
  const first = mode === "file" ? rows.find((row) => !row.done && !row.scanning) : pasted;
  const firstTitle = first?.title?.trim() ?? "";
  const firstTopic = first?.topic?.trim() ?? "";

  useEffect(() => {
    if (!uploadOpen || !firstTitle || !firstTopic) return;
    // Gõ tới đâu gọi tới đó sẽ bắn một request mỗi ký tự; chờ nửa giây cho HR gõ xong.
    const timer = setTimeout(() => {
      const params = new URLSearchParams({ title: firstTitle, topic_key: firstTopic });
      if (scope.position.trim()) params.set("position", scope.position.trim());
      if (scope.department.trim()) params.set("department", scope.department.trim());
      api<{ previous: { version: string; effective_from: string } | null; version: string }>(
        `/hr/knowledge/next-version?${params}`,
      )
        .then((result) => {
          if (!result.previous) return;
          // Không ghi đè số HR đã tự gõ.
          setVersion((current) => current || result.version);
          setVersionHint(
            `Đã có bản ${result.previous.version} (hiệu lực ${result.previous.effective_from}) của "${firstTitle}" — gợi ý ${result.version}.`,
          );
        })
        .catch(() => setVersionHint(""));
    }, 500);
    return () => clearTimeout(timer);
  }, [uploadOpen, firstTitle, firstTopic, scope.position, scope.department]);

  function addFiles(files: FileList | null) {
    const picked = [...(files ?? [])].filter((file) => file.size);
    if (!picked.length) return;
    // Dựng dòng NGOÀI hàm cập nhật state: StrictMode gọi updater hai lần, nên mọi tác dụng phụ
    // đặt trong đó đều chạy đôi — đúng thứ đã đẻ ra hai dòng trùng id.
    const inherited = rows.at(-1)?.topic ?? "";
    const added: Row[] = picked.map((file) => ({
      id: `row-${(nextRowId.current += 1)}`,
      file,
      title: titleFromName(file.name),
      topic: inherited,
      scanning: true,
    }));
    setRows((current) => [...current, ...added]);
    for (const row of added) void scan(row);
  }

  /** Đọc thử tệp ở server để điền sẵn tên và chủ đề. Hỏng thì giữ nguyên tên lấy từ tên tệp. */
  async function scan(row: Row) {
    const body = new FormData();
    body.set("file", row.file);
    try {
      const found = await api<{ title: string; topic: string; blocked: string | null }>(
        "/hr/knowledge/preview", { method: "POST", body },
      );
      setRows((current) => current.map((item) => item.id !== row.id || item.edited ? { ...item, scanning: false } : {
        ...item,
        scanning: false,
        title: found.title || item.title,
        topic: found.topic || item.topic,
        error: found.blocked
          ? `Tệp chứa câu giống chỉ thị cho trợ lý (${found.blocked}); bỏ đoạn đó rồi thả lại.`
          : item.error,
      }));
    } catch (error) {
      // Máy chủ bận/hết giờ/mất mạng: gợi ý chỉ là tiện ích, giữ tên từ tệp và cho nhập tiếp.
      // Chỉ lỗi 4xx (tệp hỏng, sai định dạng, quá lớn) mới là lỗi của chính tệp cần báo cho HR.
      const fileProblem = error instanceof ApiError && error.status >= 400 && error.status < 500;
      setRows((current) => current.map((item) => item.id !== row.id ? item : {
        ...item, scanning: false,
        error: fileProblem ? error.message : item.error,
      }));
    }
  }

  const patch = (id: string, change: Partial<Row>) =>
    setRows((current) => current.map((row) => (row.id === id ? { ...row, ...change } : row)));

  function closeUpload() {
    setUploadOpen(false);
    setRows([]);
    setDragging(false);
    setMode("file");
    setPasted({ title: "", topic: "", body: "" });
    setVersion("");
    setVersionHint("");
    setScope({ position: "", department: "" });
    setChangesetId(null);
  }

  /** Mọi tài liệu của một lần bấm vào CÙNG một changeset, nên phát hành là phát hành cả nhóm. */
  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!data || busy) return;
    const shared = new FormData(event.currentTarget);
    let pending: Row[] = rows.filter((row) => !row.done);
    if (mode === "text") {
      const body = pasted.body.trim();
      if (!body || !pasted.title.trim() || !pasted.topic.trim()) {
        setMessage("Nội dung gõ tay cần đủ tên tài liệu, chủ đề và nội dung.");
        return;
      }
      const name = `${pasted.title.trim().replace(/[/\\]/g, "-")}.md`;
      pending = [{
        id: "pasted",
        file: new File([body], name, { type: "text/markdown" }),
        title: pasted.title.trim(),
        topic: pasted.topic.trim(),
      }];
    }
    if (!pending.length) {
      setMessage("Chọn ít nhất một tệp.");
      return;
    }
    const missing = pending.filter((row) => !row.title.trim() || !row.topic.trim());
    if (missing.length) {
      setRows((current) => current.map((row) =>
        missing.some((item) => item.id === row.id) ? { ...row, error: "Thiếu tên tài liệu hoặc chủ đề" } : row));
      setMessage("Mỗi tài liệu phải có tên và chủ đề.");
      return;
    }

    setBusy(true);
    setMessage("");
    let changeset = changesetId;
    try {
      if (!changeset) {
        const label = pending.length > 1 ? `${pending.length} tài liệu` : pending[0].title;
        const created = await api<{ id: string }>("/hr/knowledge/changesets", {
          method: "POST", body: JSON.stringify({ title: `Cập nhật: ${label}`.slice(0, 150) }),
        });
        changeset = created.id;
        setChangesetId(changeset);
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Không mở được đợt cập nhật.");
      setBusy(false);
      return;
    }

    // Tuần tự, không song song: embedding chạy trên CPU, bắn cùng lúc chỉ làm chậm và khó đọc lỗi.
    const failed: Row[] = [];
    const skippedAll: string[] = [];
    let imported = 0;
    for (const row of pending) {
      const form = new FormData();
      for (const [key, value] of shared.entries()) form.append(key, value);
      form.set("source_organization", data.organization);
      form.set("title", row.title.trim());
      form.set("topic_key", row.topic.trim());
      form.set("file", row.file);
      try {
        // Nhận tệp xong backend trả lời ngay; trích xuất + embedding chạy nền, hỏi lại tới khi xong.
        const started = await api<{ job_id: string }>(
          `/hr/knowledge/changesets/${changeset}/${isZip(row.file.name) ? "archives" : "documents"}`,
          { method: "POST", body: form },
        );
        const result = await pollJob<{ status: string; message?: string; count?: number; skipped?: string[] }>(
          `/hr/knowledge/import-jobs/${started.job_id}`,
          "Tài liệu xử lý quá lâu. Tải lại trang sau ít phút: tệp nhập xong vẫn nằm trong đợt nháp.",
        );
        imported += result.count ?? 1;
        skippedAll.push(...(result.skipped ?? []));
        if (mode === "file") patch(row.id, { done: true, error: undefined, skipped: result.skipped });
      } catch (error) {
        const reason = error instanceof Error ? error.message : "Không nhập được tài liệu này.";
        if (mode === "file") patch(row.id, { error: reason });
        failed.push({ ...row, error: reason });
      }
    }

    try { await reload(); } catch { /* bảng cũ vẫn hiển thị được; lỗi nhập quan trọng hơn */ }
    setBusy(false);
    const skippedNote = skippedAll.length
      ? ` Bỏ qua ${skippedAll.length} tệp định dạng chưa hỗ trợ: ${skippedAll.slice(0, 5).join(", ")}${skippedAll.length > 5 ? "…" : ""}. Chuyển sang PDF/DOCX rồi tải riêng nếu cần.`
      : "";
    if (!failed.length) {
      // Còn tệp bị bỏ qua thì GIỮ modal: đóng đi là HR không bao giờ đọc danh sách đó.
      if (!skippedAll.length) closeUpload();
      setMessage(`Đã lập chỉ mục ${imported} tài liệu trong một đợt nháp. Kiểm tra rồi phát hành cả đợt.${skippedNote}`);
      return;
    }
    setMessage(
      `${imported} tài liệu đã vào đợt nháp, ${failed.length} tài liệu lỗi (xem lý do ở từng dòng). ` +
      "Sửa hoặc bỏ dòng lỗi rồi bấm lại — phần đã nhập không bị nhập trùng và vẫn nằm cùng đợt." + skippedNote,
    );
  }

  async function publish(document: Document) {
    if (!document.changeset_id || busy) return;
    setBusy(true);
    setMessage("");
    try {
      const result = await api<{ published?: number }>(`/hr/knowledge/changesets/${document.changeset_id}/publish`, { method: "POST" });
      await reload();
      setMessage(result.published && result.published > 1
        ? `Đã phát hành cả đợt (${result.published} tài liệu). Agent có thể tra cứu bản này.`
        : `Đã phát hành ${document.title}. Agent có thể tra cứu bản này.`);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Không phát hành được tài liệu.");
    } finally { setBusy(false); }
  }

  async function publishAll() {
    if (!data || busy) return;
    const changesetIds = data.pending_changeset_ids;
    if (!changesetIds.length || !window.confirm(`Phát hành ${data.pending_count} tài liệu trong ${changesetIds.length} đợt đang chờ?`)) return;

    setBusy(true);
    setMessage("");
    let published = 0;
    let failed = 0;
    for (const changesetId of changesetIds) {
      try {
        const result = await api<{ published: number }>(`/hr/knowledge/changesets/${changesetId}/publish`, { method: "POST" });
        published += result.published;
      } catch {
        failed += 1;
      }
    }
    try { await reload(); } catch { setLoadError("Không tải lại được kho tri thức. Hãy thử tải lại trang."); }
    setMessage(failed
      ? `Đã phát hành ${published} tài liệu; ${failed} đợt chưa phát hành được. Kiểm tra các đợt còn chờ rồi thử lại.`
      : `Đã phát hành ${published} tài liệu trong ${changesetIds.length} đợt. Agent có thể tra cứu các bản này.`);
    setBusy(false);
  }

  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;
  const currentPage = data?.page ?? 1;
  const firstPage = Math.min(Math.max(currentPage - 1, 1), Math.max(totalPages - 3, 1));
  const pageNumbers = Array.from({ length: Math.min(4, totalPages) }, (_, index) => firstPage + index);
  const pendingCount = data?.pending_count ?? 0;
  const documentCount = topicOptions.reduce((count, item) => count + item.document_count, 0);
  const scanningCount = rows.filter((row) => row.scanning).length;
  return <>
    <section className="panel">
      <div className="panel-heading">
        <div><h2>Tài liệu nội bộ</h2><p>Kho nghiệp vụ của {data?.organization ?? "tổ chức hiện tại"}. Agent chỉ dùng bản đã phát hành, còn hiệu lực.</p></div>
        <div className="heading-actions">
          <button className="button secondary" onClick={publishAll} disabled={busy || !pendingCount}>Phát hành hàng loạt ({pendingCount})</button>
          <button className="button primary" onClick={() => setUploadOpen(true)} disabled={!data || busy}><FileUp size={17} /> Thêm tài liệu</button>
        </div>
      </div>
      {loadError && <p className="inline-notice warning" role="status">Không tải được kho tri thức: {loadError}{" "}
        <button className="button secondary" onClick={() => setAttempt((n) => n + 1)}>Thử lại</button></p>}
      <div className="knowledge-search"><label className="search-field"><Search size={16} /><input aria-label="Tìm tài liệu" value={query} maxLength={200} disabled={busy} onChange={(e) => { setQuery(e.target.value); setPage(1); setData(null); setLoadError(""); }} placeholder="Tìm tài liệu, chủ đề…" /></label></div>
      {documentCount > 0 && <div className="knowledge-topic-bar" role="group" aria-label="Lọc tài liệu theo chủ đề">
        <button type="button" className={!topicKey ? "active" : ""} aria-pressed={!topicKey} disabled={busy} onClick={() => selectTopic("")}>Tất cả <span>{documentCount}</span></button>
        {topicOptions.filter((item) => item.document_count > 0).map((item) =>
          <button key={item.key} type="button" className={topicKey === item.key ? "active" : ""} aria-pressed={topicKey === item.key} disabled={busy} onClick={() => selectTopic(item.key)}>{item.name} <span>{item.document_count}</span></button>)}
      </div>}
      <div className="table-scroll"><table>
        <thead><tr><th>Tài liệu</th><th>Phiên bản</th><th>Hiệu lực từ</th><th>Đoạn</th><th>Trạng thái</th><th>Nguồn / thao tác</th></tr></thead>
        <tbody>{data?.documents.map((item) => <tr key={item.id}>
          <td><span className="document-icon"><FileText size={20} /></span> <button type="button" className="text-link document-open" onClick={() => setPreviewId(item.id)}>{item.title}</button><br /><small>{item.topic}</small>{item.changeset_id && <><br /><Link className="text-link" href={`/hr/knowledge/changesets/${item.changeset_id}`}>Xem đợt cập nhật</Link></>}</td>
          <td>{item.version}</td><td>{item.effective_from}</td><td>{item.chunks}</td>
          <td><Badge tone={item.status === "active" ? "success" : item.status === "staging" ? "warning" : "neutral"}>{labels[item.status]}</Badge></td>
          <td><div className="heading-actions"><button type="button" className="text-link" onClick={() => setPreviewId(item.id)}>Xem nội dung</button>{item.status === "staging" && <button className="button secondary" disabled={busy} onClick={() => publish(item)}>Phát hành cả đợt</button>}</div></td>
        </tr>)}</tbody>
      </table></div>
      {data && !data.total && <p className="empty-state">{query.trim() || topicKey ? "Chưa có tài liệu phù hợp với bộ lọc." : "Kho tri thức còn trống. Tải tài liệu quy định lên rồi phát hành để agent dùng được."}</p>}
      {!data && !loadError && <p className="empty-state">Đang tải kho tri thức…</p>}
      {data && data.total > 0 && <div className="table-footer knowledge-pagination">
        <span>Hiển thị {(currentPage - 1) * data.page_size + 1}–{Math.min(currentPage * data.page_size, data.total)} trên {data.total} tài liệu</span>
        {totalPages > 1 && <nav aria-label="Phân trang tài liệu">
          <button type="button" aria-label="Trang trước" disabled={busy || currentPage === 1} onClick={() => goToPage(currentPage - 1)}><ChevronLeft size={17} aria-hidden="true" /></button>
          {pageNumbers.map((pageNumber) => <button key={pageNumber} type="button" aria-label={`Trang ${pageNumber}`} aria-current={pageNumber === currentPage ? "page" : undefined} disabled={busy} onClick={() => goToPage(pageNumber)}>{pageNumber}</button>)}
          <button type="button" aria-label="Trang sau" disabled={busy || currentPage === totalPages} onClick={() => goToPage(currentPage + 1)}><ChevronRight size={17} aria-hidden="true" /></button>
        </nav>}
      </div>}
    </section>
    {message && <p role="status" className="form-status">{message}</p>}
    {previewId && <DocumentPreview key={previewId} documentId={previewId} onClose={() => setPreviewId(null)} />}
    {uploadOpen && data && <Modal title="Thêm tài liệu nội bộ" onClose={closeUpload}>
      <form method="post" className="form-stack" onSubmit={upload}>
        <div className="tabs" role="group" aria-label="Cách nhập nội dung">
          <button type="button" className={mode === "file" ? "active" : ""} aria-pressed={mode === "file"} onClick={() => setMode("file")}>Tệp</button>
          <button type="button" className={mode === "text" ? "active" : ""} aria-pressed={mode === "text"} onClick={() => setMode("text")}>Dán nội dung</button>
        </div>

        {mode === "file" ? <>
          <label
            className={`dropzone${dragging ? " dragging" : ""}`}
            onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => { e.preventDefault(); setDragging(false); addFiles(e.dataTransfer.files); }}
          >
            <FileUp size={22} aria-hidden="true" />
            <span>Kéo thả nhiều tệp vào đây, hoặc bấm để chọn</span>
            <small>PDF có lớp chữ, DOC, DOCX, MD, TXT. ZIP khi muốn đổ cả thư mục cùng một chủ đề.<br />Thả xong hệ thống đọc thử rồi điền sẵn tên và chủ đề — bạn sửa lại nếu chưa đúng.</small>
            <input type="file" multiple accept=".pdf,.doc,.docx,.md,.txt,.zip"
              onChange={(e) => { addFiles(e.target.files); e.target.value = ""; }} />
          </label>
          {rows.length > 0 && <div className="upload-rows">
            {rows.map((row) => <div className={`upload-row${row.error ? " invalid" : ""}`} key={row.id}>
              <span className="upload-file" title={row.file.name}>
                <FileText size={16} aria-hidden="true" /> {row.file.name}
                {row.done && <Badge tone="success">Đã nhập</Badge>}
                {isZip(row.file.name) && <Badge tone="neutral">ZIP · cả thư mục dùng chủ đề này</Badge>}
              </span>
              <input aria-label={`Tên tài liệu cho ${row.file.name}`} value={isZip(row.file.name) ? "Theo đường dẫn trong ZIP" : row.title}
                maxLength={150} disabled={row.done || row.scanning || isZip(row.file.name)}
                placeholder="Tên tài liệu" onChange={(e) => patch(row.id, { title: e.target.value, error: undefined, edited: true })} />
              <input aria-label={`Chủ đề cho ${row.file.name}`} value={row.topic} list="knowledge-topics" maxLength={120} disabled={row.done || row.scanning}
                placeholder="Chủ đề" autoComplete="off" onChange={(e) => patch(row.id, { topic: e.target.value, error: undefined, edited: true })} />
              <button type="button" className="icon-button" aria-label={`Bỏ ${row.file.name}`} disabled={row.done}
                onClick={() => setRows((current) => current.filter((item) => item.id !== row.id))}><X size={16} /></button>
              {row.error && <p className="upload-row-error">{row.error}</p>}
              {row.skipped && row.skipped.length > 0 && <p className="upload-row-note">
                Bỏ qua {row.skipped.length} tệp chưa hỗ trợ: {row.skipped.join(", ")}
              </p>}
            </div>)}
            {scanningCount > 0 && <p className="inline-notice" role="status">
              <LoaderCircle className="agent-spinner" size={16} aria-hidden="true" />
              Đang rà soát {scanningCount} tệp để điền tên và chủ đề…
            </p>}
          </div>}
        </> : <>
          <div className="form-grid">
            <label>Tên tài liệu<input value={pasted.title} maxLength={150} required
              onChange={(e) => setPasted({ ...pasted, title: e.target.value })} /></label>
            <label>Chủ đề<input value={pasted.topic} list="knowledge-topics" maxLength={120} required autoComplete="off"
              placeholder="Gõ chủ đề mới, hoặc chọn chủ đề đã có"
              onChange={(e) => setPasted({ ...pasted, topic: e.target.value })} /></label>
          </div>
          <label>Nội dung tài liệu
            <textarea rows={12} value={pasted.body} placeholder="Dán nguyên văn quy định vào đây…"
              onChange={(e) => setPasted({ ...pasted, body: e.target.value })} />
            <small>Lưu thành tệp .md mang tên tài liệu, rồi đi đúng đường như tệp tải lên: chia đoạn, sàng câu giống chỉ thị, lập chỉ mục.</small>
          </label>
        </>}

        <datalist id="knowledge-topics">{data.topics.map((topic) => <option key={topic.key} value={topic.name} />)}</datalist>

        <p className="soft-label">Các trường dưới đây áp dụng cho cả đợt.</p>
        <div className="form-grid">
          <label>Phiên bản<input name="version" required placeholder="v1.0" maxLength={80} value={version}
            onChange={(e) => { setVersion(e.target.value); setVersionHint(""); }} />
            {versionHint && <small>{versionHint}</small>}</label>
          <label>Ngày hiệu lực<input name="effective_from" type="date" required /></label>
        </div>
        <div className="form-grid">
          <label>Áp dụng cho vị trí<input name="position" maxLength={200} placeholder="Để trống = mọi vị trí"
            value={scope.position} onChange={(e) => setScope({ ...scope, position: e.target.value })} /></label>
          <label>Áp dụng cho phòng ban<input name="department" maxLength={200} placeholder="Để trống = mọi phòng ban"
            value={scope.department} onChange={(e) => setScope({ ...scope, department: e.target.value })} /></label>
        </div>
        <label>URL nguồn (nếu có)<input name="source_uri" type="url" placeholder="https://..." /></label>
        <label className="checkbox-field"><input name="synthetic" type="checkbox" value="true" /> Tài liệu giả lập — không phải quy định thật</label>

        <p className="inline-notice">Mọi tài liệu trong một lần bấm vào cùng một đợt và phát hành cùng lúc, nên agent không bao giờ thấy nửa cũ nửa mới. Chủ đề chưa có sẽ được lập mới, bạn là người phụ trách. Vị trí và phòng ban quyết định tài liệu ràng buộc ai khi rút trích bộ yêu cầu. Tệp scan cần OCR; XLS đời cũ chưa hỗ trợ. Chỉ phát hành tài liệu của {data.organization} sau khi HR xác minh nguồn và hiệu lực.</p>
        <button className="button primary full" type="submit" disabled={busy || (mode === "file" && scanningCount > 0)}>
          {mode === "file" && scanningCount > 0 && <LoaderCircle className="agent-spinner" size={16} aria-hidden="true" />}
          {busy ? "Đang xử lý…" : mode === "file" && scanningCount > 0 ? "Đang rà soát tệp…" : "Nhập bản nháp"}
        </button>
      </form>
    </Modal>}
  </>;
}
