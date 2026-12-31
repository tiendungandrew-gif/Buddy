"use client";

import Link from "next/link";
import {
  ArrowRight,
  CalendarDays,
  ChartNoAxesCombined,
  Check,
  ChevronDown,
  CircleCheck,
  Clock3,
  Sprout,
  UserRound,
} from "lucide-react";
import { PageHeading } from "@/components/ui/page-heading";
import { TodaySchedule } from "@/components/employee/today-schedule";
import { TaskAction } from "@/components/employee/task-action";

import { Progress } from "@/components/ui/progress";
import { useMe, useNotices } from "@/lib/employee";
import { formatDate, today } from "@/lib/dates";
import {
  STATE_LABELS,
  dayOfJourney,
  nextItem,
  phaseGroups,
  progressOf,
  scheduleOf,
  stateOf,
} from "@/lib/plan";

export default function TodayPage() {
  const { profile, items, loading, error, reload } = useMe();
  const notices = useNotices();

  if (loading) return <p className="empty-state">Đang tải lộ trình của bạn…</p>;
  if (!profile)
    return (
      <p role="alert" className="inline-notice warning">
        {error || "Không tải được hồ sơ của bạn. Hãy thử lại hoặc liên hệ HR."}
      </p>
    );

  const now = today();
  const day = dayOfJourney(profile.start_date, now);
  const phases = phaseGroups(items, profile.start_date, now);
  const next = nextItem(items);
  const waiting = items.filter((item) => stateOf(item) === "waiting");
  const done = items.filter((item) => stateOf(item) === "done");
  const activePhase = phases.find((phase) => phase.current);
  const firstName = profile.full_name.split(" ").at(-1);

  return (
    <>
      <PageHeading
        title={`Chào ${firstName}, cùng tiếp tục hành trình nhé!`}
        description={`${formatDate(now, { weekday: "long", day: "numeric", month: "long" })} · ${
          day > 0 ? `Ngày ${day} trong hành trình 90 ngày` : `Còn ${1 - day} ngày nữa đến ngày nhận việc`
        }`}
      >
        {next ? <TaskAction item={next} dataTour="next-task" className="button primary" onAcknowledged={reload}>
          Xem hướng dẫn việc tiếp theo <ArrowRight size={17} aria-hidden="true" />
        </TaskAction> : <Link data-tour="next-task" className="button primary" href="/me/checklist">
          Xem lịch công việc <ArrowRight size={17} aria-hidden="true" />
        </Link>}
      </PageHeading>

      {notices.error && <p role="alert" className="inline-notice warning">{notices.error}</p>}
      {notices.data?.map((notice) => <section className="panel inline-notice" key={notice.id} aria-label="Thông báo từ HR">
        <strong>{notice.priority === "urgent" ? "Khẩn cấp · " : notice.priority === "attention" ? "Cần chú ý · " : ""}{notice.title}</strong>
        <p>{notice.body}</p>
        <small>Chưa có văn bản chính thức · {notice.authority} · Hiệu lực đến {formatDate(notice.expires_at)}</small>
      </section>)}

      <section data-tour="summary" className="employee-overview-metrics" aria-label="Tóm tắt onboarding của bạn">
        <div className="employee-overview-stat">
          <span className="employee-stat-label">
            <ChartNoAxesCombined size={18} aria-hidden="true" />
            Tiến độ lộ trình
          </span>
          <strong>{progressOf(items)}%</strong>
          <Progress value={progressOf(items)} />
          <span className="personal-progress-copy">
            {done.length} trong {items.length} công việc đã hoàn thành
          </span>
        </div>
        <div className="employee-overview-stat">
          <span className="employee-stat-label">
            <CalendarDays size={18} aria-hidden="true" />
            Ngày trong hành trình
          </span>
          <strong>
            {String(Math.max(0, day)).padStart(2, "0")}
            <span>/90</span>
          </strong>
          <p>{activePhase?.title ?? "Chuẩn bị"}</p>
          <Link href="/me/checklist">
            Xem lộ trình
            <ArrowRight size={16} aria-hidden="true" />
          </Link>
        </div>
        <div className="employee-overview-stat">
          <span className="employee-stat-label">
            <CircleCheck size={18} aria-hidden="true" />
            Đã hoàn thành
          </span>
          <strong>{done.length}</strong>
          <p>Trong tổng số {items.length} công việc</p>
          <Link href="/me/checklist">
            Xem lịch công việc <ArrowRight size={16} aria-hidden="true" />
          </Link>
        </div>
        <div className="employee-overview-stat">
          <span className="employee-stat-label">
            <Clock3 size={18} aria-hidden="true" />
            Chờ xác nhận
          </span>
          <strong>{waiting.length}</strong>
          <p>Theo dõi xác nhận từ bộ phận phụ trách</p>
          <Link href="/me/procedures">
            Xem thủ tục <ArrowRight size={16} aria-hidden="true" />
          </Link>
        </div>
      </section>

      <p className="employee-overview-context">
        {profile.position} · {profile.department} · Nhận việc {formatDate(profile.start_date)}
      </p>

      <section className="personal-journey" aria-label="Lộ trình cá nhân và chỉ dẫn">
        <div className="section-heading">
          <div>
            <h2>Lộ trình dành cho {firstName}</h2>
            <p>Theo vị trí, khoa và ngày nhận việc. Bấm vào từng chặng để xem công việc.</p>
          </div>
          <Link className="text-link" href="/me/checklist">
            Xem toàn bộ công việc <ArrowRight size={15} aria-hidden="true" />
          </Link>
        </div>
        <div className="journey-guidance-layout">
          <ol data-tour="journey" className="onboarding-timeline" aria-label="Các chặng trong lộ trình onboarding">
            {phases.map((phase, index) => (
              <li
                key={phase.phase}
                className={`timeline-phase ${phase.status}`}
                aria-current={phase.current ? "step" : undefined}
              >
                <span className="timeline-marker" aria-hidden="true">
                  {phase.status === "done" ? <Check size={17} /> : index + 1}
                </span>
                <details className="timeline-phase-content" open={phase.current}>
                  <summary className="timeline-phase-heading">
                    <span>{phase.days}</span>
                    {phase.current && <span className="timeline-current">Bạn đang ở đây</span>}
                    <h3>{phase.title}</h3>
                    <ChevronDown size={18} aria-hidden="true" />
                  </summary>
                  <p>{phase.description}</p>
                  {phase.items.length ? (
                    <ul className="timeline-tasks">
                      {phase.items.map((item) => {
                        const state = stateOf(item);
                        const { date } = scheduleOf(item);
                        return (
                          <li key={item.id}>
                            <TaskAction item={item} onAcknowledged={reload}>
                              <span className={`timeline-task-mark ${state}`} aria-hidden="true">
                                {state === "done" ? <Check size={13} /> : <Clock3 size={13} />}
                              </span>
                              <span className="timeline-task-title">{item.title}</span>
                              <small className={state}>
                                {state === "pending" && date ? formatDate(date) : STATE_LABELS[state]}
                              </small>
                              <ArrowRight size={14} aria-hidden="true" />
                            </TaskAction>
                          </li>
                        );
                      })}
                    </ul>
                  ) : (
                    <p className="soft-label">Chặng này chưa có việc nào trong lộ trình của bạn.</p>
                  )}
                  <details className="personal-plan-reason">
                    <summary>Vì sao có chặng này?</summary>
                    <p>{phase.reason}</p>
                  </details>
                </details>
              </li>
            ))}
          </ol>
          <aside className="journey-next" aria-label="Buddy chỉ dẫn bước tiếp theo">
            <span className="welcome-kicker">
              <Sprout size={17} aria-hidden="true" />
              Buddy chỉ dẫn bạn
            </span>
            <h3>
              {next
                ? "Bắt đầu từ việc này nhé"
                : waiting.length
                  ? "Bạn đang chờ xác nhận"
                  : "Bạn đã hoàn thành các công việc"}
            </h3>
            {next ? (
              <>
                <strong>{next.title}</strong>
                {/* Lý do riêng cho người này do agent sinh lúc lập lộ trình; không có thì mới
                    dùng hướng dẫn chung của mục. */}
                <p>{next.rationale?.reason || next.description || "Mở mục để xem hướng dẫn từng bước."}</p>
                <small>
                  {[next.owner_name, scheduleOf(next).date && formatDate(scheduleOf(next).date!)]
                    .filter(Boolean)
                    .join(" · ") || "Chưa ấn định hạn"}
                </small>
                <TaskAction item={next} className="button primary" onAcknowledged={reload}>
                  Xem hướng dẫn từng bước <ArrowRight size={16} aria-hidden="true" />
                </TaskAction>
              </>
            ) : (
              <p>
                {waiting.length
                  ? "Bạn đã thực hiện các việc có thể làm. Bộ phận phụ trách sẽ xác nhận các mục đang chờ."
                  : "Cùng người hướng dẫn và quản lý nhìn lại kết quả và thống nhất bước tiếp theo."}
              </p>
            )}
            {waiting.length > 0 && (
              <Link className="journey-waiting" href="/me/procedures">
                {waiting.length} công việc đang chờ xác nhận. Bạn có thể tiếp tục các việc khác.
              </Link>
            )}
          </aside>
        </div>
      </section>

      <TodaySchedule />

      {(profile.mentor_name || profile.manager_name) && (
        <div className="today-contact-strip">
          <UserRound size={19} aria-hidden="true" />
          <span>
            {profile.mentor_name ? "Người hướng dẫn" : "Quản lý"} của bạn:{" "}
            <strong>
              {profile.mentor_name ?? profile.manager_name} · {profile.department}
            </strong>
          </span>
          <Link className="text-link" href="/me/contacts">
            Xem người liên hệ
            <ArrowRight size={15} aria-hidden="true" />
          </Link>
        </div>
      )}
    </>
  );
}
