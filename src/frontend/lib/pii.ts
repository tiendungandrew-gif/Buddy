/**
 * Che PII ngay trong bong bóng chat trước khi hiển thị hoặc gửi đi.
 * Nguyên tắc NFR02: dữ liệu này không được vào prompt, memory hay log.
 *
 * Chỉ là lớp chặn ở client cho đỡ lộ ngay trên màn hình — backend vẫn phải
 * lọc lại, đây không phải ranh giới tin cậy.
 */

/** CCCD/CMND 9 hoặc 12 số, số tài khoản 8–19 số (cho phép dấu cách/gạch). */
const PII_PATTERNS: { re: RegExp; label: string }[] = [
  { re: /\b(?:\d[ .-]?){12}\b/g, label: "[đã ẩn CCCD]" },
  { re: /\b(?:\d[ .-]?){9}\b/g, label: "[đã ẩn CCCD]" },
  { re: /\b(?:\d[ .-]?){8,19}\b/g, label: "[đã ẩn số tài khoản]" },
];

export function maskPII(text: string): { masked: string; found: boolean } {
  let masked = text;
  let found = false;
  for (const { re, label } of PII_PATTERNS) {
    masked = masked.replace(re, (m) => {
      // Số điện thoại 10 số bắt đầu bằng 0 là thông tin liên hệ, không phải PII nhạy cảm.
      const digits = m.replace(/\D/g, "");
      if (digits.length === 10 && digits.startsWith("0")) return m;
      found = true;
      return label;
    });
  }
  return { masked, found };
}

export const PII_NOTICE =
  "Mình đã ẩn thông tin này khỏi cuộc trò chuyện. Giấy tờ cá nhân bạn nộp ở mục Hồ sơ nhé — ở đó dữ liệu được mã hoá.";
