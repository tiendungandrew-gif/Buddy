import type { PlanItem } from "./plan";

export type EvidenceGuidance = {
  title: string;
  description: string;
  fileLabel: string | null;
  notePlaceholder: string;
};

// Khu thực hiện do server quyết định (`services/plan_guidance.surface_of`) và trả về trong
// `item.surface`. FE không đoán lại bằng regex tiêu đề: ba bản regex ở ba nơi là lý do chữ
// hướng dẫn và widget ở dưới từng lệch nhau.
export function isReadingTask(item: PlanItem): boolean {
  return item.surface === "reading";
}

export function isGuidedLearningTask(item: PlanItem): boolean {
  return item.surface === "quiz";
}

export function isDepartmentReviewTask(item: PlanItem): boolean {
  return item.surface === "department_review";
}

export function evidenceGuidance(item: PlanItem): EvidenceGuidance {
  const context = [item.title, item.description, item.rationale?.requirement_source?.quote].filter(Boolean).join(" ");
  if (/đọc.*ký|ký.*nội quy|ký nhận/i.test(item.title)) {
    return {
      title: "Xác nhận đã đọc và ký nội quy",
      description: "Đọc đúng văn bản HR cung cấp. Nếu đã được cấp phiếu ký nhận, đính kèm phiếu đã ký. Nếu chưa có phiếu, ghi rõ văn bản đã đọc và báo HR để xác nhận; không chụp ảnh tùy ý.",
      fileLabel: "Đính kèm phiếu ký nhận đã ký (nếu đã được cấp)",
      notePlaceholder: "Tên văn bản, phiên bản, ngày đọc và người nhận phiếu ký…",
    };
  }
  if (/đào tạo|tập huấn/i.test(item.title)) {
    return {
      title: "Gửi kết quả đào tạo để xác nhận",
      description: "Đính kèm biên bản tham dự hoặc giấy chứng nhận do đơn vị đào tạo cấp nếu đã có. Nếu chưa được cấp, ghi tên buổi học, ngày học và người/đơn vị tổ chức để HR đối chiếu; không dùng ảnh chụp không liên quan.",
      fileLabel: "Đính kèm biên bản hoặc giấy chứng nhận (nếu đã được cấp)",
      notePlaceholder: "Tên khóa/buổi học, ngày hoàn thành, đơn vị tổ chức…",
    };
  }
  if (/nộp|tải lên|đính kèm|biên bản|phiếu|chứng nhận|chứng chỉ|giấy|ảnh|tệp|file/i.test(context)) {
    return {
      title: "Nộp đúng minh chứng được yêu cầu",
      description: "Chỉ đính kèm tài liệu được nêu trong hướng dẫn hoặc căn cứ của công việc. Nếu chưa được cấp tài liệu đó, ghi rõ tình trạng để HR và người phụ trách đối chiếu.",
      fileLabel: "Đính kèm tài liệu được yêu cầu (nếu đã có)",
      notePlaceholder: "Tên tài liệu, thời điểm thực hiện và người cấp/xác nhận…",
    };
  }
  return {
    title: "Gửi thông tin để người phụ trách xác nhận",
    description: "Ghi rõ bạn đã thực hiện việc gì, khi nào và với ai. Người phụ trách kiểm tra rồi xác nhận; không cần chụp ảnh minh chứng khi công việc chưa chỉ rõ loại giấy tờ.",
    fileLabel: null,
    notePlaceholder: "Việc đã thực hiện, ngày thực hiện, người hướng dẫn/xác nhận…",
  };
}
