/** Kiểm tệp trước khi tải lên; server cũng kiểm tra kích thước và chữ ký tệp. */

export const MAX_EVIDENCE_FILES = 5;
export const MAX_EVIDENCE_BYTES = 10 * 1024 * 1024;
export const EVIDENCE_ACCEPT = ".jpg,.jpeg,.png,.pdf";

export function evidenceFileError(files: { name: string; size: number; type?: string }[]) {
  if (!files.length) return "Chọn ít nhất một ảnh hoặc PDF.";
  if (files.length > MAX_EVIDENCE_FILES) return "Mỗi công việc nhận tối đa 5 tệp.";
  for (const file of files) {
    if (!file.size) return `Tệp ${file.name} không có nội dung.`;
    if (file.size > MAX_EVIDENCE_BYTES) return `Tệp ${file.name} vượt quá 10 MB.`;
    const extension = file.name.split(".").pop()?.toLowerCase();
    const allowedTypes: Record<string, string> = {
      jpg: "image/jpeg", jpeg: "image/jpeg", png: "image/png", pdf: "application/pdf",
    };
    if (!extension || !allowedTypes[extension] || (file.type && file.type !== allowedTypes[extension]))
      return `Tệp ${file.name} không hợp lệ. Chỉ nhận JPG, PNG hoặc PDF.`;
  }
  return "";
}
