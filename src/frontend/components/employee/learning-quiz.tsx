"use client";

import { useState } from "react";
import { ArrowLeft } from "lucide-react";
import { api } from "@/lib/api";
import type { PlanItem } from "@/lib/plan";

type Quiz = NonNullable<NonNullable<PlanItem["evidence"]>["learning_quiz"]>;
type QuizResult = NonNullable<NonNullable<PlanItem["evidence"]>["learning_quiz_result"]>;

type StartResponse = { status: "quiz" | "manual_review"; quiz: Quiz | null; feedback: string | null };
type SubmitResponse = { status: "passed" | "retry"; score: number; total: number; review: NonNullable<QuizResult["review"]> };

export function LearningQuiz({ item, onEvaluated, onBack }: {
  item: PlanItem;
  onEvaluated: () => void;
  onBack?: () => void;
}) {
  const [quiz, setQuiz] = useState<Quiz | null>(item.evidence?.learning_quiz ?? null);
  const [result, setResult] = useState<QuizResult | null>(item.evidence?.learning_quiz_result ?? null);
  const [answers, setAnswers] = useState<(number | null)[]>([null, null, null]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const waiting = item.status === "waiting_approval";

  async function start() {
    setBusy(true);
    setError("");
    try {
      const response = await api<StartResponse>(`/me/checklist/${item.id}/learning-quiz/start`, { method: "POST" });
      if (response.status === "quiz") {
        setQuiz(response.quiz);
        onEvaluated();
      }
      if (response.status === "manual_review") {
        setResult({ decision: "manual_review", feedback: response.feedback || "Người phụ trách sẽ xem mục này.", evaluated_at: new Date().toISOString() });
        onEvaluated();
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Chưa mở được quiz. Hãy thử lại.");
    } finally {
      setBusy(false);
    }
  }

  async function submit() {
    if (!quiz || answers.some(answer => answer === null) || busy || waiting) return;
    setBusy(true);
    setError("");
    try {
      const response = await api<SubmitResponse>(`/me/checklist/${item.id}/learning-quiz/submit`, {
        method: "POST",
        body: JSON.stringify({ quiz_id: quiz.id, answers }),
      });
      setResult({ decision: response.status, score: response.score, total: response.total,
        review: response.review, feedback: response.status === "passed" ? "Bạn đã nắm đủ 3 ý chính." : "Xem giải thích rồi chọn lại. Bạn có thể thử bao nhiêu lần cũng được.",
        evaluated_at: new Date().toISOString() });
      onEvaluated();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Chưa kiểm tra được đáp án. Hãy thử lại.");
    } finally {
      setBusy(false);
    }
  }

  return <div className="workflow-step learning-quiz">
    <span className="workflow-step-label">Thực hiện tại đây · Ôn lại buổi hướng dẫn</span>
    <h2>Quiz 3 câu</h2>
    <p>Chọn đáp án phù hợp với nội dung đã được hướng dẫn. Có thể làm lại, không giới hạn số lần và không cần viết bài.</p>
    {quiz?.sources.length ? <small>Câu hỏi dựa trên: {quiz.sources.map(source => `${source.title} (bản ${source.version})`).join("; ")}</small> : null}

    {!quiz && !waiting && <button type="button" className="button primary" onClick={start} disabled={busy}>
      {busy ? "Đang chuẩn bị câu hỏi…" : "Bắt đầu quiz"}
    </button>}

    {quiz?.questions.map((question, questionIndex) => <fieldset className="learning-quiz-question" key={question.question}>
      <legend><span>Câu {questionIndex + 1}</span> {question.question}</legend>
      {question.choices.map((choice, choiceIndex) => <label key={choiceIndex} className={answers[questionIndex] === choiceIndex ? "selected" : ""}>
        <input type="radio" name={`quiz-${item.id}-${questionIndex}`} checked={answers[questionIndex] === choiceIndex}
          disabled={waiting || busy} onChange={() => {
            setAnswers(previous => previous.map((answer, index) => index === questionIndex ? choiceIndex : answer));
            if (result?.decision === "retry") setResult(null);
          }} />
        {choice}
      </label>)}
      {result?.review?.[questionIndex] && <div className={`inline-notice ${result.review[questionIndex].correct ? "success" : "warning"}`}>
        <p>{result.review[questionIndex].correct ? "Đúng." : `Đáp án đúng: ${question.choices[result.review[questionIndex].correct_index]}.`} {result.review[questionIndex].explanation}</p>
        <small>Trong tài liệu: “{result.review[questionIndex].source_quote}”</small>
      </div>}
    </fieldset>)}

    {result && <p role="status" className={`inline-notice ${result.decision === "passed" ? "success" : result.decision === "retry" ? "warning" : ""}`}>
      {result.score !== undefined ? `${result.score}/${result.total} câu đúng. ` : ""}{result.feedback}
      {waiting && " Người phụ trách đang xem kết quả."}
    </p>}
    {error && <p role="alert" className="inline-notice warning">{error}</p>}
    <div className="workflow-actions">
      {!waiting && onBack && <button type="button" className="button secondary" onClick={onBack}><ArrowLeft size={15} aria-hidden="true" />Quay lại</button>}
      {quiz && !waiting && <button type="button" className="button primary" onClick={submit}
        disabled={busy || answers.some(answer => answer === null)}>
        {busy ? "Đang kiểm tra…" : result?.decision === "retry" ? "Kiểm tra lại" : "Kiểm tra đáp án"}
      </button>}
    </div>
  </div>;
}
