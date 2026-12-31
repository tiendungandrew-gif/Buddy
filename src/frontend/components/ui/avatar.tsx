"use client";

import Image from "next/image";
import { useState } from "react";

export function Avatar({
  name,
  color = "mint",
  src,
}: {
  name: string;
  color?: string;
  src?: string;
}) {
  const [failedSrc, setFailedSrc] = useState<string | null>(null);
  const initials = name
    .trim()
    .split(/\s+/)
    .slice(-2)
    .map((part) => part[0])
    .join("");
  return (
    <span className={`avatar ${color}`} aria-hidden="true">
      {src && src !== failedSrc ? (
        <Image unoptimized src={src} alt="" width={60} height={60}
          style={{ position: "absolute", inset: 0, display: "block", width: "100%", height: "100%", objectFit: "cover", borderRadius: "inherit" }}
          onError={() => setFailedSrc(src)} />
      ) : initials}
    </span>
  );
}
