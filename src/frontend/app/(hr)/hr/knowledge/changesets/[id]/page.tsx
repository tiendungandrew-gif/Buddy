"use client";

import Link from "next/link";
import { use, useState } from "react";
import { ArrowLeft, FileText, GitCompare } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { PageHeading } from "@/components/ui/page-heading";
import { api } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { DocumentPreview } from "@/components/hr/document-preview";

type Changeset = {
  id: string;
  title: string;
  status: string;
  documents: { id: string; title: string; version: string; status: string }[];
};

export default function ChangesetPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { data, error, reload } = useApi<Changeset>(`/hr/knowledge/changesets/${id}`);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  /** Trước đây trang này chỉ liệt kê tên: HR phát hành mà không thấy nội dung đổi gì. */
  const [previewId, setPreviewId] = useState<string | null>(null);

  async function publish() {
    if (busy) return;
    setBusy(true);
    try {
      const result = await api<{ published: number }>(`/hr/knowledge/changesets/${id}/publish`, { method: "POST" });
      setMessage(`Đã phát hành ${result.published} tài liệu.`);
      reload();
    } catch (cause) {
      setMessage(cause instanceof Error ? cause.message : "Không phát hành được đợt cập nhật.");
    } finally {
      setBusy(false);
    }
  }

  return <>
    <Link className="back-link" href="/hr/knowledge"><ArrowLeft size={16} />Kho tri thức</Link>
    <PageHeading title={data?.title ?? "Đợt cập nhật"} description="Kiểm tra tài liệu trước khi phát hành cùng đợt." />
    {error && <p role="alert" className="inline-notice warning">{error}</p>}
    {!data && !error && <p className="empty-state">Đang tải đợt cập nhật…</p>}
    {data && <section className="panel changeset-panel">
      <div className="panel-heading"><h2>Tài liệu trong đợt</h2><Badge tone={data.status === "active" ? "success" : "warning"}>{data.status === "active" ? "Đã phát hành" : "Chờ phát hành"}</Badge></div>
      {data.documents.map((document) => <div className="changeset-document" key={document.id}>
        <FileText size={26} aria-hidden="true" />
        <span><strong>{document.title}</strong><small>Phiên bản {document.version}</small></span>
        <Badge tone={document.status === "active" ? "success" : "warning"}>{document.status === "active" ? "Đang sử dụng" : "Chờ phát hành"}</Badge>
        <button type="button" className="button secondary" onClick={() => setPreviewId(document.id)}>
          <GitCompare size={15} aria-hidden="true" /> Xem và so bản trước
        </button>
      </div>)}
      {!data.documents.length && <p className="empty-state">Đợt này chưa có tài liệu.</p>}
      {data.status !== "active" && data.documents.some((document) => document.status === "staging") &&
        <button className="button primary" disabled={busy} onClick={publish}>Phát hành cả đợt</button>}
      {message && <p role="status" className="form-status">{message}</p>}
    </section>}
    {previewId && <DocumentPreview key={previewId} documentId={previewId} onClose={() => setPreviewId(null)} />}
  </>;
}
