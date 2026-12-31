"use client";

import Link from "next/link";
import { ArrowRight, BookOpen, GraduationCap, LifeBuoy } from "lucide-react";
import { PageHeading } from "@/components/ui/page-heading";
import { Badge } from "@/components/ui/badge";
import { TaskAction } from "@/components/employee/task-action";
import { TaskLane } from "@/components/employee/task-lane";
import { useLearning, useMe } from "@/lib/employee";
import {
  LEARNING_LEVELS,
  dayOfJourney,
  learningItems,
  nextItem,
  phaseGroups,
} from "@/lib/plan";
import "@/components/employee/procedures.css";

/** Luồng đào tạo và quy trình, tách khỏi thủ tục giấy tờ (/me/procedures).
 *
 * Hai con số ở đầu trang do server tính (`services/learning_progress`), không tính lại ở FE:
 * "đã học xong bao nhiêu phần" và "trả lời đúng bao nhiêu câu" là hai thứ khác nhau, và khi
 * chưa làm bài nào thì trang nói thẳng là chưa đo được mức hiểu.
 */
export default function TrainingPage() {
  const { profile, items, loading, error, reload } = useMe();
  const learning = useLearning();

  if (loading) return <p className="empty-state">Đang tải nội dung đào tạo…</p>;
  if (!profile)
    return (
      <p role="alert" className="inline-notice warning">
        {error || "Không tải được hồ sơ của bạn."}
      </p>
    );

  const lessons = learningItems(items);
  const phases = phaseGroups(lessons, profile.start_date);
  const activePhase = phases.find((phase) => phase.current);
  const next = nextItem(activePhase?.items ?? []) ?? nextItem(lessons);
  const progress = learning.data;
  const level = progress ? LEARNING_LEVELS[progress.level] : null;

  return (
    <div className="procedures-page">
      <PageHeading
        title="Đào tạo và quy trình"
        description={`Nội dung cần nắm của ${profile.full_name} · ${profile.position} · ${profile.department}`}
      />

      <section className="procedure-progress panel" aria-labelledby="training-progress-title">
        <div>
          <span>
            Ngày {Math.max(0, dayOfJourney(profile.start_date))} · {activePhase?.title ?? "Chuẩn bị"}
          </span>
          <h2 id="training-progress-title">
            {progress ? `${progress.done}/${progress.total} nội dung đã học xong` : "Đang tính tiến độ…"}
          </h2>
          <progress value={progress?.done ?? 0} max={progress?.total || 1} aria-label="Tiến độ học tập" />
          {progress && (
            <p className="training-measures">
              {/* `reading_total === 0` là chưa có văn bản nội bộ nào gắn vào lộ trình, không phải
                  chưa đọc gì — "0/0 tài liệu" chỉ là nhiễu nên ẩn hẳn thước đo đó. */}
              {progress.reading_total > 0 && (
                <span>
                  <BookOpen size={15} aria-hidden="true" />
                  Đã đọc {progress.reading_done}/{progress.reading_total} tài liệu
                </span>
              )}
              <span>
                <GraduationCap size={15} aria-hidden="true" />
                {progress.answered_questions
                  ? `Trả lời đúng ${progress.correct_answers}/${progress.answered_questions} câu ôn tập`
                  : "Chưa làm bài ôn tập nào"}
              </span>
            </p>
          )}
          {learning.error && (
            <p role="alert" className="inline-notice warning">
              {learning.error}
            </p>
          )}
        </div>
        <div className="procedure-next">
          <small>{next ? "Nên học tiếp" : "Nội dung ở chặng hiện tại đã học xong"}</small>
          {next ? (
            <TaskAction item={next} onAcknowledged={reload}>
              <strong>{next.title}</strong>
              <ArrowRight size={18} aria-hidden="true" />
            </TaskAction>
          ) : (
            <p>Xem lại phần đã học bên dưới, hoặc hỏi Buddy khi cần nhắc lại một quy trình.</p>
          )}
        </div>
      </section>

      {progress && progress.level !== "no_data" && (
        <section className="panel training-verdict" aria-labelledby="training-verdict-title">
          <div>
            <h2 id="training-verdict-title">Mức hội nhập</h2>
            <p>{progress.reason}</p>
          </div>
          <div className="training-verdict-score">
            <strong>{progress.basis === "coverage_only" ? `${progress.coverage_percent}%` : `${progress.score}%`}</strong>
            {level && <Badge tone={level.tone}>{level.label}</Badge>}
          </div>
        </section>
      )}

      {!!progress?.needs_support.length && (
        <section className="panel training-support" aria-labelledby="training-support-title">
          <h2 id="training-support-title">
            <LifeBuoy size={20} aria-hidden="true" />
            Cần người kèm
          </h2>
          <p>Những nội dung này không tự ôn tiếp được. Người phụ trách hoặc HR sẽ hướng dẫn trực tiếp.</p>
          {progress.needs_support.map((entry) => (
            <div className="account-summary-row" key={entry.item_id}>
              <span>
                <strong>{entry.title}</strong>
                <small>{[entry.group, entry.reason].filter(Boolean).join(" · ")}</small>
              </span>
              <Link className="text-link" href={`/me/checklist/${entry.item_id}`}>
                Mở công việc <ArrowRight size={14} aria-hidden="true" />
              </Link>
            </div>
          ))}
        </section>
      )}

      <section className="procedure-roadmap" aria-labelledby="training-roadmap-title">
        <div className="procedure-roadmap-heading">
          <div>
            <h2 id="training-roadmap-title">Nội dung theo từng chặng</h2>
            <p>Đọc đúng bản hiện hành, rồi làm bài ôn tập từ chính tài liệu đó.</p>
          </div>
          <Link className="text-link" href="/me/checklist">
            Xem lịch công việc <ArrowRight size={14} aria-hidden="true" />
          </Link>
        </div>
        <TaskLane
          items={lessons}
          startDate={profile.start_date}
          onReload={reload}
          filterLabel="Lọc trạng thái nội dung đào tạo"
          emptyText="Lộ trình của bạn chưa có nội dung đào tạo hay quy trình nào."
          PendingIcon={BookOpen}
        />
      </section>

      <p className="procedures-note">
        <GraduationCap size={17} aria-hidden="true" />
        Bài ôn tập lấy câu hỏi từ chính tài liệu nội bộ. Sai thì bộ câu hỏi đó hết hiệu lực và bạn
        nhận bộ mới; hết lượt thì có người hướng dẫn kèm.
      </p>
    </div>
  );
}
