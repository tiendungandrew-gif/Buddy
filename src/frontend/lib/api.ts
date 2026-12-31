/** Thin fetch wrapper for the FastAPI backend, reached through the /api rewrite. */

export class ApiError extends Error {
  // Gán trong thân hàm, không dùng parameter property: `node --experimental-strip-types`
  // (bộ chạy test ở package.json) không đọc được cú pháp đó.
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

// Câu người dùng đọc khi máy chủ không kèm lời giải thích (proxy hết giờ, backend sập, trang lỗi
// HTML…). Không bao giờ hiện mã số trần như "lỗi 504" — mã vẫn nằm ở `ApiError.status` cho code.
const STATUS_MESSAGES: Record<number, string> = {
  400: "Yêu cầu chưa hợp lệ. Kiểm tra lại thông tin rồi thử lại.",
  401: "Phiên đăng nhập đã hết hạn. Hãy đăng nhập lại.",
  // Backend luôn kèm câu khi tự từ chối quyền; 403 KHÔNG kèm câu là do lớp trước nó chặn (AWS WAF ở
  // CloudFront từng chặn nhầm ảnh thẻ vì byte ảnh giống mẫu XSS) — đừng bảo người dùng là thiếu quyền.
  403: "Yêu cầu bị hệ thống bảo vệ chặn trước khi tới máy chủ. Thử lại; nếu vẫn lỗi, báo IT kèm thời điểm thao tác.",
  404: "Không tìm thấy dữ liệu bạn yêu cầu. Có thể nó đã bị xoá hoặc thay đổi.",
  409: "Dữ liệu vừa được thay đổi ở nơi khác. Tải lại trang rồi thử lại.",
  413: "Tệp quá lớn để tải lên.",
  422: "Thông tin gửi lên chưa hợp lệ. Kiểm tra lại các ô đã nhập.",
  429: "Bạn thao tác quá nhanh. Đợi một lát rồi thử lại.",
  502: "Hệ thống đang khởi động lại hoặc tạm ngừng. Thử lại sau ít phút.",
  503: "Hệ thống đang bận. Thử lại sau ít phút.",
  504: "Máy chủ xử lý quá lâu nên yêu cầu bị ngắt. Thử lại sau ít phút; nếu là tệp lớn, hãy chia nhỏ.",
};

export function errorMessage(status: number, serverMessage?: unknown): string {
  if (typeof serverMessage === "string" && serverMessage.trim()) return serverMessage;
  return STATUS_MESSAGES[status]
    ?? (status >= 500 ? "Hệ thống gặp sự cố. Thử lại sau ít phút; nếu vẫn lỗi, hãy báo HR hoặc IT."
      : "Không thực hiện được yêu cầu. Thử lại sau.");
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const isForm = init.body instanceof FormData;
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      ...init,
      credentials: "same-origin",
      headers: isForm
        ? init.headers
        : { "Content-Type": "application/json", ...init.headers },
    });
  } catch {
    throw new ApiError(0, "NETWORK", "Không kết nối được máy chủ. Kiểm tra mạng rồi thử lại.");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(
      response.status,
      body?.error?.code ?? "HTTP_ERROR",
      errorMessage(response.status, body?.error?.message),
    );
  }
  return (await response.json()) as T;
}

/** Việc dài chạy nền ở backend (`services/shared/jobs.py`): hỏi lại mỗi 2 giây, tối đa 10 phút.
 *  Trả kết quả khi `status` thôi là "running"; "failed" ném lỗi kèm câu máy chủ viết cho người dùng. */
export async function pollJob<T extends { status: string; message?: string }>(
  path: string, timeoutMessage: string,
): Promise<T> {
  for (let attempt = 0; attempt < 300; attempt++) {
    await new Promise((resolve) => setTimeout(resolve, 2000));
    const result = await api<T>(path);
    if (result.status === "failed") throw new Error(result.message ?? "Tác vụ thất bại. Thử lại sau.");
    if (result.status !== "running") return result;
  }
  throw new Error(timeoutMessage);
}
