"use client";

import Link from "next/link";
import { useEffect, useId, useMemo, useRef, useState, type FormEvent } from "react";
import {
  ArrowUpRight,
  BookOpen,
  LifeBuoy,
  Phone,
  Send,
  ShieldCheck,
  Sprout,
  TriangleAlert,
} from "lucide-react";
import { streamChat, type ChatAnswer, type ChatCitation } from "@/lib/chat";
import { useContacts, CONTACT_ROLES } from "@/lib/employee";
import { useApi } from "@/lib/use-api";
import { api } from "@/lib/api";
import { emitRobotTyping, emitRobotReaction } from "@/lib/robot-events";
import { RobotV } from "@/components/ui/robot-v";


type Message = {
  key: string;
  role: "employee" | "buddy";
  content: string;
  answer?: ChatAnswer;
  pending?: boolean;
  pendingText?: string;
};

type HistoryRow = {
  id: number;
  role: string;
  content: string;
  citations: ChatCitation[] | null;
  status: ChatAnswer["status"] | null;
  warning: string | null;
  contact_hr: boolean;
};

const GREETING: Message = {
  key: "greeting",
  role: "buddy",
  content:
    "Chào bạn! Mình trả lời dựa trên tài liệu onboarding đã được HR duyệt, và luôn kèm nguồn. Nếu tài liệu chưa có câu trả lời, mình nói thẳng và chuyển bạn sang HR.",
};

const PENDING_TEXTS = [
  "Đợi mình một chút nhé, mình đang suy nghĩ…",
  "Mình xem kỹ rồi trả lời bạn nhé…",
  "Chờ mình xíu, Buddy đang tìm câu trả lời cho bạn…",
];

/** Lịch sử trả về mới nhất trước và dùng `user`/`assistant`; UI hiển thị cũ trước.
 *
 * Tin nhắn lưu kèm quyết định của agent, nên tải lại vẫn còn cảnh báo, nguồn và nút chuyển HR.
 * Tin nhắn cũ (trước khi có cột `status`) coi như đã trả lời bình thường.
 */
function fromHistory(rows: HistoryRow[]): Message[] {
  return [...rows].reverse().map((row) => ({
    key: `history-${row.id}`,
    role: row.role === "assistant" ? "buddy" : "employee",
    content: row.content,
    answer:
      row.role === "assistant"
        ? ({
            citations: row.citations ?? [],
            status: row.status ?? "answered",
            warning: row.warning,
            contact_hr: row.contact_hr,
          } as ChatAnswer)
        : undefined,
  }));
}

function Citations({ citations }: { citations: ChatCitation[] }) {
  return (
    <>
      {citations.map((citation) => (
        <div className="source-citation" key={`${citation.document_id}:${citation.chunk_id}`}>
          <BookOpen size={15} aria-hidden="true" />
          <span>
            <strong>
              {citation.source_url ? (
                <a href={citation.source_url} target="_blank" rel="noreferrer">
                  {citation.title} · {citation.section}
                </a>
              ) : (
                `${citation.title} · ${citation.section}`
              )}
            </strong>
            <small>
              Hiệu lực: {citation.effective_date} · bản {citation.version}
            </small>
          </span>
        </div>
      ))}
    </>
  );
}

export function BuddyChat() {
  const support = useApi<{ id: string; question: string; status: string; answer: string | null }[]>("/me/escalations");
  const [supportBusy, setSupportBusy] = useState(false);
  const [supportMessage, setSupportMessage] = useState("");
  const history = useApi<{ items: HistoryRow[]; next_cursor: number | null }>("/me/chat/history");
  const contacts = useContacts();
  // Lịch sử là dữ liệu của server, các lượt vừa hỏi là của phiên này. Giữ riêng rồi ghép lúc
  // render, thay vì copy lịch sử vào state — copy thì phải đồng bộ lại mỗi lần server trả về.
  const [turns, setTurns] = useState<Message[]>([]);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const turnCount = useRef(0);
  const messageId = useId();
  const messagesRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const past = useMemo(() => fromHistory(history.data?.items ?? []), [history.data]);
  const messages = useMemo(() => [...past, ...turns], [past, turns]);

  useEffect(() => {
    const log = messagesRef.current;
    if (log) log.scrollTop = log.scrollHeight;
  }, [messages]);

  async function ask(content: string) {
    if (!content.trim() || sending) return;
    const turn = ++turnCount.current;
    const pendingText = PENDING_TEXTS[(turn - 1) % PENDING_TEXTS.length];
    setError("");
    setSending(true);
    setTurns((items) => [
      ...items,
      { key: `q-${turn}`, role: "employee", content },
      { key: `a-${turn}`, role: "buddy", content: "", pending: true, pendingText },
    ]);

    const update = (patch: Partial<Message>) =>
      setTurns((items) => items.map((item) => (item.key === `a-${turn}` ? { ...item, ...patch } : item)));

    emitRobotReaction({ variant: "thinking", bubbleText: "Đang tra cứu tài liệu onboarding...", durationMs: 0 });
    try {
      let streamed = "";
      for await (const event of streamChat(content)) {
        if (event.event === "token") {
          streamed += event.data.text;
          update({ content: streamed });
        } else if (event.event === "complete") {
          // Câu chốt của server là bản đúng: stream token chỉ để nhìn cho đỡ sốt ruột.
          update({ content: event.data.response, answer: event.data, pending: false });
          emitRobotReaction({ variant: "happy", bubbleText: "Mình đã tìm thấy câu trả lời cho bạn!", durationMs: 4000 });
        } else {
          update({ content: event.data.error.message, pending: false });
        }
      }
      update({ pending: false });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Không gửi được câu hỏi.");
      setTurns((items) => items.filter((item) => item.key !== `a-${turn}`));
    } finally {
      setSending(false);
      emitRobotTyping(false);
    }

  }

  function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const content = String(new FormData(form).get("message") ?? "").trim();
    form.reset();
    void ask(content);
  }

  const shown = messages.length ? messages : [GREETING];
  // Câu đã chuyển HR lấy từ chính danh sách panel bên cạnh, nên tải lại trang vẫn đúng nhãn.
  const sent = new Set((support.data ?? []).map((entry) => entry.question));
  const hr = contacts.data?.find((contact) => contact.kind === "topic_owner") ?? contacts.data?.[0];
  const lastAnswer = [...messages].reverse().find((message) => message.answer)?.answer;

  /** Một đường chuyển HR duy nhất: ô nhập bên cạnh và nút trong bong bóng chat dùng chung.
   *  Server đã bỏ qua câu trùng khi còn đang mở, nên bấm lại không tạo yêu cầu thứ hai. */
  async function escalate(question: string) {
    setSupportBusy(true);
    try {
      await api("/me/escalations", { method: "POST", body: JSON.stringify({ question }) });
      support.reload();
      setSupportMessage("HR đã nhận câu hỏi. Phản hồi sẽ hiện ở mục “Trao đổi với HR”.");
    } catch (cause) { setSupportMessage(cause instanceof Error ? cause.message : "Không gửi được câu hỏi."); }
    finally { setSupportBusy(false); }
  }

  function sendToHr(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const question = String(new FormData(form).get("question") ?? "").trim();
    form.reset();
    void escalate(question);
  }

  return (
    <div className="chat-layout">
      <section className="panel chat-panel">
        <div className="chat-heading">
          <span className="chat-buddy-mark">
            <RobotV size={28} variant="happy" animated={true} />
          </span>
          <div>
            <h2>Robot V · Trợ lý Onboarding</h2>
            <p>Ưu tiên tài liệu đã duyệt, kèm nguồn khi có</p>
          </div>
        </div>
        <div ref={messagesRef} className="chat-messages" role="log" aria-live="polite">
          {shown.map((message, index) => {
            // Buddy nói "có thể chuyển HR" thì phải chuyển được ngay câu đã hỏi, không bắt gõ lại.
            const asked = message.answer?.contact_hr
              ? shown.slice(0, index).reverse().find((item) => item.role === "employee")?.content
              : undefined;
            return (
              <div key={message.key} className={`message-row ${message.role}`}>
                {message.role === "buddy" && (
                  <div className="message-avatar-buddy">
                    <RobotV size={26} variant={message.pending ? "thinking" : "happy"} animated={false} />
                  </div>
                )}
                <div className="message-content">
                  <span className="message-author">
                    {message.role === "buddy" ? (
                      <span className="message-author-buddy">Robot V</span>
                    ) : (
                      "Bạn"
                    )}
                  </span>
                  <div className="chat-bubble">
                    <p>{message.content || (message.pending ? message.pendingText : "")}</p>
                    {message.answer?.warning && (
                      <p className={`chat-warning${message.answer.status === "general_knowledge" ? " chat-general-notice" : ""}`}>
                        <TriangleAlert size={14} aria-hidden="true" />
                        {message.answer.warning}
                      </p>
                    )}
                    {!!message.answer?.citations?.length && <Citations citations={message.answer.citations} />}
                    {message.answer?.contact_name && message.answer.contact_phone && (
                      <p className="chat-contact">
                        <Phone size={14} aria-hidden="true" />
                        Xác nhận lại với {message.answer.contact_name} · {message.answer.contact_phone}
                      </p>
                    )}
                    {asked && (
                      <button
                        type="button"
                        className="chat-escalate"
                        disabled={supportBusy || sent.has(asked)}
                        onClick={() => void escalate(asked)}
                      >
                        <LifeBuoy size={14} aria-hidden="true" />
                        {sent.has(asked) ? "Đã chuyển cho HR" : "Chuyển câu hỏi này cho HR"}
                      </button>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
        {!!lastAnswer?.suggestions?.length && (
          <div className="chat-suggestions" aria-label="Câu hỏi Buddy trả lời được">
            {lastAnswer.suggestions.map((suggestion) => (
              <button key={suggestion} type="button" disabled={sending} onClick={() => void ask(suggestion)}>
                {suggestion}
              </button>
            ))}
          </div>
        )}
        {error && (
          <p role="alert" className="inline-notice warning">
            {error}
          </p>
        )}
        <form method="post" className="chat-composer" onSubmit={send}>
          <label className="sr-only" htmlFor={messageId}>
            Câu hỏi cho Buddy
          </label>
          <input
            ref={inputRef}
            id={messageId}
            name="message"
            autoComplete="off"
            required
            maxLength={1000}
            disabled={sending}
            placeholder="Bạn muốn hỏi điều gì về onboarding…"
            onFocus={() => emitRobotTyping(true)}
            onBlur={() => emitRobotTyping(false)}
            onInput={(e) => emitRobotTyping(Boolean(e.currentTarget.value.trim()))}
          />

          <button type="submit" className="send-button" disabled={sending} aria-label="Gửi câu hỏi">
            <Send size={19} />
          </button>
        </form>
        <p className="chat-disclaimer">
          <ShieldCheck size={13} aria-hidden="true" />
          Không gửi giấy tờ cá nhân hoặc thông tin nhạy cảm qua chat.
        </p>
      </section>
      <aside className="chat-side">
        <section className="panel form-stack">
          <h2>Trao đổi với HR</h2>
          <p>Chỉ nội dung bạn gửi trong ô này được chuyển cho HR.</p>
          <form method="post" className="form-stack" onSubmit={sendToHr}>
            <label>Câu hỏi cho HR<textarea name="question" required minLength={3} maxLength={2000} rows={3} /></label>
            <button className="button primary" disabled={supportBusy}>{supportBusy ? "Đang gửi…" : "Gửi câu hỏi cho HR"}</button>
          </form>
          {(supportMessage || support.error) && <p role="status">{supportMessage || support.error}</p>}
          <button className="button secondary" type="button" onClick={support.reload}>Cập nhật phản hồi</button>
          {support.data?.map(entry => <article key={entry.id}>
            <strong>{entry.question}</strong>
            <p>{entry.answer ? `HR: ${entry.answer}` : "Đang chờ HR trả lời"}</p>
          </article>)}
        </section>
        <section className="panel chat-guide">
          <h2>Mình có thể giúp gì?</h2>
          <Link href="/me/checklist">
            Hôm nay cần làm gì?
            <ArrowUpRight size={16} aria-hidden="true" />
          </Link>
          <Link href="/me/contacts">
            Mình nên liên hệ ai?
            <ArrowUpRight size={16} aria-hidden="true" />
          </Link>
          <Link href="/me/checklist">
            Lộ trình của mình ra sao?
            <ArrowUpRight size={16} aria-hidden="true" />
          </Link>
        </section>
        <div className="human-support">
          <h3>Luôn có người thật hỗ trợ</h3>
          {hr ? (
            <p>
              {hr.full_name} · {hr.title ?? CONTACT_ROLES[hr.kind]}
              {hr.phone && (
                <>
                  <br />
                  {hr.phone}
                </>
              )}
            </p>
          ) : (
            <p>Danh bạ người phụ trách đang được HR cập nhật.</p>
          )}
          <Link className="button secondary full" href="/me/contacts">
            Xem người liên hệ
          </Link>
        </div>
      </aside>
    </div>
  );
}
