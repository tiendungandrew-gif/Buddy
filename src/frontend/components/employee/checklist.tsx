"use client";

import Link from "next/link";
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  type CSSProperties,
} from "react";
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  Calendar,
  CalendarDays,
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Clock3,
  Columns3,
  Download,
  FileCheck2,
  ListChecks,
  ListTodo,
  MapPin,
  Search,
  ShieldCheck,
  Sparkles,
  UserCheck,
  UserRound,
  X,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { TaskSourcePreview } from "./task-source-preview";
import { addDays, formatDate, today, weekDates } from "@/lib/dates";
import { progressOf, scheduleOf, stateOf, STATE_LABELS, type PlanItem } from "@/lib/plan";
import { isDepartmentReviewTask, isReadingTask } from "@/lib/task-guidance";
import { useMe } from "@/lib/employee";
import "./checklist.css";

// Giờ hiển thị trên lưới lịch: 08:00 đến 18:00
const HOURS = Array.from({ length: 11 }, (_, index) => index + 8);

const FILTERS = [
  { id: "pending", label: "Cần thực hiện", statuses: ["pending", "overdue"] },
  { id: "waiting", label: "Chờ xác nhận", statuses: ["waiting"] },
  { id: "done", label: "Đã hoàn thành", statuses: ["done"] },
];

export type PhaseGroupId = "preboarding" | "day1" | "week1" | "probation90";

const FOUR_PHASE_GROUPS = [
  {
    id: "preboarding" as PhaseGroupId,
    phases: ["preboarding"],
    title: "Trước nhận việc (Preboarding)",
    subtitle: "Chuẩn bị hồ sơ, chứng chỉ hành nghề & thông tin ban đầu",
    badge: "Chặng 1",
    tagColor: "tag-preboarding",
  },
  {
    id: "day1" as PhaseGroupId,
    phases: ["day1"],
    title: "Ngày đầu tiên (Day 1)",
    subtitle: "Nhận chỗ làm, gặp Mentor & tiếp nhận tài khoản bệnh viện",
    badge: "Chặng 2",
    tagColor: "tag-day1",
  },
  {
    id: "week1" as PhaseGroupId,
    phases: ["week1"],
    title: "Tuần đầu tiên (Week 1)",
    subtitle: "Đào tạo kiểm soát nhiễm khuẩn, an toàn bức xạ & quy chế",
    badge: "Chặng 3",
    tagColor: "tag-week1",
  },
  {
    id: "probation90" as PhaseGroupId,
    phases: ["day30", "day60", "day90"],
    title: "90 ngày thử việc (Probation)",
    subtitle: "Thực hành chuyên môn tại khoa, đánh giá định kỳ & hoàn tất lộ trình",
    badge: "Chặng 4",
    tagColor: "tag-probation",
  },
];

const VERIFY_LABELS: Record<PlanItem["verify_by"], string> = {
  self: "Bạn tự xác nhận",
  system: "Hệ thống ghi nhận",
  approver: "Người phụ trách xác nhận",
};

export type EventCategory = "welcome" | "training" | "meeting" | "task";

export type ScheduleEvent = {
  id: string;
  title: string;
  date: string;
  time: string;
  durationMinutes: number;
  category: EventCategory;
  location?: string;
  description?: string;
  item?: PlanItem;
  state?: "done" | "waiting" | "overdue" | "pending";
};

function getPhaseShortName(phase: string): string {
  if (phase === "preboarding") return "Trước nhận việc";
  if (phase === "day1") return "Ngày 1";
  if (phase === "week1") return "Tuần 1";
  if (phase === "day30") return "Tháng 1";
  if (phase === "day60") return "Tháng 2";
  if (phase === "day90") return "Tháng 3";
  return phase;
}

function subscribeMobile(onChange: () => void) {
  const media = window.matchMedia("(max-width: 767px)");
  media.addEventListener("change", onChange);
  return () => media.removeEventListener("change", onChange);
}

/** Tìm khung giờ trống hợp lý nhất cho một task trên ngày cụ thể, không đè lên sự kiện khác */
function getSmartTimeForTask(
  assignedDate: string,
  existingEvents: ScheduleEvent[],
  index: number
): string {
  const eventsOnDay = existingEvents.filter((e) => e.date === assignedDate);

  function isSlotConflicting(timeStr: string, duration = 45): boolean {
    const [h, m] = timeStr.split(":").map(Number);
    const start = h * 60 + m;
    const end = start + duration;

    // Tránh khung nghỉ trưa 12:00 – 13:00
    if (start < 13 * 60 && end > 12 * 60) return true;

    for (const ev of eventsOnDay) {
      const [eh, em] = ev.time.split(":").map(Number);
      const estart = eh * 60 + em;
      const eend = estart + ev.durationMinutes;
      // Trùng giờ hoặc đè lên nhau
      if (start < eend && end > estart) {
        return true;
      }
    }
    return false;
  }

  // Danh sách các khung giờ ưu tiên trong ngày làm việc y tế (tránh giờ giao ban, giờ nghỉ)
  const candidateSlots = [
    "11:00",
    "15:45",
    "16:35",
    "10:45",
    "13:15",
    "08:45",
    "14:45",
    "09:15",
    "17:15",
  ];

  for (const slot of candidateSlots) {
    if (!isSlotConflicting(slot, 45)) {
      return slot;
    }
  }

  // Nếu ngày đó đã dày đặc sự kiện, dịch chuyển theo bước 20 phút
  const hour = 9 + (index % 7);
  const minute = (index * 20) % 60;
  return `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`;
}

/** Sinh danh sách sự kiện đón tiếp, tập huấn bệnh viện và các mốc deadline thực tế hài hòa */
function generateOnboardingEvents(
  startDateStr: string | undefined,
  nowStr: string,
  mentorName: string | null | undefined,
  department: string | null | undefined,
  items: PlanItem[]
): ScheduleEvent[] {
  const events: ScheduleEvent[] = [];
  const baseDate = startDateStr || nowStr;
  const dept = department || "chuyên môn";
  const mentor = mentorName || "BS. Khoa (Mentor khoa)";

  // 1. Ngày 1: Đón tiếp & Tiếp nhận vị trí
  events.push({
    id: "welcome-hr",
    title: "Đón tiếp nhân sự & Nhận thẻ làm việc, áo blouse y tế",
    date: baseDate,
    time: "08:00",
    durationMinutes: 60,
    category: "welcome",
    location: "Phòng Tổ chức Cán bộ (Tầng 2)",
    description: "Nhận thẻ nhân viên, biển tên bác sĩ/điều dưỡng, bàn giao 2 bộ áo blouse y tế và tài liệu nhập môn.",
  });
  events.push({
    id: "mentor-intro",
    title: `Gặp Mentor (${mentor}) & Tham quan Khoa ${dept}`,
    date: baseDate,
    time: "09:30",
    durationMinutes: 75,
    category: "meeting",
    location: `Phòng giao ban Khoa ${dept}`,
    description: "Làm quen kíp trực, nhận vị trí làm việc, nắm lịch giao ban và các tủ thuốc cấp cứu của khoa.",
  });
  events.push({
    id: "emr-training",
    title: "Cấp tài khoản & Hướng dẫn phần mềm Bệnh viện (HIS/EMR)",
    date: baseDate,
    time: "14:00",
    durationMinutes: 90,
    category: "training",
    location: "Phòng Đào tạo CNTT (Tầng 4)",
    description: "Được kích hoạt tài khoản bệnh án điện tử, học cách tra cứu xét nghiệm, ký số y lệnh và hồ sơ bệnh án.",
  });

  // 2. Ngày 2: Kiểm soát nhiễm khuẩn & Hồ sơ bệnh án
  const day2 = addDays(baseDate, 1);
  events.push({
    id: "training-infection",
    title: "Tập huấn Kiểm soát nhiễm khuẩn & Vệ sinh tay ngoại khoa",
    date: day2,
    time: "08:30",
    durationMinutes: 90,
    category: "training",
    location: "Hội trường Bệnh viện (Tầng 5)",
    description: "Khóa tập huấn bắt buộc theo quy định Bộ Y tế: quy trình vô khuẩn, vệ sinh tay ngoại khoa 6 bước và phân loại rác thải.",
  });
  events.push({
    id: "medical-records",
    title: "Quy chuẩn lập hồ sơ bệnh án & Mã hóa bệnh tật ICD-10",
    date: day2,
    time: "14:30",
    durationMinutes: 75,
    category: "training",
    location: "Phòng giao ban khoa",
    description: "Hướng dẫn thực hành ghi chép bệnh án điều trị nội trú, ngoại trú và tránh các lỗi thanh toán bảo hiểm y tế.",
  });

  // 3. Ngày 3: An toàn bức xạ & Cam kết bảo mật dữ liệu
  const day3 = addDays(baseDate, 2);
  events.push({
    id: "radiation-safety",
    title: "Tập huấn An toàn bức xạ & Phòng cháy chữa cháy y tế",
    date: day3,
    time: "09:00",
    durationMinutes: 90,
    category: "training",
    location: "Phòng Hội thảo Chuyên môn",
    description: "Quy tắc an toàn môi trường phòng X-quang/CT/MRI và quy trình ứng phó khẩn cấp cháy nổ cơ sở y tế.",
  });
  events.push({
    id: "nda-patient-data",
    title: "Ký cam kết Bảo mật dữ liệu người bệnh (Nghị định 13)",
    date: day3,
    time: "14:00",
    durationMinutes: 45,
    category: "welcome",
    location: "Phòng Nhân sự",
    description: "Cam kết tuân thủ nghiêm ngặt nguyên tắc bảo mật thông tin chẩn đoán, hình ảnh và danh tính người bệnh.",
  });

  // 4. Ngày 4: Quy trình Báo động đỏ cấp cứu
  const day4 = addDays(baseDate, 3);
  events.push({
    id: "code-red-cpr",
    title: "Tập huấn Quy trình Báo động đỏ (Code Red) & Cấp cứu ngưng tim (CPR)",
    date: day4,
    time: "10:00",
    durationMinutes: 90,
    category: "training",
    location: "Trung tâm Mô phỏng Lâm sàng",
    description: "Thực hành phối hợp liên chuyên khoa khi kích hoạt quy trình báo động đỏ cấp cứu người bệnh nguy kịch.",
  });

  // 5. Check-in 1-on-1 thứ Sáu hàng tuần
  const day5 = addDays(baseDate, 4);
  events.push({
    id: "mentor-weekly-checkin",
    title: `Check-in 1-on-1 định kỳ với Mentor (${mentor})`,
    date: day5,
    time: "15:30",
    durationMinutes: 60,
    category: "meeting",
    location: "Phòng Tư vấn Khoa",
    description: "Đánh giá kết quả tuần đầu tiên, giải đáp các thắc mắc thực hành chuyên môn và định hướng tuần tiếp theo.",
  });

  // 6. Tích hợp tất cả các Checklist Tasks của nhân viên với khung giờ phù hợp
  items.forEach((item, index) => {
    const { date: taskDate, time: taskTime } = scheduleOf(item);
    if (taskDate) {
      // Tìm khung giờ thông minh không bị đè lên các sự kiện đã có trên ngày đó
      const assignedTime = taskTime || getSmartTimeForTask(taskDate, events, index);
      events.push({
        id: `task-${item.id}`,
        title: item.title,
        date: taskDate,
        time: assignedTime,
        durationMinutes: 45,
        category: "task",
        item,
        state: stateOf(item),
        location: item.owner_name ? `Người phụ trách: ${item.owner_name}` : `Khoa ${dept}`,
        description: item.description || item.rationale?.reason || "Nhiệm vụ trong lộ trình onboarding của bạn.",
      });
    }
  });

  return events;
}

export interface PositionedEvent {
  event: ScheduleEvent;
  colIndex: number;
  totalCols: number;
}

/**
 * Thuật toán phân bổ layout thông minh (như Google Calendar / FullCalendar):
 * Tự động phát hiện các sự kiện trùng hoặc giao thoa khung giờ,
 * chia thành các cột phụ song song để KHÔNG BAO GIỜ bị đè lên nhau.
 */
export function layoutDayEvents(events: ScheduleEvent[]): PositionedEvent[] {
  if (events.length === 0) return [];

  // Chuyển đổi thời gian bắt đầu & kết thúc sang phút (tính từ 08:00)
  const parsed = events.map((ev) => {
    const [h, m] = ev.time.split(":").map(Number);
    const start = Math.max(0, (h - 8) * 60 + m);
    const end = start + ev.durationMinutes;
    return { event: ev, start, end };
  });

  // Sắp xếp: sự kiện bắt đầu sớm hơn xếp trước; nếu cùng giờ, thời lượng dài hơn xếp trước
  parsed.sort((a, b) => a.start - b.start || (b.end - b.start) - (a.end - a.start));

  // Gom các sự kiện có va chạm vào cùng một cụm (collision cluster)
  const clusters: typeof parsed[] = [];
  let currentCluster: typeof parsed = [];
  let clusterEnd = -1;

  for (const item of parsed) {
    if (currentCluster.length === 0) {
      currentCluster.push(item);
      clusterEnd = item.end;
    } else if (item.start < clusterEnd) {
      // Có giao thoa thời gian với cụm hiện tại
      currentCluster.push(item);
      clusterEnd = Math.max(clusterEnd, item.end);
    } else {
      // Bắt đầu cụm mới
      clusters.push(currentCluster);
      currentCluster = [item];
      clusterEnd = item.end;
    }
  }
  if (currentCluster.length > 0) {
    clusters.push(currentCluster);
  }

  const result: PositionedEvent[] = [];

  for (const cluster of clusters) {
    // Greedy column allocation: xếp từng sự kiện vào cột phụ đầu tiên còn trống
    const columns: number[] = [];
    const assignments: { event: ScheduleEvent; colIndex: number }[] = [];

    for (const item of cluster) {
      let placedCol = -1;
      for (let c = 0; c < columns.length; c++) {
        if (columns[c] <= item.start) {
          placedCol = c;
          columns[c] = item.end;
          break;
        }
      }
      if (placedCol === -1) {
        placedCol = columns.length;
        columns.push(item.end);
      }
      assignments.push({ event: item.event, colIndex: placedCol });
    }

    const totalCols = columns.length;
    for (const assign of assignments) {
      result.push({
        event: assign.event,
        colIndex: assign.colIndex,
        totalCols,
      });
    }
  }

  return result;
}

/** Xuất file iCalendar (.ics) chuẩn RFC 5545 */
function exportToIcs(events: ScheduleEvent[], weekTitle: string) {
  const icsLines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//Onboarding Buddy//Healthcare System//VI",
    "CALSCALE:GREGORIAN",
    "METHOD:PUBLISH",
    `X-WR-CALNAME:Lich Onboarding - ${weekTitle}`,
    "X-WR-TIMEZONE:Asia/Ho_Chi_Minh",
  ];

  events.forEach((ev) => {
    const dateFormatted = ev.date.replace(/-/g, "");
    const timeFormatted = ev.time.replace(/:/g, "") + "00";
    const [hours, mins] = ev.time.split(":").map(Number);
    const endTotalMins = hours * 60 + mins + ev.durationMinutes;
    const endH = String(Math.floor(endTotalMins / 60)).padStart(2, "0");
    const endM = String(endTotalMins % 60).padStart(2, "0");
    const endTimeFormatted = `${endH}${endM}00`;

    icsLines.push(
      "BEGIN:VEVENT",
      `UID:${ev.id}@onboarding-buddy.vin`,
      `DTSTAMP:${dateFormatted}T${timeFormatted}Z`,
      `DTSTART:${dateFormatted}T${timeFormatted}`,
      `DTEND:${dateFormatted}T${endTimeFormatted}`,
      `SUMMARY:${ev.title}`,
      `LOCATION:${ev.location || "Bệnh viện"}`,
      `DESCRIPTION:${ev.description || ev.title}`,
      "STATUS:CONFIRMED",
      "END:VEVENT"
    );
  });

  icsLines.push("END:VCALENDAR");

  const blob = new Blob([icsLines.join("\r\n")], { type: "text/calendar;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `lich_onboarding_${weekTitle.replace(/[^a-zA-Z0-9]/g, "_")}.ics`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

export function Checklist() {
  const { profile, items, error, reload } = useMe();
  const now = today();
  const [date, setDate] = useState(now);
  const [chosenView, setChosenView] = useState<"week" | "day" | null>(null);
  const [filters, setFilters] = useState(FILTERS.map((filter) => filter.id));
  const [mainView, setMainView] = useState<"calendar" | "phases" | "kanban">("calendar");
  const [searchQuery, setSearchQuery] = useState("");
  const [readingItem, setReadingItem] = useState<PlanItem | null>(null);
  const [selectedEvent, setSelectedEvent] = useState<ScheduleEvent | null>(null);

  const scrollRef = useRef<HTMLDivElement>(null);
  const mobile = useSyncExternalStore(
    subscribeMobile,
    () => window.matchMedia("(max-width: 767px)").matches,
    () => false,
  );
  const view = chosenView ?? (mobile ? "day" : "week");
  const dates = view === "day" ? [date] : weekDates(date);

  // Tính lịch và trạng thái của từng mục checklist
  const scheduled = items.map((item) => ({ item, state: stateOf(item), ...scheduleOf(item) }));

  // Sinh toàn bộ sự kiện thực tế hài hòa
  const allEvents = useMemo(() => {
    return generateOnboardingEvents(
      profile?.start_date,
      now,
      profile?.mentor_name,
      profile?.department,
      items
    );
  }, [profile?.start_date, profile?.mentor_name, profile?.department, now, items]);

  // Lọc checklist theo checkboxes sidebar
  const filterMatched = scheduled.filter((entry) =>
    FILTERS.some(
      (filter) => filters.includes(filter.id) && filter.statuses.includes(entry.state),
    ),
  );

  // Lọc danh sách checklist theo từ khóa tìm kiếm
  const visible = filterMatched.filter((entry) => {
    if (!searchQuery.trim()) return true;
    const q = searchQuery.toLowerCase().trim();
    return (
      entry.item.title.toLowerCase().includes(q) ||
      (entry.item.description && entry.item.description.toLowerCase().includes(q)) ||
      (entry.item.owner_name && entry.item.owner_name.toLowerCase().includes(q))
    );
  });

  // Lọc sự kiện hiển thị trên Lưới Lịch biểu
  const visibleCalendarEvents = useMemo(() => {
    return allEvents.filter((ev) => {
      // Nếu là task, tuân theo bộ lọc checkbox sidebar
      if (ev.item && ev.state) {
        const matchesSidebar = FILTERS.some(
          (f) => filters.includes(f.id) && f.statuses.includes(ev.state!)
        );
        if (!matchesSidebar) return false;
      }

      // Lọc theo tìm kiếm
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase().trim();
        const matchTitle = ev.title.toLowerCase().includes(q);
        const matchLoc = ev.location?.toLowerCase().includes(q) ?? false;
        const matchDesc = ev.description?.toLowerCase().includes(q) ?? false;
        if (!matchTitle && !matchLoc && !matchDesc) return false;
      }

      return true;
    });
  }, [allEvents, filters, searchQuery]);

  const month = `${date.slice(0, 7)}-01`;
  const monthStart = weekDates(month)[0];
  const monthDates = Array.from({ length: 42 }, (_, index) =>
    addDays(monthStart, index),
  );

  const timedEvents = visibleCalendarEvents.filter((ev) => dates.includes(ev.date) && ev.time);
  const firstHour = timedEvents.length
    ? Math.min(...timedEvents.map((ev) => Number(ev.time.slice(0, 2))))
    : 8;
  const scrollOffset = Math.max(0, (firstHour - 8) * 60);

  useEffect(() => {
    if (scrollRef.current && mainView === "calendar") {
      scrollRef.current.scrollTop = scrollOffset;
    }
  }, [date, view, scrollOffset, mainView]);

  function moveMonth(amount: number) {
    const current = new Date(`${month}T00:00:00Z`);
    current.setUTCMonth(current.getUTCMonth() + amount);
    setDate(current.toISOString().slice(0, 10));
  }

  function eventsForDay(day: string) {
    return visibleCalendarEvents.filter((ev) => ev.date === day);
  }

  function eventOffset(time: string) {
    const [hours, minutes] = time.split(":").map(Number);
    return Math.max(0, (hours - 8 + minutes / 60) * 60);
  }

  function eventHeight(durationMinutes: number) {
    return Math.max(48, Math.min(220, (durationMinutes / 60) * 60 - 4));
  }

  // Dữ liệu cho chế độ Kanban
  const kanbanTodo = visible.filter((e) => e.state === "pending" || e.state === "overdue").sort(
    (a, b) => Number(b.state === "overdue") - Number(a.state === "overdue")
  );
  const kanbanWaiting = visible.filter((e) => e.state === "waiting");
  const kanbanDone = visible.filter((e) => e.state === "done");
  const overdueCount = scheduled.filter((e) => e.state === "overdue").length;

  const currentWeekTitle = view === "week"
    ? `${formatDate(dates[0], { day: "numeric", month: "short" })} – ${formatDate(dates[6], { day: "numeric", month: "short", year: "numeric" })}`
    : formatDate(date, { day: "numeric", month: "long", year: "numeric" });

  return (
    <div className="task-calendar">
      {/* SIDEBAR BỘ LỌC VÀ TIẾN ĐỘ TỔNG QUAN */}
      <aside className="calendar-sidebar">
        {mainView === "calendar" && (
          <div className="sidebar-section calendar-mini-box">
            <div className="mini-calendar-heading">
              <strong>
                {formatDate(month, { month: "long", year: "numeric" })}
              </strong>
              <div className="mini-calendar-arrows">
                <button
                  type="button"
                  className="icon-button-subtle"
                  aria-label="Tháng trước"
                  onClick={() => moveMonth(-1)}
                >
                  <ChevronLeft size={15} />
                </button>
                <button
                  type="button"
                  className="icon-button-subtle"
                  aria-label="Tháng sau"
                  onClick={() => moveMonth(1)}
                >
                  <ChevronRight size={15} />
                </button>
              </div>
            </div>
            <div className="mini-calendar">
              {["T2", "T3", "T4", "T5", "T6", "T7", "CN"].map((label) => (
                <span key={label}>{label}</span>
              ))}
              {monthDates.map((day) => (
                <button
                  type="button"
                  key={day}
                  aria-label={formatDate(day, {
                    day: "numeric",
                    month: "long",
                    year: "numeric",
                  })}
                  aria-pressed={date === day}
                  className={`${day === date ? "selected" : ""} ${day.slice(0, 7) !== date.slice(0, 7) ? "outside-month" : ""}`}
                  onClick={() => setDate(day)}
                >
                  {Number(day.slice(-2))}
                </button>
              ))}
            </div>
          </div>
        )}

        {/* THẺ THÔNG TIN CA LÀM VIỆC & MENTOR CỦA NHÂN VIÊN */}
        {profile && (
          <div className="sidebar-section profile-info-card">
            <div className="info-row">
              <span className="info-icon mentor">🤝</span>
              <div>
                <span className="info-lbl">Mentor hướng dẫn</span>
                <strong className="info-name">{profile.mentor_name || "BS. Khoa"}</strong>
              </div>
            </div>
            <div className="info-divider" />
            <div className="info-row">
              <span className="info-icon shift">⏰</span>
              <div>
                <span className="info-lbl">Ca làm việc</span>
                <strong className="info-name">{profile.shift || "Hành chính (07:30 – 16:30)"}</strong>
              </div>
            </div>
          </div>
        )}

        <fieldset className="sidebar-section filter-fieldset">
          <legend className="filter-legend">Trạng thái công việc</legend>
          {FILTERS.map((filter) => {
            const count = scheduled.filter((entry) => filter.statuses.includes(entry.state)).length;
            return (
              <label key={filter.id} className={`filter-checkbox-row ${filter.id}`}>
                <input
                  type="checkbox"
                  checked={filters.includes(filter.id)}
                  onChange={(event) =>
                    setFilters((cur) =>
                      event.target.checked
                        ? [...cur, filter.id]
                        : cur.filter((item) => item !== filter.id),
                    )
                  }
                />
                <span className="filter-text">{filter.label}</span>
                <span className="filter-pill-num">{count}</span>
              </label>
            );
          })}
        </fieldset>

        {overdueCount > 0 && (
          <div className="sidebar-overdue-alert" role="alert">
            <AlertTriangle size={15} aria-hidden="true" />
            <div>
              <strong>{overdueCount} việc quá hạn</strong>
              <p>Hãy hoàn tất sớm để đảm bảo tiến độ thử việc.</p>
            </div>
          </div>
        )}

        <div className="sidebar-section progress-box">
          <div className="progress-label-row">
            <span>Tiến độ hành trình</span>
            <strong>{progressOf(items)}%</strong>
          </div>
          <Progress value={progressOf(items)} />
          <p className="progress-sub">{scheduled.filter((entry) => entry.state === "done").length}/{items.length} việc hoàn thành</p>
        </div>

        {error && (
          <p role="alert" className="inline-notice warning">
            {error}
          </p>
        )}
      </aside>

      {/* KHU VỰC NỘI DUNG CHÍNH */}
      <section className="calendar-main" aria-label="Lịch công việc onboarding">
        {/* THANH ĐIỀU HƯỚNG TỔNG HỢP (UNIFIED CLEAN TOOLBAR) */}
        <header className="unified-toolbar">
          <div className="toolbar-left-group">
            {/* Bộ chuyển đổi 3 chế độ xem (Segmented Control phong cách tối giản) */}
            <div className="view-segmented-control" role="tablist" aria-label="Chế độ xem">
              <button
                type="button"
                role="tab"
                aria-selected={mainView === "calendar"}
                className={`segmented-tab ${mainView === "calendar" ? "active" : ""}`}
                onClick={() => setMainView("calendar")}
              >
                <CalendarDays size={14} aria-hidden="true" />
                <span>Lịch công tác</span>
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mainView === "phases"}
                className={`segmented-tab ${mainView === "phases" ? "active" : ""}`}
                onClick={() => setMainView("phases")}
              >
                <ListChecks size={14} aria-hidden="true" />
                <span>4 giai đoạn</span>
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mainView === "kanban"}
                className={`segmented-tab ${mainView === "kanban" ? "active" : ""}`}
                onClick={() => setMainView("kanban")}
              >
                <Columns3 size={14} aria-hidden="true" />
                <span>Kanban</span>
              </button>
            </div>

            {/* Điều hướng lịch ngày/tuần (chỉ hiện khi xem Lịch biểu) */}
            {mainView === "calendar" && (
              <div className="calendar-quick-nav">
                <button
                  type="button"
                  className="today-pill-btn"
                  onClick={() => setDate(now)}
                >
                  Hôm nay
                </button>
                <div className="nav-arrow-group">
                  <button
                    type="button"
                    className="nav-arrow-btn"
                    aria-label={view === "week" ? "Tuần trước" : "Ngày trước"}
                    onClick={() => setDate(addDays(date, view === "week" ? -7 : -1))}
                  >
                    <ChevronLeft size={16} />
                  </button>
                  <button
                    type="button"
                    className="nav-arrow-btn"
                    aria-label={view === "week" ? "Tuần sau" : "Ngày sau"}
                    onClick={() => setDate(addDays(date, view === "week" ? 7 : 1))}
                  >
                    <ChevronRight size={16} />
                  </button>
                </div>
                <h2 className="current-range-heading">{currentWeekTitle}</h2>
              </div>
            )}
          </div>

          <div className="toolbar-right-group">
            {/* Ô tìm kiếm gọn gàng */}
            <div className="compact-search-box">
              <Search size={13} className="search-ico" aria-hidden="true" />
              <input
                type="text"
                placeholder="Tìm việc, phòng học..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                aria-label="Tìm kiếm"
              />
              {searchQuery && (
                <button
                  type="button"
                  className="search-reset"
                  onClick={() => setSearchQuery("")}
                  aria-label="Xóa"
                >
                  ✕
                </button>
              )}
            </div>

            {mainView === "calendar" && (
              <>
                <select
                  aria-label="Dạng lịch"
                  value={view}
                  onChange={(event) =>
                    setChosenView(event.target.value as "week" | "day")
                  }
                  className="calendar-scope-select"
                >
                  <option value="week">Tuần</option>
                  <option value="day">Ngày</option>
                </select>

                <button
                  type="button"
                  className="ics-export-button"
                  title="Tải file .ics để thêm vào Google Calendar hoặc Apple Calendar"
                  onClick={() => exportToIcs(visibleCalendarEvents, currentWeekTitle)}
                >
                  <Download size={13} aria-hidden="true" />
                  <span>Xuất .ics</span>
                </button>
              </>
            )}
          </div>
        </header>

        {/* 1. CHẾ ĐỘ XEM: LỊCH BIỂU (THIẾT KẾ ĐẦY ĐẶN & HÀI HÒA) */}
        {mainView === "calendar" && (
          <div className="calendar-grid-wrapper">
            <div ref={scrollRef} className="calendar-scroll">
              <div
                className={`calendar-grid ${view}`}
                style={{ "--day-count": dates.length } as CSSProperties}
              >
                {/* TIÊU ĐỀ CỘT NGÀY */}
                <div className="calendar-day-headings">
                  <span className="calendar-timezone">GMT+7</span>
                  {dates.map((day) => (
                    <button
                      type="button"
                      key={day}
                      className={`calendar-day-title ${day === now ? "today" : ""}`}
                      onClick={() => {
                        setDate(day);
                        setChosenView("day");
                      }}
                    >
                      <span className="day-name">{formatDate(day, { weekday: "short" })}</span>
                      <span className="day-num">{Number(day.slice(-2))}</span>
                    </button>
                  ))}
                </div>

                {/* DẢI CA LÀM VIỆC & TỔNG QUAN NHIỆM VỤ TRONG NGÀY */}
                <div className="calendar-all-day">
                  <span>Ca trực</span>
                  {dates.map((day) => {
                    const dayTasks = eventsForDay(day).filter((e) => e.category === "task");
                    const dayTasksDone = dayTasks.filter((e) => e.state === "done");
                    return (
                      <div key={day} className="calendar-shift-cell">
                        <span className="shift-pill">
                          {profile?.shift ? "Ca trực khoa" : "Ca hành chính"}
                        </span>
                        {dayTasks.length > 0 && (
                          <span
                            className={`day-task-count-pill ${dayTasksDone.length === dayTasks.length ? "all-done" : ""}`}
                            title={`${dayTasksDone.length}/${dayTasks.length} nhiệm vụ đã xong`}
                          >
                            {dayTasksDone.length === dayTasks.length
                              ? "✓ Xong"
                              : `${dayTasks.length} việc`}
                          </span>
                        )}
                      </div>
                    );
                  })}
                </div>

                {/* LƯỚI GIỜ & CÁC THẺ SỰ KIỆN KHÔNG BỊ ĐÈ LÊN NHAU */}
                <div className="calendar-hours">
                  <div className="calendar-hour-labels" aria-hidden="true">
                    {HOURS.map((hour) => (
                      <span key={hour}>{String(hour).padStart(2, "0")}:00</span>
                    ))}
                  </div>

                  {dates.map((day) => {
                    const dayEvents = eventsForDay(day);
                    const positionedEvents = layoutDayEvents(dayEvents);

                    // Điểm mốc thời gian thực hiện tại nếu là hôm nay
                    const currentHour = new Date().getHours();
                    const currentMinute = new Date().getMinutes();
                    const isCurrentTimeInRange = currentHour >= 8 && currentHour < 18;
                    const currentTimeTop = (currentHour - 8 + currentMinute / 60) * 60;

                    return (
                      <div
                        key={day}
                        className={`calendar-day-column ${day === now ? "today" : ""}`}
                        aria-label={formatDate(day, {
                          day: "numeric",
                          month: "long",
                        })}
                      >
                        {/* Dải bóng giờ nghỉ trưa nhẹ nhàng tại khung 12h */}
                        <div className="lunch-rest-strip" aria-hidden="true">
                          <span>Nghỉ trưa · 12:00 – 13:00</span>
                        </div>

                        {/* Điểm mốc thời gian thực hiện tại nếu là hôm nay */}
                        {day === now && isCurrentTimeInRange && (
                          <div
                            className="calendar-current-time-marker"
                            style={{ top: `${currentTimeTop}px` }}
                            aria-hidden="true"
                            title={`Hiện tại: ${String(currentHour).padStart(2, "0")}:${String(currentMinute).padStart(2, "0")}`}
                          >
                            <span className="current-time-dot" />
                            <span className="current-time-line" />
                          </div>
                        )}

                        {positionedEvents.map(({ event: ev, colIndex, totalCols }) => {
                          const isTask = ev.category === "task";
                          const isSplit = totalCols > 1;

                          return (
                            <div
                              key={ev.id}
                              className={`calendar-timed-event cat-${ev.category} ${ev.state ? `state-${ev.state}` : ""} ${isSplit ? "is-split" : ""} ${ev.durationMinutes < 60 ? "short-event" : ""}`}
                              style={{
                                top: `${eventOffset(ev.time)}px`,
                                height: `${eventHeight(ev.durationMinutes)}px`,
                                left: isSplit ? `calc(${(colIndex * 100) / totalCols}% + 2px)` : "3px",
                                width: isSplit ? `calc(${100 / totalCols}% - 4px)` : "calc(100% - 6px)",
                                zIndex: 2 + colIndex,
                              }}
                              onClick={() => {
                                if (isTask && ev.item) {
                                  if (isReadingTask(ev.item)) {
                                    setReadingItem(ev.item);
                                  } else {
                                    setSelectedEvent(ev);
                                  }
                                } else {
                                  setSelectedEvent(ev);
                                }
                              }}
                              role="button"
                              tabIndex={0}
                              title={`${ev.time} - ${ev.title} (${ev.location || ""})`}
                            >
                              <div className="event-inner">
                                <div className="event-header-line">
                                  <span className="event-time-badge">{ev.time}</span>
                                  {ev.state === "done" && <span className="event-status-tag done">✓</span>}
                                  {ev.state === "overdue" && <span className="event-status-tag overdue">Quá hạn</span>}
                                </div>
                                <div className="event-name">{ev.title}</div>
                                {ev.location && ev.durationMinutes >= 60 && !isSplit && (
                                  <div className="event-venue">
                                    <MapPin size={9} aria-hidden="true" />
                                    <span>{ev.location}</span>
                                  </div>
                                )}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>

            <footer className="calendar-footer-legend">
              <div className="legend-items">
                <span className="legend-item"><span className="legend-dot welcome" /> Đón tiếp & Thủ tục</span>
                <span className="legend-item"><span className="legend-dot training" /> Tập huấn chuyên môn</span>
                <span className="legend-item"><span className="legend-dot meeting" /> Gặp Mentor khoa</span>
                <span className="legend-item"><span className="legend-dot task" /> Hạn chót checklist</span>
              </div>
              <span className="legend-tip">Bấm vào sự kiện để xem chi tiết địa điểm và hướng dẫn.</span>
            </footer>
          </div>
        )}

        {/* 2. CHẾ ĐỘ XEM: DANH SÁCH 4 GIAI ĐOẠN (TIMELINE / PHASE LIST) */}
        {mainView === "phases" && (
          <div className="phase-list-view">
            {FOUR_PHASE_GROUPS.map((group) => {
              const allGroupItems = scheduled.filter((entry) =>
                group.phases.includes(entry.item.phase)
              );
              const groupDoneCount = allGroupItems.filter((e) => e.state === "done").length;
              const groupTotalCount = allGroupItems.length;
              const groupProgress = groupTotalCount > 0 ? Math.round((groupDoneCount / groupTotalCount) * 100) : 0;

              const visibleGroupEntries = visible.filter((entry) =>
                group.phases.includes(entry.item.phase)
              );

              return (
                <section key={group.id} className="phase-group-section">
                  <header className="phase-group-header">
                    <div className="phase-header-left">
                      <span className={`phase-badge ${group.tagColor}`}>{group.badge}</span>
                      <div>
                        <h3 className="phase-title">{group.title}</h3>
                        <p className="phase-subtitle">{group.subtitle}</p>
                      </div>
                    </div>
                    <div className="phase-header-right">
                      <div className="phase-stats">
                        <span className="phase-count-text">
                          <strong>{groupDoneCount}</strong>/{groupTotalCount} việc ({groupProgress}%)
                        </span>
                        <div className="phase-mini-progress">
                          <div className="phase-progress-bar" style={{ width: `${groupProgress}%` }} />
                        </div>
                      </div>
                    </div>
                  </header>

                  <div className="phase-items-list">
                    {visibleGroupEntries.length === 0 ? (
                      <div className="phase-empty-notice">
                        {allGroupItems.length === 0
                          ? "Giai đoạn này không có công việc nào trong kế hoạch của bạn."
                          : "Không có công việc nào khớp với bộ lọc hoặc từ khóa tìm kiếm."}
                      </div>
                    ) : (
                      visibleGroupEntries.map(({ item, state, date: taskDate, time: taskTime }) => {
                        const reading = isReadingTask(item);
                        const departmentReview = isDepartmentReviewTask(item);

                        return (
                          <article key={item.id} className={`phase-task-card state-${state}`}>
                            <div className="phase-task-status-indicator" aria-hidden="true">
                              {state === "done" ? (
                                <CheckCircle2 size={18} className="icon-done" />
                              ) : state === "overdue" ? (
                                <AlertTriangle size={18} className="icon-overdue" />
                              ) : state === "waiting" ? (
                                <ShieldCheck size={18} className="icon-waiting" />
                              ) : (
                                <Clock3 size={18} className="icon-pending" />
                              )}
                            </div>

                            <div className="phase-task-body">
                              <div className="phase-task-top-row">
                                <span className={`task-state-pill pill-${state}`}>
                                  {departmentReview && state === "waiting"
                                    ? "Chờ khoa đánh giá"
                                    : STATE_LABELS[state]}
                                </span>
                                {item.required && (
                                  <span className="task-required-tag">Bắt buộc</span>
                                )}
                                {reading && (
                                  <span className="task-type-tag">
                                    <BookOpen size={11} aria-hidden="true" /> Đọc tài liệu
                                  </span>
                                )}
                                {departmentReview && (
                                  <span className="task-type-tag">
                                    <ShieldCheck size={11} aria-hidden="true" /> Đánh giá chuyên môn
                                  </span>
                                )}
                              </div>

                              <h4 className="phase-task-title">{item.title}</h4>

                              {(item.description || item.rationale?.reason) && (
                                <p className="phase-task-desc">
                                  {item.description || item.rationale?.reason}
                                </p>
                              )}

                              <div className="phase-task-meta">
                                <span className="meta-item">
                                  <Clock size={12} aria-hidden="true" />
                                  {taskDate
                                    ? `${formatDate(taskDate, { day: "numeric", month: "short" })}${taskTime ? ` lúc ${taskTime}` : ""}`
                                    : "Hạn trong giai đoạn"}
                                </span>
                                <span className="meta-item">
                                  <ShieldCheck size={12} aria-hidden="true" />
                                  {departmentReview
                                    ? "Phụ trách khoa đánh giá"
                                    : VERIFY_LABELS[item.verify_by]}
                                </span>
                                {item.owner_name && (
                                  <span className="meta-item">
                                    <UserRound size={12} aria-hidden="true" />
                                    {item.owner_name}
                                  </span>
                                )}
                              </div>
                            </div>

                            <div className="phase-task-actions">
                              {reading && (
                                <button
                                  type="button"
                                  className="button secondary small"
                                  onClick={() => setReadingItem(item)}
                                >
                                  <BookOpen size={13} aria-hidden="true" />
                                  <span>Đọc tài liệu</span>
                                </button>
                              )}
                              <Link
                                href={`/me/checklist/${item.id}`}
                                className={`button ${state === "done" ? "secondary" : "primary"} small`}
                              >
                                <span>{state === "done" ? "Chi tiết" : "Mở làm"}</span>
                                <ArrowRight size={13} aria-hidden="true" />
                              </Link>
                            </div>
                          </article>
                        );
                      })
                    )}
                  </div>
                </section>
              );
            })}
          </div>
        )}

        {/* 3. CHẾ ĐỘ XEM: BẢNG KANBAN (3 CỘT TRỰC QUAN) */}
        {mainView === "kanban" && (
          <div className="kanban-view">
            {/* CỘT 1: CẦN LÀM */}
            <div className="kanban-column column-todo">
              <header className="kanban-column-header header-todo">
                <div className="kanban-header-title">
                  <ListTodo size={15} aria-hidden="true" />
                  <h3>Cần làm</h3>
                </div>
                <span className="kanban-count-badge badge-todo">{kanbanTodo.length}</span>
              </header>

              <div className="kanban-column-cards">
                {kanbanTodo.length === 0 ? (
                  <div className="kanban-empty">
                    <CheckCircle2 size={22} className="empty-icon" />
                    <p>Tuyệt vời! Không còn việc nào cần làm.</p>
                  </div>
                ) : (
                  kanbanTodo.map(({ item, state, date: taskDate, time: taskTime }) => (
                    <article key={item.id} className={`kanban-card ${state === "overdue" ? "is-overdue" : ""}`}>
                      <div className="kanban-card-top">
                        <span className="kanban-phase-tag">{getPhaseShortName(item.phase)}</span>
                        {state === "overdue" ? (
                          <span className="kanban-status-badge badge-overdue">Quá hạn</span>
                        ) : (
                          item.required && <span className="kanban-required-dot" title="Bắt buộc">Bắt buộc</span>
                        )}
                      </div>

                      <h4 className="kanban-card-title">{item.title}</h4>

                      <div className="kanban-card-meta">
                        <span className="meta-time">
                          <Clock size={11} aria-hidden="true" />
                          {taskDate ? formatDate(taskDate, { day: "numeric", month: "short" }) : "Trong giai đoạn"}
                          {taskTime ? ` · ${taskTime}` : ""}
                        </span>
                        <span className="meta-verifier">
                          {VERIFY_LABELS[item.verify_by]}
                        </span>
                      </div>

                      <div className="kanban-card-footer">
                        {isReadingTask(item) && (
                          <button
                            type="button"
                            className="kanban-quick-btn"
                            onClick={() => setReadingItem(item)}
                          >
                            <BookOpen size={11} aria-hidden="true" /> Đọc
                          </button>
                        )}
                        <Link href={`/me/checklist/${item.id}`} className="kanban-open-link">
                          <span>Mở việc</span>
                          <ArrowRight size={11} aria-hidden="true" />
                        </Link>
                      </div>
                    </article>
                  ))
                )}
              </div>
            </div>

            {/* CỘT 2: ĐANG CHỜ DUYỆT */}
            <div className="kanban-column column-waiting">
              <header className="kanban-column-header header-waiting">
                <div className="kanban-header-title">
                  <ShieldCheck size={15} aria-hidden="true" />
                  <h3>Đang chờ duyệt</h3>
                </div>
                <span className="kanban-count-badge badge-waiting">{kanbanWaiting.length}</span>
              </header>

              <div className="kanban-column-cards">
                {kanbanWaiting.length === 0 ? (
                  <div className="kanban-empty">
                    <p>Chưa có mục nào đang chờ người phụ trách xác nhận.</p>
                  </div>
                ) : (
                  kanbanWaiting.map(({ item }) => {
                    const departmentReview = isDepartmentReviewTask(item);
                    return (
                      <article key={item.id} className="kanban-card is-waiting">
                        <div className="kanban-card-top">
                          <span className="kanban-phase-tag">{getPhaseShortName(item.phase)}</span>
                          <span className="kanban-status-badge badge-waiting">
                            {departmentReview ? "Khoa đánh giá" : "Chờ duyệt"}
                          </span>
                        </div>

                        <h4 className="kanban-card-title">{item.title}</h4>

                        <div className="kanban-card-meta">
                          <span className="meta-verifier">
                            <ShieldCheck size={11} aria-hidden="true" />
                            {departmentReview ? "Phụ trách khoa" : item.owner_name ?? "HR / Mentor xác nhận"}
                          </span>
                        </div>

                        <div className="kanban-card-footer">
                          <Link href={`/me/checklist/${item.id}`} className="kanban-open-link">
                            <span>Xem minh chứng</span>
                            <ArrowRight size={11} aria-hidden="true" />
                          </Link>
                        </div>
                      </article>
                    );
                  })
                )}
              </div>
            </div>

            {/* CỘT 3: ĐÃ HOÀN THÀNH */}
            <div className="kanban-column column-done">
              <header className="kanban-column-header header-done">
                <div className="kanban-header-title">
                  <CheckCircle2 size={15} aria-hidden="true" />
                  <h3>Đã hoàn thành</h3>
                </div>
                <span className="kanban-count-badge badge-done">{kanbanDone.length}</span>
              </header>

              <div className="kanban-column-cards">
                {kanbanDone.length === 0 ? (
                  <div className="kanban-empty">
                    <p>Chưa có công việc nào hoàn thành.</p>
                  </div>
                ) : (
                  kanbanDone.map(({ item }) => (
                    <article key={item.id} className="kanban-card is-done">
                      <div className="kanban-card-top">
                        <span className="kanban-phase-tag">{getPhaseShortName(item.phase)}</span>
                        <span className="kanban-status-badge badge-done">✓ Đã xong</span>
                      </div>

                      <h4 className="kanban-card-title">{item.title}</h4>

                      <div className="kanban-card-footer">
                        <Link href={`/me/checklist/${item.id}`} className="kanban-open-link">
                          <span>Xem chi tiết</span>
                          <ArrowRight size={11} aria-hidden="true" />
                        </Link>
                      </div>
                    </article>
                  ))
                )}
              </div>
            </div>
          </div>
        )}
      </section>

      {/* POPUP CHI TIẾT SỰ KIỆN GỌN GÀNG, SANG TRỌNG */}
      {selectedEvent && (
        <div className="event-detail-modal-overlay" onClick={() => setSelectedEvent(null)}>
          <div className="event-detail-modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-top-bar">
              <span className={`modal-cat-badge cat-${selectedEvent.category}`}>
                {selectedEvent.category === "welcome" && "Sự kiện đón tiếp nhân sự"}
                {selectedEvent.category === "training" && "Khóa tập huấn chuyên môn"}
                {selectedEvent.category === "meeting" && "Cuộc gặp người hướng dẫn"}
                {selectedEvent.category === "task" && "Nhiệm vụ trong checklist"}
              </span>
              <button
                type="button"
                className="icon-button-close"
                onClick={() => setSelectedEvent(null)}
                aria-label="Đóng"
              >
                <X size={15} />
              </button>
            </div>

            <h3 className="modal-event-title">{selectedEvent.title}</h3>

            <div className="modal-event-meta-box">
              <div className="meta-line">
                <Clock size={14} className="meta-ico" />
                <span>
                  {formatDate(selectedEvent.date, { weekday: "long", day: "numeric", month: "long" })} ·{" "}
                  <strong>{selectedEvent.time}</strong> ({selectedEvent.durationMinutes} phút)
                </span>
              </div>
              {selectedEvent.location && (
                <div className="meta-line">
                  <MapPin size={14} className="meta-ico" />
                  <span>{selectedEvent.location}</span>
                </div>
              )}
            </div>

            {selectedEvent.description && (
              <p className="modal-event-desc">{selectedEvent.description}</p>
            )}

            <div className="modal-event-actions">
              {selectedEvent.item ? (
                <Link
                  href={`/me/checklist/${selectedEvent.item.id}`}
                  className="button primary full"
                  onClick={() => setSelectedEvent(null)}
                >
                  <span>Mở công việc & nộp minh chứng</span>
                  <ArrowRight size={14} />
                </Link>
              ) : (
                <button
                  type="button"
                  className="button secondary full"
                  onClick={() => setSelectedEvent(null)}
                >
                  Đã ghi nhận lịch trình
                </button>
              )}
            </div>
          </div>
        </div>
      )}

      {/* MODAL ĐỌC TÀI LIỆU NHANH TRỰC TIẾP */}
      {readingItem && (
        <TaskSourcePreview
          item={readingItem}
          autoOpen
          onAcknowledged={() => {
            reload();
            setReadingItem(null);
          }}
          onClose={() => setReadingItem(null)}
        />
      )}
    </div>
  );
}
