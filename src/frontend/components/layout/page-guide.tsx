"use client";

import { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, CircleHelp } from "lucide-react";
import { Modal } from "@/components/ui/modal";
import type { PageGuide } from "@/lib/page-guides";
import { DashboardTour } from "./dashboard-tour";

export function PageGuideButton({ guide, storageKey }: { guide: PageGuide; storageKey: string }) {
  const [step, setStep] = useState<number | null>(null);
  const [prompt, setPrompt] = useState(false);
  const last = step === guide.steps.length - 1;

  useEffect(() => {
    if (!guide.tour) return;
    const timer = setTimeout(() => {
      try { setPrompt(sessionStorage.getItem(storageKey) !== "seen"); }
      catch { setPrompt(true); }
    }, 0);
    return () => clearTimeout(timer);
  }, [guide, storageKey]);

  function dismissPrompt() {
    setPrompt(false);
    try { sessionStorage.setItem(storageKey, "seen"); }
    catch { /* Storage can be unavailable; the tour remains usable. */ }
  }

  function start() {
    dismissPrompt();
    setStep(0);
  }

  return (
    <>
      <button
        type="button"
        className="button secondary small page-guide-trigger"
        aria-label="Hướng dẫn thao tác trang này"
        aria-haspopup="dialog"
        onClick={start}
      >
        <CircleHelp size={18} aria-hidden="true" />
        <span>Hướng dẫn</span>
      </button>
      <Modal title="Bạn có cần hướng dẫn không?" open={prompt} onClose={dismissPrompt}>
        <div className="page-guide-content"><p>Buddy sẽ chỉ ngay trên dashboard từng khu vực quan trọng, giải thích chức năng và hướng dẫn bạn bấm thử.</p></div>
        <div className="page-guide-actions">
          <button type="button" className="button secondary" onClick={dismissPrompt}>Bỏ qua</button>
          <button type="button" className="button primary" onClick={start}>Có, hướng dẫn tôi <ArrowRight size={16} aria-hidden="true" /></button>
        </div>
        <p className="page-guide-note">Bạn luôn có thể xem lại bằng nút Hướng dẫn.</p>
      </Modal>
      {guide.tour && step !== null && <DashboardTour steps={guide.tour} onClose={() => setStep(null)} />}
      <Modal title={`Hướng dẫn · ${guide.title}`} open={!guide.tour && step !== null} onClose={() => setStep(null)}>
        {step !== null && <>
          <div className="page-guide-content" aria-live="polite" aria-atomic="true">
            <p className="page-guide-count">Bước {step + 1} / {guide.steps.length}</p>
            <p>{guide.steps[step]}</p>
          </div>
          <div className="page-guide-actions">
            <button
              type="button"
              className="button secondary"
              disabled={step === 0}
              onClick={() => setStep(step - 1)}
            >
              <ArrowLeft size={16} aria-hidden="true" />
              Quay lại
            </button>
            <button
              type="button"
              className="button primary"
              onClick={() => setStep(last ? null : step + 1)}
            >
              {last ? "Đã hiểu" : "Tiếp theo"}
              {!last && <ArrowRight size={16} aria-hidden="true" />}
            </button>
          </div>
          <p className="page-guide-note">Đóng để thực hiện trên trang. Bạn có thể mở lại hướng dẫn bất cứ lúc nào.</p>
        </>}
      </Modal>
    </>
  );
}
