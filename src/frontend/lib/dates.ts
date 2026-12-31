/** Ngày tháng theo múi giờ vận hành. Một chỗ duy nhất, vì lịch và hạn phải khớp với server.
 *
 * Backend chốt "hôm nay" bằng `today_local()` ở Asia/Ho_Chi_Minh (backend/config.py), nên FE
 * cũng phải tính theo đúng múi đó. Dùng `new Date()` của trình duyệt là sai ngay với người mở
 * máy ở múi khác, và sai ở quanh nửa đêm — đúng lúc "việc hôm nay" quan trọng nhất.
 */

export const TIME_ZONE = "Asia/Ho_Chi_Minh";

/** Mốc hạn gửi cho server từ một ngày HR chọn trên lịch: 00:00 ở múi giờ vận hành.
 *
 * `timeOf` đọc 00:00 là "chưa ấn định giờ", nên hạn chỉ-có-ngày phải là nửa đêm ở đúng múi đó —
 * gửi nửa đêm UTC thì mục hiện giờ hẹn 07:00 mà không ai đặt.
 * ponytail: offset cố định, vì Asia/Ho_Chi_Minh không có DST. Nếu tổ chức chạy ở múi có DST thì
 * đổi sang tính offset theo từng ngày.
 */
export const dueAtFromDate = (date: string) => `${date}T00:00:00+07:00`;

export function formatDate(
  date: string,
  options: Intl.DateTimeFormatOptions = { day: "2-digit", month: "2-digit" },
) {
  return new Intl.DateTimeFormat("vi-VN", { timeZone: TIME_ZONE, ...options }).format(new Date(date));
}

/** Hôm nay ở múi giờ vận hành, dạng YYYY-MM-DD. */
export function today() {
  // en-CA cho ra đúng YYYY-MM-DD; tự ghép từ getFullYear() thì lấy theo múi của máy, không phải của tổ chức.
  return new Intl.DateTimeFormat("en-CA", { timeZone: TIME_ZONE }).format(new Date());
}

/** Phần ngày của một timestamp ISO, theo múi giờ vận hành. */
export function dateOf(timestamp: string | null) {
  return timestamp ? new Intl.DateTimeFormat("en-CA", { timeZone: TIME_ZONE }).format(new Date(timestamp)) : null;
}

/** Giờ hẹn dạng HH:MM, hoặc null khi mốc chỉ ấn định ngày (00:00 = chưa ấn định giờ). */
export function timeOf(timestamp: string | null) {
  if (!timestamp) return null;
  const time = new Intl.DateTimeFormat("en-GB", {
    timeZone: TIME_ZONE,
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(timestamp));
  return time === "00:00" ? null : time;
}

export function addDays(date: string, amount: number) {
  const result = new Date(`${date}T00:00:00Z`);
  result.setUTCDate(result.getUTCDate() + amount);
  return result.toISOString().slice(0, 10);
}

/** Bảy ngày của tuần chứa `date`, bắt đầu từ thứ Hai. */
export function weekDates(date: string) {
  const day = new Date(`${date}T00:00:00Z`).getUTCDay();
  const monday = addDays(date, -((day + 6) % 7));
  return Array.from({ length: 7 }, (_, index) => addDays(monday, index));
}

/** Số ngày trọn giữa hai mốc ngày (b - a). */
export function daysBetween(from: string, to: string) {
  return Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86400000);
}
