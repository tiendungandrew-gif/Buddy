"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowRight, Check, ChevronLeft, ChevronRight, Flag, Sprout } from "lucide-react";
import { Logo } from "@/components/layout/logo";
import { Button } from "@/components/ui/button";
import { TextAnimate } from "@/components/ui/text-animate";
import { useReducedMotion } from "@/components/ui/text-animate-utils/use-reduced-motion";
import { useMe } from "@/lib/employee";
import { phaseGroups } from "@/lib/plan";
import { welcomePhotos } from "@/lib/welcome-photos";

const scenes = [
  { label: "Xin chào", duration: 6000, photo: welcomePhotos[0] },
  { label: "Chào mừng", duration: 8000, photo: welcomePhotos[1] },
  { label: "Hành trình", duration: 10000, photo: welcomePhotos[2] },
  { label: "Vì sao?", duration: 12000, photo: welcomePhotos[3] },
  { label: "Lộ trình của bạn", duration: 0, photo: welcomePhotos[4] },
];
const FINAL_SCENE = scenes.length - 1;

export function WelcomeIntro() {
  const { profile, items } = useMe();
  const phases = phaseGroups(items, profile?.start_date ?? "");
  const [scene, setScene] = useState(0);
  const [elapsed, setElapsed] = useState(0);
  const elapsedRef = useRef(0);
  const content = useRef<HTMLElement>(null);
  const reduced = useReducedMotion();
  // Mặc định mở chặng người mới đang ở, nhưng chỉ tính khi đã có hồ sơ: lần render đầu lộ trình
  // còn rỗng, nếu chốt vào state lúc đó thì mãi dừng ở chặng đầu. null = chưa ai chọn gì.
  const [chosenPhase, setChosenPhase] = useState<number | null>(null);
  const phaseIndex = chosenPhase ?? Math.max(0, phases.findIndex((entry) => entry.current));
  const phase = phases[phaseIndex] ?? phases[0];
  const firstName = profile?.full_name.split(" ").at(-1) ?? "bạn";
  const role = profile ? `${profile.position} · ${profile.department}` : "Nhân viên mới";

  const goToScene = useCallback((next: number) => {
    elapsedRef.current = 0;
    setElapsed(0);
    setScene(Math.max(0, Math.min(FINAL_SCENE, next)));
  }, []);

  useEffect(() => {
    if (scene === FINAL_SCENE || reduced) return;
    let frame = 0;
    let previous: number | null = null;
    const resetFrameTime = () => { previous = null; };
    const tick = (now: number) => {
      if (previous !== null && !document.hidden) elapsedRef.current += now - previous;
      previous = now;
      if (elapsedRef.current >= scenes[scene].duration) {
        goToScene(scene + 1);
        return;
      }
      setElapsed(elapsedRef.current);
      frame = requestAnimationFrame(tick);
    };
    document.addEventListener("visibilitychange", resetFrameTime);
    frame = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(frame);
      document.removeEventListener("visibilitychange", resetFrameTime);
    };
  }, [scene, reduced, goToScene]);

  useEffect(() => {
    if (scene > 0) content.current?.focus({ preventScroll: true });
  }, [scene]);

  const headings = [
    `Xin chào ${firstName}!`,
    "Chào mừng bạn\nđến với đại gia đình.",
    "90 ngày.\nTừng bước tự tin hơn.",
    "Mỗi bước đều\ncó một lý do.",
    "Một lộ trình. Từng bước đồng hành.",
  ];
  const descriptions = [
    "Một hành trình mới bắt đầu từ hôm nay.",
    "Thật vui vì bạn đã ở đây. Từ hôm nay, bạn có đồng đội, có người hướng dẫn và có Buddy cùng đồng hành.",
    `Từ vị trí ${role}, Buddy đã chuẩn bị những cột mốc dành cho bạn. Không cần làm tất cả ngay hôm nay. Chúng ta đi từng bước nhé.`,
    "Làm quen trước, thực hành cùng mentor, rồi tăng dần sự chủ động. Một lộ trình rõ ràng giúp bạn biết làm gì và vì sao cần làm điều đó.",
    "Từ những chuẩn bị đầu tiên đến ngày bạn sẵn sàng. Chọn một cột mốc để xem việc cần làm và lý do của từng bước.",
  ];
  const textProgress = (delay: number, duration: number) => reduced || scene === FINAL_SCENE ? 1 : Math.max(0, Math.min(1, (elapsed - delay) / duration));

  return (
    <div
      className={`welcome-film scene-${scene}`}
      onKeyDown={(event) => {
        if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
        if (event.key === "ArrowLeft" && scene > 0) { event.preventDefault(); goToScene(scene - 1); }
        if (event.key === "ArrowRight" && scene < FINAL_SCENE) { event.preventDefault(); goToScene(scene + 1); }
      }}
    >
      <div className="welcome-backdrop" aria-hidden="true">
        {scenes.map((item, index) => (
          <div key={item.photo} className={`film-backdrop-image${index === scene ? " active" : ""}`} style={{ backgroundImage: `url("https://images.unsplash.com/photo-${item.photo}?auto=format&fit=crop&w=1920&q=85")` }} />
        ))}
      </div>
      <header className="film-header">
        <Logo />
        {scene === FINAL_SCENE ? (
          <Button asChild variant="ghost" className="film-skip"><Link href="/me">Về hôm nay <ArrowRight size={16} aria-hidden="true" /></Link></Button>
        ) : (
          <Button variant="ghost" className="film-skip" onClick={() => goToScene(FINAL_SCENE)}>
            Xem ngay lộ trình <ArrowRight size={16} aria-hidden="true" />
          </Button>
        )}
      </header>
      <main ref={content} tabIndex={-1} className="film-main">
        <Button variant="ghost" size="icon" className="film-previous" aria-label="Cảnh trước" title="Cảnh trước" disabled={scene === 0} onClick={() => goToScene(scene - 1)}>
          <ChevronLeft size={28} aria-hidden="true" />
        </Button>
        {scene !== FINAL_SCENE && (
          <Button variant="ghost" size="icon" className="film-next" aria-label="Cảnh tiếp theo" title="Cảnh tiếp theo" onClick={() => goToScene(scene + 1)}>
            <ChevronRight size={28} aria-hidden="true" />
          </Button>
        )}
        <section key={scene} className="film-scene" aria-label={scenes[scene].label}>
          <div className="film-caption">
            <Sprout size={18} aria-hidden="true" />
            {scene === 0 ? role : "Buddy đồng hành từ ngày đầu tiên"}
          </div>
          <h1 aria-live="polite" aria-atomic="true">
            <TextAnimate effect={scene === 0 ? "typewriter" : "rise"} by={scene === 0 ? "char" : "word"} progress={textProgress(200, 1800)}>
              {headings[scene]}
            </TextAnimate>
          </h1>
          <p className="film-description">
            <TextAnimate effect="rise" by="word" progress={textProgress(1900, 1300)}>
              {descriptions[scene]}
            </TextAnimate>
          </p>
          {scene === 0 && <p className="film-signature">Chào mừng bạn đến với công ty.</p>}
          {scene === 1 && (
            <div className="film-companions">
              <span>HR <small>Giúp bạn bắt đầu</small></span>
              <span>Mentor <small>Hướng dẫn thực hành</small></span>
              <span>Buddy <small>Hỗ trợ từng bước</small></span>
            </div>
          )}
          {scene === 2 && (
            <ol className="film-milestones" aria-label="Các mốc trong hành trình">
              <li><span>Ngày 1–30</span><strong>Làm quen</strong><p>Hồ sơ, công cụ và thực hành cùng mentor.</p></li>
              <li><span>Ngày 31–60</span><strong>Vững vàng</strong><p>Củng cố kỹ năng, nhận phản hồi và điều chỉnh.</p></li>
              <li><span>Ngày 61–90</span><strong>Sẵn sàng</strong><p>Nhìn lại kết quả và cùng xác định bước tiếp theo.</p></li>
            </ol>
          )}
          {scene === 3 && (
            <ul className="film-reasons">
              <li><strong>Biết mình cần gì</strong><span>Chuẩn bị hồ sơ, tài khoản và hiểu các nguyên tắc an toàn.</span></li>
              <li><strong>Có người đồng hành</strong><span>Thực hành cùng mentor để được hướng dẫn và góp ý đúng lúc.</span></li>
              <li><strong>Thấy mình tiến bộ</strong><span>Các mốc 30, 60, 90 ngày giúp nhìn lại kết quả và kỹ năng cần bổ sung.</span></li>
            </ul>
          )}
          {scene === FINAL_SCENE && (
            <div className="film-roadmap">
              <ol aria-label="Lộ trình onboarding 90 ngày">
                {phases.map((item, index) => (
                  <li key={item.phase} className={`${item.status}${index === phaseIndex ? " selected" : ""}`}>
                    <button aria-pressed={index === phaseIndex} aria-controls="film-phase-detail" onClick={() => setChosenPhase(index)}>
                      <span className="film-roadmap-marker" aria-hidden="true">
                        {item.status === "done" ? <Check size={18} /> : item.status === "current" ? <Sprout size={18} /> : index === phases.length - 1 ? <Flag size={18} /> : index + 1}
                      </span>
                      <span className="film-roadmap-days">{item.days}</span>
                      <strong>{item.title}</strong>
                      {item.status === "current" && <span className="film-roadmap-current">Bạn đang ở đây</span>}
                    </button>
                  </li>
                ))}
              </ol>
              <p className="film-roadmap-hint">Vuốt ngang để xem đủ các cột mốc.</p>
              <div id="film-phase-detail" className="film-phase-detail" aria-live="polite" aria-atomic="true">
                <div>
                  <h2>{phase.title}</h2>
                  <p>{phase.description}</p>
                  <ul aria-label="Việc cần hoàn thành">
                    {phase.items.length
                      ? phase.items.map((item) => <li key={item.id}><span aria-hidden="true">·</span>{item.title}</li>)
                      : <li><span aria-hidden="true">·</span>Chặng này chưa có việc nào trong lộ trình của bạn.</li>}
                  </ul>
                </div>
                <div className="film-phase-reason">
                  <h3>Vì sao có bước này?</h3>
                  <p>{phase.reason}</p>
                  <small>HR và quản lý cùng bạn đánh giá mức độ sẵn sàng qua từng cột mốc.</small>
                </div>
              </div>
            </div>
          )}
        </section>
      </main>
      <footer className="film-footer">
        <nav className="film-timeline" aria-label="Các cảnh giới thiệu">
          {scenes.map((item, index) => (
            <button key={item.label} className={index === scene ? "active" : ""} aria-current={index === scene ? "step" : undefined} aria-label={`Cảnh ${index + 1}: ${item.label}`} onClick={() => goToScene(index)}>
              <span className="film-track"><span style={{ transform: `scaleX(${index < scene || (index === scene && item.duration === 0) ? 1 : index === scene ? elapsed / item.duration : 0})` }} /></span>
              <span className="film-track-label">{item.label}</span>
            </button>
          ))}
        </nav>
        <div className="film-controls">
          <span className="film-position">{String(scene + 1).padStart(2, "0")} / {String(scenes.length).padStart(2, "0")}</span>
          {scene === FINAL_SCENE && (
            <Button asChild className="film-start"><Link href="/me">Bắt đầu hành trình <ArrowRight size={17} aria-hidden="true" /></Link></Button>
          )}
          <span className="film-help">{scene === FINAL_SCENE ? "Sẵn sàng khi bạn sẵn sàng" : ""}</span>
        </div>
      </footer>
    </div>
  );
}
