"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { RobotV, type RobotVVariant } from "@/components/ui/robot-v";
import { AlertTriangle, ArrowRight, Move, Sparkles, X } from "lucide-react";
import { BuddyChat } from "./buddy-chat";
import { Modal } from "@/components/ui/modal";
import { useApi } from "@/lib/use-api";
import { useChecklistStream } from "@/lib/employee";
import { stateOf, type PlanItem } from "@/lib/plan";
import {
  subscribeRobotReaction,
  subscribeRobotTyping,
  type RobotReaction,
} from "@/lib/robot-events";


type HistoryRow = { id: number; role: string; content: string; created_at?: string };

const ROBOT_SIZE = 100;
const SCREEN_PADDING = 16;

function playNotificationChime() {
  if (typeof window === "undefined") return;
  try {
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const now = ctx.currentTime;

    // Âm thanh chuông 2 nốt melodic nhẹ nhàng (C6 -> E6)
    const osc1 = ctx.createOscillator();
    const gain1 = ctx.createGain();
    osc1.type = "sine";
    osc1.frequency.setValueAtTime(1046.5, now);
    gain1.gain.setValueAtTime(0.08, now);
    gain1.gain.exponentialRampToValueAtTime(0.001, now + 0.3);
    osc1.connect(gain1);
    gain1.connect(ctx.destination);
    osc1.start(now);
    osc1.stop(now + 0.3);

    const osc2 = ctx.createOscillator();
    const gain2 = ctx.createGain();
    osc2.type = "sine";
    osc2.frequency.setValueAtTime(1318.5, now + 0.1);
    gain2.gain.setValueAtTime(0.09, now + 0.1);
    gain2.gain.exponentialRampToValueAtTime(0.001, now + 0.5);
    osc2.connect(gain2);
    gain2.connect(ctx.destination);
    osc2.start(now + 0.1);
    osc2.stop(now + 0.5);
  } catch {}
}

export function BuddyChatLauncher() {
  const [open, setOpen] = useState(false);
  const [dismissedId, setDismissedId] = useState<number | null>(null);
  const [dismissedOverdue, setDismissedOverdue] = useState(false);
  const [isHovered, setIsHovered] = useState(false);
  const [isDragging, setIsDragging] = useState(false);
  const [position, setPosition] = useState<{ x: number; y: number } | null>(null);

  const dragStartRef = useRef<{
    pointerX: number;
    pointerY: number;
    startX: number;
    startY: number;
  } | null>(null);
  const hasMovedRef = useRef(false);

  const [activeReaction, setActiveReaction] = useState<RobotReaction | null>(null);
  const [isUserTyping, setIsUserTyping] = useState(false);
  const [isSleeping, setIsSleeping] = useState(false);
  const [isWakingUp, setIsWakingUp] = useState(false);
  const lastActiveTimeRef = useRef(0); // gán lúc mount — Date.now() khi render là impure
  const reactionTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const prevDoneCountRef = useRef<number | null>(null);

  // Lắng nghe các phản ứng cảm xúc và sự kiện gõ tin nhắn từ các component khác
  useEffect(() => {
    const unsubReaction = subscribeRobotReaction((reaction) => {
      if (reactionTimerRef.current) clearTimeout(reactionTimerRef.current);
      setActiveReaction(reaction);
      if (reaction.durationMs && reaction.durationMs > 0) {
        reactionTimerRef.current = setTimeout(() => {
          setActiveReaction(null);
        }, reaction.durationMs);
      }
    });

    const unsubTyping = subscribeRobotTyping((typing) => {
      setIsUserTyping(typing);
    });

    return () => {
      unsubReaction();
      unsubTyping();
      if (reactionTimerRef.current) clearTimeout(reactionTimerRef.current);
    };
  }, []);

  // Theo dõi thời gian nhàn rỗi (Sau 5 phút không tương tác -> Chuyển sang Sleep)
  useEffect(() => {
    if (!lastActiveTimeRef.current) lastActiveTimeRef.current = Date.now();
    const resetActivity = () => {
      lastActiveTimeRef.current = Date.now();
      if (isSleeping) {
        setIsSleeping(false);
        setIsWakingUp(true);
        setTimeout(() => {
          setIsWakingUp(false);
        }, 2500);
      }
    };

    const interval = setInterval(() => {
      const idle = Date.now() - lastActiveTimeRef.current;
      // 5 phút không tương tác (300,000ms)
      if (idle >= 300000 && !isSleeping && !open && !isDragging) {
        setIsSleeping(true);
      }
    }, 10000);

    window.addEventListener("mousemove", resetActivity, { passive: true });
    window.addEventListener("keydown", resetActivity, { passive: true });
    window.addEventListener("scroll", resetActivity, { passive: true });
    window.addEventListener("touchstart", resetActivity, { passive: true });

    return () => {
      clearInterval(interval);
      window.removeEventListener("mousemove", resetActivity);
      window.removeEventListener("keydown", resetActivity);
      window.removeEventListener("scroll", resetActivity);
      window.removeEventListener("touchstart", resetActivity);
    };
  }, [isSleeping, open, isDragging]);


  const { data: chatData, reload: reloadChat } = useApi<{ items: HistoryRow[] }>("/me/chat/history");
  const { data: todayData, reload: reloadToday } = useApi<PlanItem[]>("/me/today");

  // Lắng nghe SSE realtime stream: khi có reminder hoặc checklist thay đổi -> tự cập nhật và phát chuông nhẹ
  useChecklistStream(() => {
    reloadChat();
    reloadToday();
    playNotificationChime();
  }, true);

  const todayItems = todayData ?? [];
  const overdueItems = todayItems.filter((item) => stateOf(item) === "overdue");
  const pendingItems = todayItems.filter((item) => stateOf(item) === "pending");
  const overdueCount = overdueItems.length;
  const dueCount = pendingItems.length;

  // Tin nhắn mới nhất trong hội thoại
  const latestMessage = chatData?.items?.[0];
  const isLatestFromAssistant = latestMessage?.role === "assistant";
  const latestId = latestMessage?.id ?? null;

  // Trạng thái chưa đọc: Tin mới nhất là từ Buddy/Assistant và chưa bị tắt
  const isUnread = Boolean(
    isLatestFromAssistant &&
    latestId &&
    dismissedId !== latestId &&
    !open,
  );

  // Khởi tạo vị trí: đọc từ localStorage hoặc mặc định ở góc dưới bên phải màn hình
  function computeDefaultPosition() {
    if (typeof window === "undefined") return { x: 100, y: 100 };
    const w = window.innerWidth;
    const h = window.innerHeight;
    const isMobile = w < 768;
    return {
      x: Math.max(SCREEN_PADDING, isMobile ? w - ROBOT_SIZE - 20 : w - ROBOT_SIZE - 28),
      y: Math.max(SCREEN_PADDING, isMobile ? h - ROBOT_SIZE - 90 : h - ROBOT_SIZE - 54),
    };
  }

  useEffect(() => {
    const frame = requestAnimationFrame(() => {
      try {
        const saved = localStorage.getItem("robot_v_position");
        if (saved) {
          const parsed = JSON.parse(saved);
          if (typeof parsed.x === "number" && typeof parsed.y === "number") {
            const w = window.innerWidth;
            const h = window.innerHeight;
            setPosition({
              x: Math.min(Math.max(SCREEN_PADDING, parsed.x), w - ROBOT_SIZE - SCREEN_PADDING),
              y: Math.min(Math.max(SCREEN_PADDING, parsed.y), h - ROBOT_SIZE - SCREEN_PADDING),
            });
            return;
          }
        }
      } catch {}

      setPosition(computeDefaultPosition());
    });
    return () => cancelAnimationFrame(frame);
  }, []);

  // Tự động căn chỉnh lại khi kích thước màn hình thay đổi
  useEffect(() => {
    function handleResize() {
      setPosition((prev) => {
        if (!prev) return null;
        const w = window.innerWidth;
        const h = window.innerHeight;
        return {
          x: Math.min(Math.max(SCREEN_PADDING, prev.x), w - ROBOT_SIZE - SCREEN_PADDING),
          y: Math.min(Math.max(SCREEN_PADDING, prev.y), h - ROBOT_SIZE - SCREEN_PADDING),
        };
      });
    }

    window.addEventListener("resize", handleResize);
    return () => window.removeEventListener("resize", handleResize);
  }, []);

  // Đọc id tin nhắn đã bỏ qua
  useEffect(() => {
    const frame = requestAnimationFrame(() => {
      try {
        const stored = localStorage.getItem("buddy_dismissed_msg_id");
        if (stored) setDismissedId(Number(stored));
      } catch {}
    });
    return () => cancelAnimationFrame(frame);
  }, []);

  function handleDismiss(e: React.MouseEvent) {
    e.stopPropagation();
    if (latestId) {
      setDismissedId(latestId);
      try {
        localStorage.setItem("buddy_dismissed_msg_id", String(latestId));
      } catch {}
    }
  }

  function handleOpen() {
    setOpen(true);
    if (latestId) {
      setDismissedId(latestId);
      try {
        localStorage.setItem("buddy_dismissed_msg_id", String(latestId));
      } catch {}
    }
  }

  // Xử lý kéo thả bằng Pointer Events (hỗ trợ cả Chuột và Cảm ứng mượt mà từ bất kỳ điểm nào trên Robot V)
  function handlePointerDown(e: React.PointerEvent) {
    if (e.button !== 0) return; // Chỉ chuột trái
    if (!position) return;

    // Ngăn chặn các hành vi kéo / chọn mặc định của trình duyệt để kéo mượt mà
    e.preventDefault();

    try {
      (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    } catch {}

    dragStartRef.current = {
      pointerX: e.clientX,
      pointerY: e.clientY,
      startX: position.x,
      startY: position.y,
    };
    hasMovedRef.current = false;
    setIsDragging(true);
  }

  function handlePointerMove(e: React.PointerEvent) {
    if (!dragStartRef.current) return;

    const deltaX = e.clientX - dragStartRef.current.pointerX;
    const deltaY = e.clientY - dragStartRef.current.pointerY;

    if (!hasMovedRef.current && Math.hypot(deltaX, deltaY) > 3) {
      hasMovedRef.current = true;
    }

    if (hasMovedRef.current) {
      const w = window.innerWidth;
      const h = window.innerHeight;
      const newX = Math.min(
        Math.max(SCREEN_PADDING, dragStartRef.current.startX + deltaX),
        w - ROBOT_SIZE - SCREEN_PADDING
      );
      const newY = Math.min(
        Math.max(SCREEN_PADDING, dragStartRef.current.startY + deltaY),
        h - ROBOT_SIZE - SCREEN_PADDING
      );
      setPosition({ x: newX, y: newY });
    }
  }

  function handlePointerUp(e: React.PointerEvent) {
    if (!dragStartRef.current) return;

    try {
      if ((e.currentTarget as HTMLElement).hasPointerCapture(e.pointerId)) {
        (e.currentTarget as HTMLElement).releasePointerCapture(e.pointerId);
      }
    } catch {}

    const moved = hasMovedRef.current;
    dragStartRef.current = null;
    setIsDragging(false);

    if (moved && position) {
      try {
        localStorage.setItem("robot_v_position", JSON.stringify(position));
      } catch {}
    } else {
      // Nhấp chuột thông thường (không kéo) -> Chuyển đổi bật / tắt hộp thoại chat
      if (open) {
        setOpen(false);
      } else {
        handleOpen();
      }
    }
  }

  function handlePointerCancel(e: React.PointerEvent) {
    if (!dragStartRef.current) return;

    try {
      if ((e.currentTarget as HTMLElement).hasPointerCapture(e.pointerId)) {
        (e.currentTarget as HTMLElement).releasePointerCapture(e.pointerId);
      }
    } catch {}

    dragStartRef.current = null;
    setIsDragging(false);
  }

  // Tự động nhận diện khi người dùng hoàn thành một nhiệm vụ
  const doneCount = todayItems.filter((item) => stateOf(item) === "done").length;
  useEffect(() => {
    if (prevDoneCountRef.current !== null && doneCount > prevDoneCountRef.current) {
      setActiveReaction({
        variant: "success",
        bubbleText: "🎉 Tuyệt vời! Bạn vừa hoàn thành một nhiệm vụ hôm nay!",
        durationMs: 6500,
        confetti: true,
      });
    }
    prevDoneCountRef.current = doneCount;
  }, [doneCount]);

  // Lựa chọn trạng thái animation phù hợp cho Robot V theo mức độ ưu tiên
  let variant: RobotVVariant = "idle";
  if (activeReaction) {
    variant = activeReaction.variant;
  } else if (isWakingUp) {
    variant = "wakeup";
  } else if (isSleeping) {
    variant = "sleep";
  } else if (isDragging) {
    variant = "excited";
  } else if (isUserTyping) {
    variant = "listening";
  } else if (overdueCount > 0) {
    variant = "thinking";
  } else if (isUnread) {
    variant = "hello";
  } else if (dueCount > 0 && isHovered) {
    variant = "excited";
  } else if (isHovered) {
    variant = "happy";
  } else if (dueCount === 0 && overdueCount === 0 && todayItems.length > 0) {
    variant = "happy";
  }

  // Nhãn động bên dưới chân Robot V
  let pillText = "Hỏi Robot V";
  let pillClass = "";
  if (open) {
    pillText = "💬 Đang mở chat (Bấm để thu nhỏ)";
    pillClass = "pill-active";
  } else if (activeReaction?.variant === "success") {
    pillText = "🎉 Hoàn thành xuất sắc!";
    pillClass = "pill-done";
  } else if (activeReaction?.variant === "confused") {
    pillText = "🤔 Hãy chụp lại ảnh rõ nét";
    pillClass = "pill-urgent";
  } else if (isWakingUp) {
    pillText = "✨ Oáp... Mình đây!";
    pillClass = "pill-active";
  } else if (isSleeping) {
    pillText = "💤 Đang nghỉ ngơi... zZZ";
    pillClass = "pill-reminder";
  } else if (isUserTyping) {
    pillText = "👂 Đang lắng nghe bạn...";
    pillClass = "pill-active";
  } else if (overdueCount > 0) {
    pillText = `⚠️ ${overdueCount} việc quá hạn`;
    pillClass = "pill-urgent";
  } else if (isUnread) {
    pillText = "🔔 Robot V có lời nhắn";
    pillClass = "pill-reminder";
  } else if (dueCount > 0) {
    pillText = `📋 ${dueCount} việc hôm nay`;
    pillClass = "pill-active";
  } else if (todayItems.length > 0) {
    pillText = "✨ Đã xong hết việc";
    pillClass = "pill-done";
  }

  // Tính toán hướng mở bong bóng thông minh theo tọa độ màn hình
  const isNearRight = position ? position.x > (typeof window !== "undefined" ? window.innerWidth * 0.55 : 500) : true;
  const isNearTop = position ? position.y < 280 : false;

  const bubblePositionClass = `${isNearTop ? "pos-below" : "pos-above"}-${isNearRight ? "left" : "right"}`;

  // Điều kiện hiển thị bong bóng chủ động: khi chưa mở chat và có sự kiện
  const showBubble =
    !open &&
    (Boolean(activeReaction?.bubbleText) ||
      (isUnread && latestMessage) ||
      (!isUnread && overdueCount > 0 && !dismissedOverdue) ||
      (isSleeping && !dismissedId));

  return (
    <>
      {/* Mascot Robot V kích thước to, sinh động, đồng hành cùng người dùng khi chưa mở chat */}
      {position && !open && (
        <div
          data-tour="buddy"
          className={`robot-v-floating-wrapper ${isNearRight ? "near-right" : "near-left"} ${isDragging ? "is-dragging" : ""} ${isSleeping ? "is-sleeping" : ""} ${isWakingUp ? "is-waking" : ""}`}
          style={{
            position: "fixed",
            left: `${position.x}px`,
            top: `${position.y}px`,
            zIndex: isDragging ? 50 : 28,
          }}
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onPointerCancel={handlePointerCancel}
          onDoubleClick={() => {
            setPosition(computeDefaultPosition());
            try {
              localStorage.removeItem("robot_v_position");
            } catch {}
          }}
          onKeyDown={(e) => {
            if (e.target !== e.currentTarget) return;
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              if (open) setOpen(false);
              else handleOpen();
            }
          }}

          onMouseEnter={() => {
            setIsHovered(true);
            if (isSleeping) {
              setIsSleeping(false);
              setIsWakingUp(true);
              setTimeout(() => setIsWakingUp(false), 2400);
            }
          }}
          onMouseLeave={() => setIsHovered(false)}
          role="button"
          tabIndex={0}
          aria-label={`${pillText} - Trợ lý AI Buddy (Kéo để di chuyển, Nhấp để mở chat)`}
          title="Kéo để di chuyển • Nhấp đúp để đặt lại góc phải • Nhấp để trò chuyện với Robot V"
        >
          {/* Bong bóng thông báo chủ động gắn liền theo Robot V */}
          {showBubble && (
            <div
              className={`buddy-speech-bubble-attached ${bubblePositionClass} ${
                activeReaction
                  ? `bubble-${activeReaction.variant}`
                  : isSleeping
                    ? "bubble-sleep"
                    : !isUnread && overdueCount > 0
                      ? "bubble-overdue"
                      : ""
              }`}
              onClick={(e) => {
                e.stopPropagation();
                handleOpen();
              }}
              onPointerDown={(e) => e.stopPropagation()}
              role="alert"
              aria-live="polite"
            >
              <div className="buddy-bubble-header">
                <span className="buddy-bubble-title">
                  {activeReaction?.variant === "success" ? (
                    <>
                      <Sparkles size={14} style={{ color: "#10b981" }} aria-hidden="true" />
                      <span>Chúc mừng bạn!</span>
                    </>
                  ) : activeReaction?.variant === "confused" ? (
                    <>
                      <AlertTriangle size={14} style={{ color: "#f59e0b" }} aria-hidden="true" />
                      <span>Robot V lưu ý</span>
                    </>
                  ) : isSleeping ? (
                    <>
                      <span className="buddy-robot-dot" style={{ background: "#818cf8" }} aria-hidden="true" />
                      <span>Robot V đang ngủ</span>
                    </>
                  ) : overdueCount > 0 && !isUnread ? (
                    <>
                      <AlertTriangle size={14} style={{ color: "#ef4444" }} aria-hidden="true" />
                      <span>Cảnh báo quá hạn</span>
                    </>
                  ) : isUnread ? (
                    <>
                      <span className="buddy-robot-dot" aria-hidden="true" />
                      <span>Robot V nhắn bạn</span>
                    </>
                  ) : (
                    <>
                      <span className="buddy-robot-dot" aria-hidden="true" />
                      <span>Robot V nhắc việc</span>
                    </>
                  )}
                </span>
                <button
                  type="button"
                  className="buddy-bubble-close"
                  onClick={(e) => {
                    e.stopPropagation();
                    if (activeReaction) setActiveReaction(null);
                    else if (isUnread) handleDismiss(e);
                    else setDismissedOverdue(true);
                  }}
                  aria-label="Đóng thông báo"
                >
                  <X size={14} />
                </button>
              </div>
              <p className="buddy-bubble-content">
                {activeReaction?.bubbleText
                  ? activeReaction.bubbleText
                  : isSleeping
                    ? "Khò khò... zZZ (Rê chuột vào mình để đánh thức nhé!)"
                    : isUnread && latestMessage
                      ? latestMessage.content
                      : overdueCount > 0 && !dismissedOverdue
                        ? `Nhiệm vụ "${overdueItems[0]?.title}" đang quá hạn. Hãy mở ra hoàn thành sớm nhé!`
                        : "Mình luôn sẵn sàng giải đáp mọi thắc mắc onboarding của bạn!"}
              </p>
              <div className="buddy-bubble-footer-actions">
                {overdueCount > 0 && overdueItems[0] && !activeReaction && !isSleeping && (
                  <Link
                    href={`/me/checklist/${overdueItems[0].id}`}
                    className="buddy-bubble-quick-link"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <span>Mở việc này</span>
                    <ArrowRight size={11} aria-hidden="true" />
                  </Link>
                )}
                <span className="buddy-bubble-action">
                  Hỏi Robot V
                  <ArrowRight size={12} aria-hidden="true" />
                </span>
              </div>
            </div>
          )}

          {/* Nhân vật Robot V kích thước to, sinh động */}
          <div className="robot-v-character">
            {/* Hiệu ứng tung hoa / confetti ăn mừng khi hoàn thành nhiệm vụ */}
            {activeReaction?.confetti && (
              <div className="robot-confetti-container" aria-hidden="true">
                {[...Array(16)].map((_, i) => {
                  const angle = (i / 16) * 360;
                  const dist = 36 + (i % 3) * 18;
                  const tx = Math.cos((angle * Math.PI) / 180) * dist;
                  const ty = Math.sin((angle * Math.PI) / 180) * dist - 25;
                  const colors = ["#38bdf8", "#10b981", "#a855f7", "#f59e0b", "#ec4899", "#3b82f6"];
                  return (
                    <span
                      key={i}
                      className="robot-confetti-piece"
                      style={
                        {
                          "--tx": `${tx}px`,
                          "--ty": `${ty}px`,
                          "--rot": `${(i % 2 === 0 ? 1 : -1) * 360}deg`,
                          backgroundColor: colors[i % colors.length],
                          left: "50%",
                          top: "50%",
                          animationDelay: `${(i % 4) * 0.05}s`,
                        } as React.CSSProperties
                      }
                    />
                  );
                })}
              </div>
            )}

            {(isUnread || overdueCount > 0) && (
              <span
                className={`robot-v-unread-dot ${overdueCount > 0 && !isUnread ? "dot-warning" : ""}`}
                aria-label={overdueCount > 0 ? "Có nhiệm vụ quá hạn" : "Có tin nhắn mới"}
              />
            )}
            <RobotV
              size={ROBOT_SIZE}
              variant={variant}
              animated={true}
              withSignal={isUnread || overdueCount > 0 || Boolean(activeReaction)}
            />
          </div>

          {/* Nút bấm trạng thái thông minh đặt ngay dưới chân robot */}
          <div className={`robot-v-launcher-pill ${pillClass}`}>
            <span className="robot-v-pill-text">{pillText}</span>
            <Move size={11} className="robot-v-drag-icon" aria-hidden="true" />
          </div>
        </div>
      )}


      {/* Cửa sổ Modal chat toàn diện với Robot V (Buddy) */}
      <Modal
        open={open}
        modal={false}
        title={
          <div className="buddy-chat-modal-title">
            <RobotV
              size={48}
              variant={variant}
              animated={true}
              withSignal={isUserTyping || Boolean(activeReaction)}
            />
            <div>
              <div className="buddy-chat-modal-name">Robot V · Trợ lý AI Onboarding</div>
              <div className="buddy-chat-modal-status">
                <span className="buddy-status-indicator" />
                {isUserTyping
                  ? "Đang lắng nghe câu hỏi của bạn..."
                  : activeReaction?.variant === "thinking"
                    ? "Đang tra cứu tài liệu onboarding..."
                    : activeReaction?.variant === "happy"
                      ? "Sẵn sàng hỗ trợ bạn tiếp!"
                      : activeReaction?.variant === "success"
                        ? "Chúc mừng bạn đã hoàn thành nhiệm vụ!"
                        : activeReaction?.variant === "confused"
                          ? "Hãy chụp ảnh tài liệu rõ nét nhé!"
                          : "Trực tuyến · Sẵn sàng giải đáp"}
              </div>
            </div>
          </div>
        }
        className="buddy-chat-dialog"
        onClose={() => setOpen(false)}
      >
        <BuddyChat />
        <p className="buddy-window-footer">
          Cần người hỗ trợ?{" "}
          <Link href="/me/contacts" onClick={() => setOpen(false)}>
            Liên hệ HR
          </Link>
        </p>
      </Modal>
    </>
  );
}
