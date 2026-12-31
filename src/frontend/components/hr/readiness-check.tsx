"use client";

import Link from "next/link";
import { useState } from "react";
import { Check, Clock3, FileText } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { useApi, type Readiness } from "@/lib/hr";

type Knowledge = { staging_count: number };

const today = () => new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Ho_Chi_Minh" });

export function ReadinessCheck() {
  const [date, setDate] = useState(today);
  const { data, error } = useApi<Readiness>(`/hr/readiness?date=${date}`);
  const knowledge = useApi<Knowledge>("/hr/knowledge/documents");
  const people = data?.employees ?? [];
  const blocked = people.filter((person) => person.open_items > 0);
  const staging = knowledge.data?.staging_count ?? 0;

  return (
    <div className="readiness-layout">
      <section className="panel readiness-panel">
        <div className="panel-heading">
          <div>
            <h2>Kiểm tra trước giờ onboarding</h2>
            <p>Thông tin đúng trước khi nhân viên bắt đầu.</p>
          </div>
          <label className="select-field">
            Ngày bắt đầu
            <input type="date" value={date} onChange={(event) => setDate(event.target.value || today())} />
          </label>
        </div>
        <div className="readiness-item">
          {blocked.length ? <Clock3 size={22} aria-hidden="true" /> : <Check size={22} aria-hidden="true" />}
          <span>
            <strong>Hồ sơ và lộ trình</strong>
            <p>
              {!data
                ? "Đang tải…"
                : people.length
                  ? `${people.length} người bắt đầu ngày này, ${blocked.length} người còn việc chưa đóng.`
                  : "Không có ai bắt đầu vào ngày này."}
            </p>
          </span>
          <Badge tone={blocked.length ? "warning" : "success"}>{blocked.length ? "Cần chú ý" : "Sẵn sàng"}</Badge>
        </div>
        {people.map((person) => (
          <div className="readiness-item" key={person.id}>
            <Check size={22} aria-hidden="true" />
            <span>
              <strong>{person.full_name}</strong>
              <p>{person.open_items ? `${person.open_items} mục chưa đóng` : "Lộ trình đã đóng hết mục"}</p>
            </span>
            <Link href={`/hr/employees/${person.id}`} className="text-link">
              Xem hồ sơ
            </Link>
          </div>
        ))}
        <div className="readiness-item">
          <FileText size={22} aria-hidden="true" />
          <span>
            <strong>Tài liệu phải cùng phiên bản</strong>
            <p>
              {staging
                ? `${staging} tài liệu còn ở bản nháp. Phát hành cả đợt trước khi nhân viên bắt đầu.`
                : "Mọi tài liệu trong kho đã được phát hành."}
            </p>
          </span>
          <Link href="/hr/knowledge" className="text-link">
            Mở kho tri thức
          </Link>
        </div>
        {(error || knowledge.error) && (
          <p role="status" className="form-status">
            {error || knowledge.error}
          </p>
        )}
      </section>
    </div>
  );
}
