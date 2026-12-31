"use client";

import Link from "next/link";
import { ArrowRight, FileCheck2, ShieldCheck } from "lucide-react";
import { PageHeading } from "@/components/ui/page-heading";
import { Badge } from "@/components/ui/badge";
import { TaskAction } from "@/components/employee/task-action";
import { TaskLane } from "@/components/employee/task-lane";
import { formatDate } from "@/lib/dates";
import { useAccessRequests, useMe } from "@/lib/employee";
import { dayOfJourney, nextItem, phaseGroups, procedureItems, stateOf } from "@/lib/plan";
import "@/components/employee/procedures.css";

const REQUEST_STATUS: Record<string, { label: string; tone: "neutral" | "success" | "danger" | "warning" }> = {
  pending: { label: "Chờ duyệt", tone: "warning" },
  approved: { label: "Đã duyệt", tone: "success" },
  rejected: { label: "Bị từ chối", tone: "danger" },
  cancelled: { label: "Đã huỷ", tone: "neutral" },
};

export default function ProceduresPage() {
  const { profile, items, loading, error, reload } = useMe();
  const requests = useAccessRequests();

  if (loading) return <p className="empty-state">Đang tải thủ tục…</p>;
  if (!profile)
    return (
      <p role="alert" className="inline-notice warning">
        {error || "Không tải được hồ sơ của bạn."}
      </p>
    );

  const procedures = procedureItems(items);
  const completed = procedures.filter((item) => stateOf(item) === "done").length;
  const phases = phaseGroups(procedures, profile.start_date);
  const activePhase = phases.find((phase) => phase.current);
  const next = nextItem(activePhase?.items ?? []);

  return (
    <div className="procedures-page">
      <PageHeading
        title="Thủ tục onboarding"
        description={`Theo lộ trình của ${profile.full_name} · ${profile.position} · ${profile.department}`}
      />

      <section className="procedure-progress panel" aria-labelledby="procedure-progress-title">
        <div>
          <span>
            Ngày {Math.max(0, dayOfJourney(profile.start_date))} · {activePhase?.title ?? "Chuẩn bị"}
          </span>
          <h2 id="procedure-progress-title">
            {completed}/{procedures.length} thủ tục đã hoàn thành
          </h2>
          <progress value={completed} max={procedures.length || 1} aria-label="Tiến độ thủ tục" />
        </div>
        <div className="procedure-next">
          <small>{next ? "Cần ưu tiên ở chặng hiện tại" : "Các thủ tục ở chặng hiện tại đã được thực hiện"}</small>
          {next ? (
            <TaskAction item={next} onAcknowledged={reload}>
              <strong>{next.title}</strong>
              <ArrowRight size={18} aria-hidden="true" />
            </TaskAction>
          ) : (
            <p>Theo dõi các mục chờ xác nhận và xem trước chặng tiếp theo bên dưới.</p>
          )}
        </div>
      </section>

      <section className="procedure-roadmap" aria-labelledby="procedure-roadmap-title">
        <div className="procedure-roadmap-heading">
          <div>
            <h2 id="procedure-roadmap-title">Thủ tục theo từng chặng</h2>
            <p>Hạn và trạng thái cập nhật cùng lộ trình của bạn. Mở từng chặng để xem và thực hiện.</p>
          </div>
          <Link className="text-link" href="/me/checklist">
            Xem lịch công việc <ArrowRight size={14} aria-hidden="true" />
          </Link>
        </div>
        <TaskLane
          items={procedures}
          startDate={profile.start_date}
          onReload={reload}
          filterLabel="Lọc trạng thái thủ tục"
          emptyText="Lộ trình của bạn chưa có thủ tục nào cần giấy tờ hay minh chứng."
          PendingIcon={FileCheck2}
        />
      </section>

      <section className="panel account-summary" id="accounts">
        <h2>
          <ShieldCheck size={20} aria-hidden="true" />
          Phiếu chờ người duyệt
        </h2>
        <p>Tài khoản hệ thống và ngoại lệ chính sách đều phải qua người duyệt trước khi có hiệu lực.</p>
        {requests.error && (
          <p role="alert" className="inline-notice warning">
            {requests.error}
          </p>
        )}
        {requests.data?.length ? (
          requests.data.map((request) => {
            const status = REQUEST_STATUS[request.status] ?? { label: request.status, tone: "neutral" as const };
            return (
              <div className="account-summary-row" key={request.id}>
                <span>
                  <strong>{String(request.payload.system ?? request.payload.policy ?? request.kind)}</strong>
                  <small>
                    {[request.payload.level, request.approver_name, `Gửi ${formatDate(request.requested_at)}`]
                      .filter(Boolean)
                      .map(String)
                      .join(" · ")}
                  </small>
                </span>
                <Badge tone={status.tone}>{status.label}</Badge>
              </div>
            );
          })
        ) : (
          <p className="inline-notice">
            Bạn chưa có phiếu nào. Mở công việc cấp quyền trong lộ trình để gửi phiếu cho HR duyệt.
            Buddy không tự cấp quyền.
          </p>
        )}
      </section>

      <p className="procedures-note">
        <FileCheck2 size={17} aria-hidden="true" />
        Nộp minh chứng chỉ chuyển mục sang chờ xác nhận. Người phụ trách mới là người đóng mục.
      </p>
    </div>
  );
}
