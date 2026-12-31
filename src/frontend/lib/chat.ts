/** Nối chat với agent: POST /me/chat rồi đọc dòng SSE do `api/routes/_sse.py` phát ra.
 *
 * Không dùng EventSource vì nó chỉ GET được, mà câu hỏi phải đi trong body (không nằm trên URL,
 * nơi nó sẽ chui vào log truy cập). Nên tự đọc stream của fetch và tách khung `event:`/`data:`.
 */

import { errorMessage } from "./api.ts";

export type ChatCitation = {
  document_id: string;
  chunk_id: number;
  title: string;
  section: string;
  effective_date: string;
  version: string;
  source_url: string | null;
};

/** Phản hồi đã hoàn tất của agent, khớp `models/schemas.ChatResponse`. */
export type ChatAnswer = {
  response: string;
  analysis: string;
  /** `plan_*` và `no_plan` trả lời từ lộ trình của chính người hỏi, không từ tài liệu nội bộ —
   *  nên chúng không kèm citation. Giữ khớp `models/schemas.ChatResponse.status`. */
  status: "answered" | "smalltalk" | "general_knowledge" | "insufficient_evidence" | "out_of_scope" | "stale" | "service_unavailable" | "plan_answer" | "plan_summary" | "no_plan";
  citations: ChatCitation[];
  contact_hr: boolean;
  contact_name: string | null;
  contact_phone: string | null;
  warning: string | null;
  suggestions: string[];
};

export type ChatEvent =
  | { event: "token"; data: { text: string } }
  | { event: "complete"; data: ChatAnswer }
  | { event: "error"; data: { error: { code: string; message: string } } };

/** Tách các khung SSE trọn vẹn khỏi buffer, trả lại phần dư chưa đủ một khung.
 *
 * Một khung kết thúc bằng dòng trống; chunk của fetch cắt ở đâu là chuyện của mạng, nên khung
 * cuối thường bị đứt giữa và phải chờ chunk sau. Hàm thuần để test được không cần mạng.
 */
export function parseEvents(buffer: string): { events: ChatEvent[]; rest: string } {
  const frames = buffer.split("\n\n");
  const rest = frames.pop() ?? "";
  const events: ChatEvent[] = [];
  for (const frame of frames) {
    let name = "";
    const payload: string[] = [];
    for (const line of frame.split("\n")) {
      if (line.startsWith("event:")) name = line.slice(6).trim();
      else if (line.startsWith("data:")) payload.push(line.slice(5).trim());
    }
    if (!name || !payload.length) continue;
    try {
      events.push({ event: name, data: JSON.parse(payload.join("\n")) } as ChatEvent);
    } catch {
      // Khung hỏng thì bỏ, không làm đứt cả stream: các khung sau vẫn đọc được.
    }
  }
  return { events, rest };
}

const NETWORK_ERROR = "Không gửi được câu hỏi. Kiểm tra mạng rồi thử lại.";

/** Gửi một câu hỏi và nhận từng sự kiện của agent. Huỷ bằng `signal`. */
export async function* streamChat(message: string, signal?: AbortSignal): AsyncGenerator<ChatEvent> {
  let response: Response;
  try {
    response = await fetch("/api/v1/me/chat", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message }),
      signal,
    });
  } catch (cause) {
    if (signal?.aborted) return;
    throw new Error(NETWORK_ERROR, { cause });
  }

  if (!response.ok || !response.body) {
    // Lỗi trước khi stream mở (401 hết phiên, 422 câu hỏi quá dài) trả JSON như mọi endpoint khác.
    const body = await response.json().catch(() => null);
    throw new Error(errorMessage(response.status, body?.error?.message));
  }

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += value;
      const { events, rest } = parseEvents(buffer);
      buffer = rest;
      for (const event of events) yield event;
    }
  } finally {
    reader.cancel().catch(() => {});
  }
}
