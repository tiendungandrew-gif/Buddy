"use client";

import { useEffect, useState } from "react";
import { Download, GitCompare, ScrollText } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Modal } from "@/components/ui/modal";
import { api } from "@/lib/api";
import "./document-preview.css";

/** Toàn văn đã trích xuất, không phải tệp gốc — đây là bản agent thật sự truy xuất. */
type Content = {
  document_id: string;
  title: string;
  topic_key: string;
  version: string;
  status: string;
  effective_from: string;
  effective_to: string | null;
  source_uri: string | null;
  scope: Record<string, string[]>;
  has_upload: boolean;
  chunks: number;
  content: string;
};

type Diff = {
  previous: { document_id: string; version: string; status: string; effective_from: string } | null;
  diff: {
    added: number;
    removed: number;
    similarity: number;
    identical: boolean;
    truncated: boolean;
    lines: string[];
  } | null;
};

const STATUS_LABELS: Record<string, string> = {
  staging: "Chờ phát hành", active: "Đang sử dụng", superseded: "Bản cũ", failed: "Lỗi",
};

/** Một dòng diff: dấu đầu dòng quyết định màu, giống `diff` trên terminal. */
function diffClass(line: string) {
  if (line.startsWith("@@")) return "diff-hunk";
  if (line.startsWith("+")) return "diff-added";
  if (line.startsWith("-")) return "diff-removed";
  return "diff-context";
}

/** Xem một tài liệu đã nạp: toàn văn, và so với bản nó thay thế.
 *
 * Hai tab tải riêng và chỉ tải khi bấm vào: diff phải ghép lại hai bản toàn văn, không nên trả
 * về cùng lúc với nội dung mỗi lần HR chỉ muốn đọc tài liệu.
 */
export function DocumentPreview({ documentId, onClose }: { documentId: string; onClose: () => void }) {
  const [tab, setTab] = useState<"content" | "diff">("content");
  const [content, setContent] = useState<Content | null>(null);
  const [diff, setDiff] = useState<Diff | null>(null);
  const [error, setError] = useState("");

  // Không reset state ở đây: chỗ gọi đặt `key={documentId}` nên đổi tài liệu là remount, state
  // vào lại giá trị khởi tạo. Reset tay trong effect chỉ thêm một lượt render.
  useEffect(() => {
    let active = true;
    api<Content>(`/hr/knowledge/documents/${documentId}/content`)
      .then((data) => active && setContent(data))
      .catch((cause) => active && setError(cause instanceof Error ? cause.message : "Không tải được tài liệu."));
    return () => {
      active = false;
    };
  }, [documentId]);

  useEffect(() => {
    if (tab !== "diff" || diff) return;
    let active = true;
    api<Diff>(`/hr/knowledge/documents/${documentId}/diff`)
      .then((data) => active && setDiff(data))
      .catch((cause) => active && setError(cause instanceof Error ? cause.message : "Không so sánh được hai bản."));
    return () => {
      active = false;
    };
  }, [tab, diff, documentId]);

  const scopeRows = Object.entries(content?.scope ?? {});

  return (
    <Modal className="document-preview" title={content?.title ?? "Tài liệu"} onClose={onClose}>
      {error && (
        <p role="alert" className="inline-notice warning">
          {error}
        </p>
      )}
      {content && (
        <dl className="document-preview-meta">
          <div>
            <dt>Chủ đề</dt>
            <dd>{content.topic_key}</dd>
          </div>
          <div>
            <dt>Phiên bản</dt>
            <dd>{content.version}</dd>
          </div>
          <div>
            <dt>Hiệu lực</dt>
            <dd>{content.effective_from}{content.effective_to ? ` → ${content.effective_to}` : ""}</dd>
          </div>
          <div>
            <dt>Trạng thái</dt>
            <dd>
              <Badge tone={content.status === "active" ? "success" : content.status === "staging" ? "warning" : "neutral"}>
                {STATUS_LABELS[content.status] ?? content.status}
              </Badge>
            </dd>
          </div>
          <div>
            <dt>Số đoạn</dt>
            <dd>{content.chunks}</dd>
          </div>
          {/* Khoá scope vắng mặt nghĩa là áp cho mọi giá trị — phải nói rõ, không để trống. */}
          <div>
            <dt>Phạm vi</dt>
            <dd>{scopeRows.length ? scopeRows.map(([key, values]) => `${key}: ${values.join(", ")}`).join(" · ") : "Mọi vị trí, mọi khoa"}</dd>
          </div>
        </dl>
      )}

      <div className="tabs" role="group" aria-label="Cách xem tài liệu">
        <button type="button" className={tab === "content" ? "active" : ""} aria-pressed={tab === "content"}
          onClick={() => setTab("content")}>
          <ScrollText size={15} aria-hidden="true" /> Toàn văn
        </button>
        <button type="button" className={tab === "diff" ? "active" : ""} aria-pressed={tab === "diff"}
          onClick={() => setTab("diff")}>
          <GitCompare size={15} aria-hidden="true" /> So với bản trước
        </button>
      </div>

      {tab === "content" &&
        (content ? (
          <>
            <p className="document-preview-note">
              Đây là bản đã trích xuất rồi chia đoạn cho agent truy xuất, không phải tệp gốc. Với PDF,
              dòng <code>source</code> đầu mỗi trang ghi số trang, cách đọc (parser: lớp chữ, ocr: nhận
              dạng ảnh, hybrid: kết hợp) và cảnh báo nếu có. Chữ lệch với tệp gốc nghĩa là bước trích
              xuất có vấn đề.
            </p>
            {content.content ? (
              <pre className="document-preview-text">{content.content}</pre>
            ) : (
              <p className="empty-state">Tài liệu này chưa có đoạn nào được lập chỉ mục.</p>
            )}
          </>
        ) : (
          !error && <p className="empty-state">Đang tải toàn văn…</p>
        ))}

      {tab === "diff" &&
        (diff ? (
          !diff.previous || !diff.diff ? (
            <p className="empty-state">Tài liệu này chưa có bản nào trước đó để so sánh.</p>
          ) : (
            <>
              <p className="document-preview-note">
                So với phiên bản <strong>{diff.previous.version}</strong> (hiệu lực từ{" "}
                {diff.previous.effective_from}): thêm {diff.diff.added} dòng, bớt {diff.diff.removed} dòng,
                giống nhau {diff.diff.similarity}%.
              </p>
              {diff.diff.identical ? (
                <p className="inline-notice warning">
                  Nội dung hai bản giống nhau. Phát hành bản này sẽ không đổi gì cho người đọc.
                </p>
              ) : (
                <pre className="document-preview-diff">
                  {diff.diff.lines.map((line, index) => (
                    <span key={index} className={diffClass(line)}>
                      {line || " "}
                    </span>
                  ))}
                  {diff.diff.truncated && <span className="diff-hunk">… bản mới viết lại quá nhiều để hiện hết</span>}
                </pre>
              )}
            </>
          )
        ) : (
          !error && <p className="empty-state">Đang so sánh hai bản…</p>
        ))}

      <div className="modal-actions">
        {content?.has_upload && (
          <a className="button secondary" href={`/api/v1/hr/knowledge/documents/${documentId}/file`}
            target="_blank" rel="noreferrer">
            <Download size={16} aria-hidden="true" /> Tải tệp gốc
          </a>
        )}
        {content?.source_uri && (
          <a className="text-link" href={content.source_uri} target="_blank" rel="noreferrer">
            Nguồn gốc
          </a>
        )}
        <button type="button" className="button primary" onClick={onClose}>
          Đóng
        </button>
      </div>
    </Modal>
  );
}
