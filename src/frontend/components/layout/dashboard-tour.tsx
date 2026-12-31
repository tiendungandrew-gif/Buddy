"use client";

import { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ArrowLeft, ArrowRight, MousePointer2, X } from "lucide-react";
import { positionTour, type TourStep } from "@/lib/page-guides";

const focusable = 'a[href], button:not(:disabled), input:not(:disabled), summary, [tabindex="0"]';

export function DashboardTour({ steps, onClose }: {
  steps: readonly TourStep[];
  onClose: () => void;
}) {
  const [index, setIndex] = useState(0);
  const [layout, setLayout] = useState<(ReturnType<typeof positionTour> & { missing: boolean }) | null>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const descriptionId = useId();
  const current = steps[index];
  const last = index === steps.length - 1;

  useEffect(() => {
    const previousFocus = document.activeElement;
    return () => {
      if (previousFocus instanceof HTMLElement && previousFocus.isConnected)
        previousFocus.focus({ preventScroll: true });
    };
  }, []);

  useEffect(() => {
    const target = document.querySelector<HTMLElement>(current.target);
    const description = target?.getAttribute("aria-describedby");
    target?.classList.add("guided-tour-target");
    target?.setAttribute("aria-describedby", `${description ?? ""} ${descriptionId}`.trim());
    if (target && getComputedStyle(target).position !== "fixed") {
      const details = target.closest("details");
      if (details && !target.matches("summary")) details.open = true;
      target.scrollIntoView({ block: "center", inline: "nearest", behavior: "instant" });
    }
    let frame = 0;
    let activationFrame = 0;
    let focusFrame = 0;
    function update() {
      const bounds = target?.getBoundingClientRect();
      const missing = !bounds?.width || !bounds.height || Boolean(target?.closest("details:not([open])") && !target.matches("summary"));
      const viewport = { width: window.innerWidth, height: window.innerHeight };
      const panel = panelRef.current?.getBoundingClientRect();
      if (!panel) return;
      setLayout({ ...positionTour({
        target: missing ? { top: 0, left: 8, width: 0, height: 0 } : bounds,
        viewport,
        panel,
      }), missing });
    }
    function schedule() {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(update);
    }
    function activate(event: MouseEvent) {
      const control = event.target instanceof Element ? event.target.closest('a[href], [aria-haspopup="dialog"]') : null;
      if (control) onClose();
      else if (current.action === "click") {
        if (last) onClose();
        else activationFrame = requestAnimationFrame(() => setIndex((value) => value + 1));
      }
    }
    function handleKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
      }
      if (event.key !== "Tab") return;
      const controls = [
        ...(target?.matches(focusable) ? [target] : []),
        ...Array.from(target?.querySelectorAll<HTMLElement>(focusable) ?? []),
        ...Array.from(panelRef.current?.querySelectorAll<HTMLElement>(focusable) ?? []),
      ].filter((element) => element.getClientRects().length > 0);
      if (!controls.length) return;
      const position = controls.indexOf(document.activeElement as HTMLElement);
      const next = event.shiftKey ? position - 1 : position + 1;
      event.preventDefault();
      controls[(next + controls.length) % controls.length].focus({ preventScroll: true });
    }
    const observer = new ResizeObserver(schedule);
    if (target) observer.observe(target);
    if (panelRef.current) observer.observe(panelRef.current);
    target?.addEventListener("click", activate);
    window.addEventListener("scroll", schedule, true);
    window.addEventListener("resize", schedule);
    document.addEventListener("keydown", handleKey);
    document.addEventListener("toggle", schedule, true);
    schedule();
    focusFrame = requestAnimationFrame(() => {
      focusFrame = requestAnimationFrame(() => panelRef.current?.focus({ preventScroll: true }));
    });
    return () => {
      cancelAnimationFrame(frame);
      cancelAnimationFrame(activationFrame);
      cancelAnimationFrame(focusFrame);
      observer.disconnect();
      target?.classList.remove("guided-tour-target");
      if (description === null) target?.removeAttribute("aria-describedby");
      else if (description !== undefined) target?.setAttribute("aria-describedby", description);
      target?.removeEventListener("click", activate);
      window.removeEventListener("scroll", schedule, true);
      window.removeEventListener("resize", schedule);
      document.removeEventListener("keydown", handleKey);
      document.removeEventListener("toggle", schedule, true);
    };
  }, [current, descriptionId, last, onClose]);

  const rect = layout?.spotlight;
  return createPortal(
    <>
      {layout && rect && !layout.missing && <>
        <div className="tour-mask" style={{ inset: `0 0 auto 0`, height: rect.top }} aria-hidden="true" />
        <div className="tour-mask" style={{ top: rect.top, left: 0, width: rect.left, height: rect.height }} aria-hidden="true" />
        <div className="tour-mask" style={{ top: rect.top, left: rect.left + rect.width, right: 0, height: rect.height }} aria-hidden="true" />
        <div className="tour-mask" style={{ top: rect.top + rect.height, left: 0, right: 0, bottom: 0 }} aria-hidden="true" />
        <div className="tour-spotlight" style={rect} aria-hidden="true" />
        {current.action === "click" && <div className="tour-click-cue" aria-hidden="true" style={{
          top: rect.top >= 46 ? rect.top - 38 : rect.top + rect.height + 8,
          left: layout.panel.left,
        }}><MousePointer2 size={17} /> Hãy bấm vào đây</div>}
      </>}
      <div
        ref={panelRef}
        className="tour-panel"
        role="dialog"
        aria-labelledby={titleId}
        aria-describedby={descriptionId}
        tabIndex={-1}
        style={{ ...layout?.panel, visibility: layout ? "visible" : "hidden" }}
      >
        <div className="tour-panel-heading">
          <span>Bước {index + 1} / {steps.length}</span>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Kết thúc hướng dẫn"><X size={19} /></button>
        </div>
        <div aria-live="polite" aria-atomic="true">
          <h2 id={titleId}>{current.title}</h2>
          <p id={descriptionId}>{layout?.missing ? "Phần này hiện chưa hiển thị trên trang. Bạn có thể tiếp tục bước sau hoặc kết thúc hướng dẫn." : current.description}</p>
        </div>
        {current.action === "click" && !layout?.missing && <p className="tour-action-hint"><MousePointer2 size={16} aria-hidden="true" /> Bấm trực tiếp vào vùng được viền sáng để tiếp tục.</p>}
        <div className="tour-panel-actions">
          <button type="button" className="button secondary" disabled={index === 0} onClick={() => setIndex(index - 1)}><ArrowLeft size={15} aria-hidden="true" />Quay lại</button>
          {current.action !== "click" || layout?.missing
            ? <button type="button" className="button primary" onClick={() => last ? onClose() : setIndex(index + 1)}>{last ? "Hoàn tất" : "Tiếp theo"}<ArrowRight size={15} aria-hidden="true" /></button>
            : <button type="button" className="text-link" onClick={onClose}>Bỏ qua hướng dẫn</button>}
        </div>
      </div>
    </>, document.body,
  );
}
