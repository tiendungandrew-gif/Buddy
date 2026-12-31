"use client";

import type { RobotVVariant } from "@/components/ui/robot-v";

export type RobotReaction = {
  variant: RobotVVariant;
  bubbleText?: string;
  durationMs?: number;
  confetti?: boolean;
};

const REACTION_EVENT = "robot_v:reaction";
const TYPING_EVENT = "robot_v:typing";

/** Phát tín hiệu cảm xúc cho Robot V */
export function emitRobotReaction(reaction: RobotReaction) {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent(REACTION_EVENT, { detail: reaction }));
}

/** Phát tín hiệu khi người dùng bắt đầu / dừng gõ tin nhắn */
export function emitRobotTyping(isTyping: boolean) {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent(TYPING_EVENT, { detail: { isTyping } }));
}

/** Lắng nghe các phản ứng cảm xúc của Robot V */
export function subscribeRobotReaction(listener: (reaction: RobotReaction) => void): () => void {
  if (typeof window === "undefined") return () => {};
  const handler = (e: Event) => {
    const detail = (e as CustomEvent<RobotReaction>).detail;
    if (detail) listener(detail);
  };
  window.addEventListener(REACTION_EVENT, handler);
  return () => window.removeEventListener(REACTION_EVENT, handler);
}

/** Lắng nghe trạng thái gõ tin nhắn */
export function subscribeRobotTyping(listener: (isTyping: boolean) => void): () => void {
  if (typeof window === "undefined") return () => {};
  const handler = (e: Event) => {
    const detail = (e as CustomEvent<{ isTyping: boolean }>).detail;
    if (typeof detail?.isTyping === "boolean") listener(detail.isTyping);
  };
  window.addEventListener(TYPING_EVENT, handler);
  return () => window.removeEventListener(TYPING_EVENT, handler);
}

/** Kích hoạt Robot V vui mừng khi hoàn thành nhiệm vụ */
export function emitRobotTaskCompleted(taskTitle?: string) {
  emitRobotReaction({
    variant: "success",
    bubbleText: taskTitle
      ? `🎉 Tuyệt vời! Bạn vừa hoàn thành: "${taskTitle}"`
      : "🎉 Hoan hô! Bạn vừa hoàn thành một nhiệm vụ!",
    durationMs: 6500,
    confetti: true,
  });
}

/** Kích hoạt Robot V bối rối / cảnh báo khi OCR hoặc tải ảnh bị lỗi */
export function emitRobotOcrError(customMessage?: string) {
  emitRobotReaction({
    variant: "confused",
    bubbleText: customMessage || "Ảnh hơi mờ hoặc sai định dạng, bạn thử chụp lại góc thẳng và đủ sáng hơn nhé!",
    durationMs: 7000,
    confetti: false,
  });
}
