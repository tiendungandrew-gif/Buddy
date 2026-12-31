// Dựa trên ý tưởng timeline cuộn ngang của Hyperiux Vault (vault.hyperiux.com),
// viết lại cho lộ trình onboarding: mỗi mốc chạy tới đâu thì sổ ra các mục
// cần làm ở đó.
"use client";

import {
  type CSSProperties,
  useLayoutEffect,
  useRef,
  useSyncExternalStore,
} from "react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { SplitText } from "gsap/SplitText";

if (typeof window !== "undefined") {
  gsap.registerPlugin(ScrollTrigger, SplitText);
}

/* Bản rút gọn của useGSAP trong @gsap/react, để khỏi thêm một dependency nữa.
   Một gsap.context sống theo vòng đời component; callback được add lại khi
   dependencies đổi; context chỉ revert khi unmount. Callback có thể trả về
   hàm dọn dẹp riêng, chạy trước lần add kế tiếp và khi unmount. */
function useGSAP(
  callback: () => void | (() => void),
  options?: {
    dependencies?: unknown[];
    scope?: { current: Element | null } | Element | null;
  },
) {
  const deps = options?.dependencies ?? [];
  const scope = options?.scope;
  const ctxRef = useRef<gsap.Context | null>(null);
  const cleanupRef = useRef<(() => void) | undefined>(undefined);

  useLayoutEffect(() => {
    const el =
      scope && typeof scope === "object" && "current" in scope
        ? scope.current
        : (scope as Element | null);
    ctxRef.current = gsap.context(() => {}, el ?? undefined);
    return () => {
      cleanupRef.current?.();
      cleanupRef.current = undefined;
      ctxRef.current?.revert();
      ctxRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useLayoutEffect(() => {
    if (!ctxRef.current) return;
    cleanupRef.current?.();
    const ret = ctxRef.current.add(callback);
    cleanupRef.current = typeof ret === "function" ? ret : undefined;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
}

/* ── Media queries ─────────────────────────────────────────────────────── */

function useMediaQuery(query: string, serverValue = false) {
  const subscribe = (cb: () => void) => {
    if (typeof window === "undefined") return () => {};
    const mql = window.matchMedia(query);
    mql.addEventListener("change", cb);
    return () => mql.removeEventListener("change", cb);
  };
  return useSyncExternalStore(
    subscribe,
    () => (typeof window === "undefined" ? serverValue : (window.matchMedia?.(query)?.matches ?? serverValue)),
    () => serverValue,
  );
}

/* ── Dữ liệu ───────────────────────────────────────────────────────────── */

/** ☑ xong · ☐ tự làm được · ⏳ chờ hệ thống hoặc người duyệt */
export type TimelineItemStatus = "done" | "todo" | "waiting";

export type TimelineEntry = {
  id: string;
  label: string;
  status: TimelineItemStatus;
  /** Ví dụ "hạn 25/09" hoặc "chờ IT 26h" */
  meta?: string;
  required?: boolean;
};

export type TimelineMilestone = {
  id: string;
  /** Mốc thời gian, ví dụ "18/09/2026" hoặc "Ngày 1" */
  eyebrow: string;
  title: string;
  summary: string;
  /** Các mục sổ ra khi mốc này chạy tới giữa màn hình */
  entries: TimelineEntry[];
};

export type TimelineProps = {
  milestones: TimelineMilestone[];
  title?: string;
  periodLabel?: string;
  /** Dòng phụ dưới tiêu đề, ví dụ tiến độ "8/19 mục bắt buộc" */
  caption?: string;
  textColor?: string;
  mutedTextColor?: string;
  activeColor?: string;
  backgroundColor?: string;
  imageUrl?: string;
  imageAlt?: string;
  /** Thời lượng hiệu ứng hiện chữ, tính bằng giây. */
  duration?: number;
  /** Khoảng trống phía trên khi shell có header dính. */
  stickyTop?: string;
  /** Chiều cao khung ghim; trừ đi header và thanh điều hướng của shell. */
  viewportHeight?: string;
};

const MARK: Record<TimelineItemStatus, string> = {
  done: "☑",
  todo: "☐",
  waiting: "⏳",
};

const MARK_COLOR: Record<TimelineItemStatus, string> = {
  done: "var(--ok)",
  todo: "var(--ink-3)",
  waiting: "var(--wait)",
};

export default function Timeline({
  milestones,
  title = "Lộ trình onboarding",
  periodLabel = "90 ngày đầu",
  caption,
  textColor = "var(--ink)",
  mutedTextColor = "var(--ink-3)",
  activeColor = "var(--brand)",
  backgroundColor = "var(--paper)",
  imageUrl,
  imageAlt = "",
  duration = 1.2,
  stickyTop = "0px",
  viewportHeight = "100svh",
}: TimelineProps) {
  const sectionRef = useRef<HTMLElement>(null);
  const trackRef = useRef<HTMLDivElement>(null);

  const reducedMotion = useMediaQuery("(prefers-reduced-motion: reduce)");
  const isWide = useMediaQuery("(min-width: 768px)");
  // Điện thoại là thiết bị chính của nhân viên tuần đầu: ở đó dựng bản dọc,
  // không ghim màn hình và không cuộn ngang.
  const horizontal = isWide && !reducedMotion;

  const normalizedDuration = Math.max(0.2, duration);

  const sectionStyle: CSSProperties = { color: textColor, backgroundColor };
  const accentStyle: CSSProperties = { backgroundColor: activeColor };
  const mutedStyle: CSSProperties = { color: mutedTextColor };

  useGSAP(() => {
    const section = sectionRef.current;
    const track = trackRef.current;
    if (!section || !track || !horizontal) return;

    // Chiều dài phần cuộn ngang đo từ nội dung thật, không phụ thuộc số mốc.
    const overflow = () => Math.max(0, track.scrollWidth - window.innerWidth);
    const pinHeight = () => section.firstElementChild?.clientHeight ?? window.innerHeight;
    const setHeight = () => {
      section.style.height = `${pinHeight() + overflow()}px`;
    };
    setHeight();

    const slide = gsap.to(track, {
      x: () => -overflow(),
      ease: "none",
      scrollTrigger: {
        trigger: section,
        start: "top top",
        end: "bottom bottom",
        scrub: true,
        invalidateOnRefresh: true,
      },
    });

    // Trục ngang vẽ dần theo tiến độ cuộn.
    const axis = gsap.fromTo(
      ".ob-axis",
      { scaleX: 0 },
      {
        scaleX: 1,
        ease: "none",
        transformOrigin: "left center",
        scrollTrigger: {
          trigger: section,
          start: "top top",
          end: "bottom bottom",
          scrub: true,
          invalidateOnRefresh: true,
        },
      },
    );

    const onResize = () => {
      setHeight();
      ScrollTrigger.refresh();
    };
    window.addEventListener("resize", onResize);

    return () => {
      window.removeEventListener("resize", onResize);
      slide.scrollTrigger?.kill();
      axis.scrollTrigger?.kill();
      section.style.height = "";
    };
  }, { dependencies: [horizontal], scope: sectionRef });

  useGSAP(() => {
    const section = sectionRef.current;
    if (!section || !horizontal) return;

    const splits: SplitText[] = [];

    milestones.forEach((m, index) => {
      gsap.set(`.ob-stem-${m.id}`, {
        scaleY: 0,
        transformOrigin: index % 2 === 0 ? "bottom center" : "top center",
      });
      gsap.set(`.ob-dot-${m.id}`, { scale: 0 });

      // Chỉ tách dòng, không tách ký tự: chữ tiếng Việt có dấu tách ký tự dễ vỡ.
      // Và chỉ tách đúng tiêu đề: SplitText gắn aria-hidden lên mọi thứ nó chạm,
      // tách cả khối thì trình đọc màn hình mất cấp heading và đọc dính chữ.
      const heading = new SplitText(`.ob-title-${m.id}`, {
        type: "lines",
        mask: "lines",
      });
      splits.push(heading);
      gsap.set(heading.lines, { yPercent: 110 });
      gsap.set(`.ob-meta-${m.id}`, { y: 14, opacity: 0 });
      gsap.set(`.ob-entry-${m.id}`, { y: 14, opacity: 0 });

      // Cửa sổ kích hoạt của từng mốc, chia đều trên chiều dài cuộn.
      const span = milestones.length > 1 ? 74 / milestones.length : 74;
      const start = 8 + (74 - span) * (index / Math.max(1, milestones.length - 1));

      gsap
        .timeline({
          scrollTrigger: {
            trigger: section,
            start: `${start.toFixed(1)}% 30%`,
            end: `${(start + span).toFixed(1)}% 50%`,
            scrub: true,
            invalidateOnRefresh: true,
          },
        })
        .to(`.ob-dot-${m.id}`, { scale: 1, duration: normalizedDuration * 0.3 })
        .to(
          `.ob-stem-${m.id}`,
          { scaleY: 1, duration: normalizedDuration * 0.4 },
          "<",
        )
        .fromTo(
          heading.lines,
          { yPercent: 110 },
          {
            yPercent: 0,
            duration: normalizedDuration,
            stagger: 0.04,
            ease: "power2.out",
          },
          "<0.1",
        )
        .fromTo(
          `.ob-meta-${m.id}`,
          { y: 14, opacity: 0 },
          {
            y: 0,
            opacity: 1,
            duration: normalizedDuration * 0.7,
            stagger: 0.06,
            ease: "power2.out",
          },
          "<0.1",
        )
        // Các mục cần làm sổ ra sau khi tiêu đề đã hiện.
        .fromTo(
          `.ob-entry-${m.id}`,
          { y: 14, opacity: 0 },
          {
            y: 0,
            opacity: 1,
            duration: normalizedDuration * 0.7,
            stagger: 0.06,
            ease: "power2.out",
          },
          "<0.25",
        );
    });

    return () => {
      splits.forEach((s) => s.revert());
    };
  }, { dependencies: [horizontal, normalizedDuration, milestones], scope: sectionRef });

  if (!horizontal) {
    return (
      <TimelineList
        milestones={milestones}
        title={title}
        periodLabel={periodLabel}
        caption={caption}
        sectionStyle={sectionStyle}
        accentStyle={accentStyle}
        mutedStyle={mutedStyle}
      />
    );
  }

  return (
    <section ref={sectionRef} className="relative w-full" style={sectionStyle}>
      <div
        className="sticky w-full overflow-hidden"
        style={{ top: stickyTop, height: viewportHeight }}
      >
        <div
          ref={trackRef}
          className="flex h-full w-max items-center gap-[4vw] px-[4vw] py-[5vh]"
        >
          {/* Bảng mở đầu: ảnh, tên lộ trình, tiến độ */}
          <div className="flex h-full w-[26vw] shrink-0 flex-col justify-end gap-[1.5vw]">
            {imageUrl && (
              <div className="min-h-0 flex-1 overflow-hidden rounded-xl">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={imageUrl}
                  alt={imageAlt}
                  draggable={false}
                  className="h-full w-full object-cover"
                />
              </div>
            )}
            <div>
              <p className="eyebrow">{periodLabel}</p>
              <h2 className="mt-1 font-bold leading-[1.05] text-[clamp(1.5rem,2.4vw,3rem)] tracking-tight">
                {title}
              </h2>
              {caption && (
                <p className="tnum mt-1.5 text-[clamp(0.75rem,0.95vw,1rem)]" style={mutedStyle}>
                  {caption}
                </p>
              )}
              <p className="mt-3 text-[clamp(0.7rem,0.8vw,0.875rem)]" style={mutedStyle}>
                Cuộn xuống để đi hết lộ trình →
              </p>
            </div>
          </div>

          {/* Lưới hai hàng: mốc chẵn nằm trên trục, mốc lẻ nằm dưới */}
          <div className="relative grid h-full shrink-0 auto-cols-[30vw] grid-flow-col grid-rows-2 gap-x-[4vw]">
            <div
              aria-hidden
              className="ob-axis absolute left-0 right-0 top-1/2 h-px"
              style={accentStyle}
            />

            {milestones.map((m, index) => {
              const top = index % 2 === 0;
              return (
                <article
                  key={m.id}
                  // Mỗi mốc một cột riêng; chỉ định tường minh, nếu không
                  // grid-flow-col sẽ dồn hai mốc vào cùng một cột.
                  style={{ gridRow: top ? 1 : 2, gridColumn: index + 1 }}
                  className={`relative flex flex-col ${top ? "justify-end pb-[3.5vw]" : "justify-start pt-[3.5vw]"}`}
                >
                  {/* Cuống nối nội dung xuống (hoặc lên) trục, chấm nằm trên trục */}
                  <span
                    aria-hidden
                    className={`ob-stem-${m.id} absolute left-0 h-[3.5vw] w-px ${top ? "bottom-0" : "top-0"}`}
                    style={accentStyle}
                  />
                  <span
                    aria-hidden
                    className={`ob-dot-${m.id} absolute left-0 size-[0.75vw] -translate-x-1/2 rounded-full ${
                      top ? "bottom-0 translate-y-1/2" : "top-0 -translate-y-1/2"
                    }`}
                    style={accentStyle}
                  />

                  <div className={`pl-[1.5vw] ${top ? "" : "order-2"}`}>
                    <div>
                      <p className={`ob-meta-${m.id} eyebrow`}>{m.eyebrow}</p>
                      <h3
                        className={`ob-title-${m.id} mt-1 font-bold leading-none text-[clamp(1.25rem,1.9vw,2.5rem)] tracking-tight`}
                      >
                        {m.title}
                      </h3>
                      <p
                        className={`ob-meta-${m.id} mt-1.5 max-w-[24vw] leading-snug text-[clamp(0.8rem,1vw,1.0625rem)]`}
                        style={mutedStyle}
                      >
                        {m.summary}
                      </p>
                    </div>

                    <ul className="mt-[1.2vw] space-y-[0.5vw]">
                      {m.entries.map((e) => (
                        <li
                          key={e.id}
                          className={`ob-entry-${m.id} flex items-baseline gap-[0.6vw] leading-snug text-[clamp(0.8rem,0.95vw,1rem)]`}
                        >
                          <span aria-hidden style={{ color: MARK_COLOR[e.status] }}>
                            {MARK[e.status]}
                          </span>
                          <span className={e.status === "done" ? "line-through opacity-60" : ""}>
                            {e.label}
                            {e.meta && (
                              <span className="tnum ml-[0.4vw] text-[clamp(0.7rem,0.8vw,0.875rem)]" style={mutedStyle}>
                                {e.meta}
                              </span>
                            )}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>
                </article>
              );
            })}
          </div>
        </div>
      </div>
    </section>
  );
}

/** Bản dọc cho điện thoại và cho người bật giảm chuyển động. Cùng nội dung. */
function TimelineList({
  milestones,
  title,
  periodLabel,
  caption,
  sectionStyle,
  accentStyle,
  mutedStyle,
}: {
  milestones: TimelineMilestone[];
  title: string;
  periodLabel: string;
  caption?: string;
  sectionStyle: CSSProperties;
  accentStyle: CSSProperties;
  mutedStyle: CSSProperties;
}) {
  return (
    <section className="w-full" style={sectionStyle}>
      <header>
        <p className="eyebrow">{periodLabel}</p>
        <h2 className="mt-1 text-xl font-bold tracking-tight">{title}</h2>
        {caption && (
          <p className="tnum mt-0.5 text-sm" style={mutedStyle}>
            {caption}
          </p>
        )}
      </header>

      <ol className="mt-4">
        {milestones.map((m, index) => (
          <li key={m.id} className="relative flex gap-3.5 pb-6 last:pb-0">
            <span aria-hidden className="relative flex w-3 shrink-0 justify-center">
              <span className="mt-1.5 size-3 rounded-full" style={accentStyle} />
              {index < milestones.length - 1 && (
                <span
                  className="absolute top-5 bottom-[-1.5rem] w-px opacity-40"
                  style={accentStyle}
                />
              )}
            </span>

            <div className="min-w-0 flex-1">
              <p className="eyebrow">{m.eyebrow}</p>
              <h3 className="mt-0.5 text-base font-bold leading-tight">{m.title}</h3>
              <p className="mt-1 text-sm leading-snug" style={mutedStyle}>
                {m.summary}
              </p>

              <ul className="mt-2.5 space-y-1.5">
                {m.entries.map((e) => (
                  <li key={e.id} className="flex items-baseline gap-2 text-sm leading-snug">
                    <span aria-hidden style={{ color: MARK_COLOR[e.status] }}>
                      {MARK[e.status]}
                    </span>
                    <span className={e.status === "done" ? "line-through opacity-60" : ""}>
                      {e.label}
                      {e.meta && (
                        <span className="tnum ml-1.5 text-xs" style={mutedStyle}>
                          {e.meta}
                        </span>
                      )}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}
