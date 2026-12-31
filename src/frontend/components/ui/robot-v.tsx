"use client";

import React, { useState } from "react";

export type RobotVVariant =
  | "hello"
  | "idle"
  | "idle_clean"
  | "excited"
  | "happy"
  | "thinking"
  | "success"
  | "listening"
  | "responding"
  | "typing"
  | "loading"
  | "wakeup"
  | "sleep"
  | "confused"
  | "error"
  | "sad"
  | "static";

type RobotVProps = {
  size?: number;
  className?: string;
  variant?: RobotVVariant;
  animated?: boolean;
  withSignal?: boolean;
};

/**
 * Mascot Robot V Pixel Art từ bộ animation Aseprite trong folder `robot_v`.
 * Hiển thị chính xác nhân vật Robot V với tai nghe, ăng-ten, mắt phát sáng và chữ V tím đặc trưng.
 */
export function RobotV({
  size = 48,
  className = "",
  variant = "hello",
  animated = true,
  withSignal = false,
}: RobotVProps) {
  const [hasError, setHasError] = useState(false);

  const imgSrc =
    variant === "static"
      ? "/robot_v/robot_v_base_preview_8x.png"
      : `/robot_v/gifs/${variant}_4x.gif`;

  return (
    <div
      className={`robot-v-container ${animated ? "robot-v-animated" : ""} ${className}`}
      style={{
        width: size,
        height: size,
        display: "inline-flex",
        alignItems: "center",
        justifyContent: "center",
        position: "relative",
      }}
      aria-hidden="true"
    >
      {/* Sóng phát tín hiệu radar khi có thông báo */}
      {withSignal && <span className="robot-v-signal-pulse" />}

      {!hasError ? (
        <img
          src={imgSrc}
          alt="Robot V"
          width={size}
          height={size}
          draggable={false}
          onError={() => setHasError(true)}
          style={{
            width: size,
            height: size,
            objectFit: "contain",
            imageRendering: "pixelated",
            filter: "drop-shadow(0 4px 10px rgba(56, 189, 248, 0.3))",
            pointerEvents: "none",
            userSelect: "none",
          }}
        />
      ) : (
        /* Fallback SVG vector nếu ảnh gif chưa nạp */
        <svg viewBox="0 0 100 100" width={size} height={size} fill="none" style={{ pointerEvents: "none", userSelect: "none" }}>
          <circle cx="50" cy="11" r="5" fill="#38bdf8" />
          <rect x="48" y="11" width="4" height="12" fill="#94a3b8" />
          <rect x="14" y="22" width="72" height="60" rx="24" fill="#ffffff" stroke="#cbd5e1" strokeWidth="3" />
          <path d="M 40 26 L 47 26 L 50 34 L 53 26 L 60 26 L 52 38 L 48 38 Z" fill="#a855f7" />
          <rect x="24" y="42" width="52" height="30" rx="12" fill="#0f172a" />
          <rect x="33" y="50" width="12" height="14" rx="6" fill="#38bdf8" />
          <rect x="55" y="50" width="12" height="14" rx="6" fill="#38bdf8" />
        </svg>
      )}
    </div>
  );
}
