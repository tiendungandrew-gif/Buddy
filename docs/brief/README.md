# Brief — BO-06: Onboarding Buddy Agent

| | |
|---|---|
| **Mã đề** | BO-06 |
| **Đội** | P-145 |
| **Phiên bản** | v0.2 — 2026-09-30 |
| **Miền áp dụng** | Hệ thống y tế X (chính) + Doanh nghiệp bất động sản X (mở rộng) |

---

## 1. Bối cảnh

Nhân viên mới trong tuần đầu không biết hôm nay phải làm gì, hỏi ai, nộp giấy tờ ở
đâu. Tài liệu onboarding nằm rải rác ở email, Drive, sổ tay giấy và viết chung cho
mọi vị trí. HR phải kèm thủ công từng người, trả lời đi trả lời lại cùng một nhóm
câu hỏi, và theo dõi tiến độ bằng Excel với tin nhắn.

Hệ quả: nhân viên chờ tài khoản mà ngồi không, làm sai thủ tục, trải nghiệm tuần
đầu kém dẫn tới nghỉ việc sớm; tổ chức không có audit trail cho việc cấp quyền —
rủi ro lớn khi hệ thống chạm tới dữ liệu bệnh nhân.

## 2. Vấn đề cần giải

Cần một **agent có trạng thái, chạy dài ngày** (không phải chatbot hỏi đáp) làm bốn việc:

1. Sinh lộ trình onboarding cá nhân hoá: HR thả danh sách trúng tuyển (Excel) + CV,
   agent đọc CV và sinh lộ trình riêng từng người, luôn phủ đủ bộ yêu cầu bắt buộc của
   vị trí; HR duyệt.
2. Giao và theo dõi checklist (khai báo hồ sơ, cấp tài khoản, đào tạo bắt buộc).
3. Trả lời thắc mắc về quy trình, chính sách, người liên hệ — có trích dẫn nguồn.
4. Chủ động nhắc việc đúng thời điểm.

HR giữ vai trò giám sát và can thiệp khi tắc.

## 3. Mục tiêu và chỉ số

| Mục tiêu | Chỉ số | Mốc kỳ vọng |
|---|---|---|
| Nhân viên tự chủ tuần đầu | Tỷ lệ checklist hoàn thành đúng hạn | ≥ 85% |
| Giảm tải HR | Tỷ lệ câu hỏi agent tự giải quyết (không escalate) | ≥ 70% |
| Không nói sai | Độ chính xác trên bộ 100 câu hỏi kiểm thử có đáp án | ≥ 90%, tỷ lệ bịa = 0 |
| Rút ngắn chờ đợi | Thời gian từ ngày 1 đến khi đủ tài khoản | ≤ 1 ngày làm việc |
| Kiểm soát chi phí | Chi phí LLM trung bình / nhân viên onboarding | ≤ 0.5 USD |
| Trải nghiệm | Điểm hài lòng nhân viên mới (khảo sát ngày 30) | ≥ 4/5 |

## 4. Phạm vi

**Cơ bản (bắt buộc):** web deploy, đăng nhập 2 vai trò (Nhân viên mới / HR), nhập lô
Excel trúng tuyển + CV, agent sinh lộ trình cá nhân hoá theo CV (HR duyệt trước khi
kích hoạt) + checklist, chat hỏi đáp có RAG, theo dõi tiến độ, HR giám sát.

**Nâng cao:** agent lập kế hoạch theo role, tool tạo lịch/nhắc việc tự động, memory
tiến trình từng người, HITL duyệt cấp quyền, phát hiện trễ mốc và cảnh báo, xử lý
lỗi khi thiếu dữ liệu.

**Ngoài phạm vi:** tích hợp thật với HIS/EMR/CRM (dùng mock API), chấm công, tính
lương, ký hợp đồng điện tử, app mobile native.

## 5. Ràng buộc

- **HITL bắt buộc** khi cấp quyền hệ thống và khi xử lý ngoại lệ — không có ngoại lệ.
- **Bảo mật thông tin cá nhân** nhân viên mới; tuân thủ Nghị định 13/2023/NĐ-CP.
- **Độ chính xác quy trình**: không có thông tin thì nói không biết, không suy diễn.
- **Tối ưu chi phí** với hội thoại kéo dài nhiều tuần.

## 6. Tech stack

| Lớp | Công nghệ |
|---|---|
| Agent | LangGraph (stateful, checkpointer trên PostgreSQL) |
| Retrieval | RAG tài liệu onboarding + pgvector |
| Memory | Memory dài hạn theo `employee_id`, phân tầng |
| Tool | API tạo task / nhắc lịch / yêu cầu cấp quyền |
| Backend | FastAPI |
| Frontend | Next.js |
| Database | PostgreSQL + pgvector |
| Deploy | Vercel (FE) + Render (BE, worker, cron) |
| Observability | LangSmith + AI usage log của khoá |

## 7. Rủi ro chính

| Rủi ro | Giảm thiểu |
|---|---|
| Agent trả lời sai chính sách có hệ quả pháp lý | Trích nguyên văn + bắt buộc xác nhận HR, không diễn giải |
| Thay đổi ngoài đời chưa vào hệ thống (nói miệng) | Kênh "thông báo nhanh" 10 giây + đối soát cuối ngày — xem [Usecases §KB-02](04-usecases.md) |
| Rò rỉ dữ liệu giữa các nhân viên | Namespace memory theo `employee_id`, lọc quyền ở tầng truy xuất |
| CV giấu chỉ thị hoặc khai chứng chỉ sai → lộ trình/quyền sai | Quyết định chỉ từ Excel; code kiểm lộ trình phủ đủ yêu cầu bắt buộc, agent không đặt được `verify_by`; HR duyệt — xem [PRD M2](01-prd.md) |
| Chi phí phình theo hội thoại dài | Tóm tắt định kỳ, state có cấu trúc để ngoài prompt, model routing, semantic cache |
| Render free tier ngủ → mất nhắc việc | Cron job ngoài + retry, không dựa vào process thường trú |

## 8. Mốc triển khai

| Tuần | Nội dung | Đầu ra |
|---|---|---|
| 1 | Schema DB, auth 2 vai trò, khung LangGraph, ingest tài liệu | Chat RAG trả lời được, có citation |
| 2 | Nhập lô Excel + CV, lộ trình cá nhân hoá, checklist, tiến độ, HR dashboard | Luồng cơ bản chạy end-to-end |
| 3 | Tool tạo task/nhắc lịch, scheduler, HITL duyệt cấp quyền | Phần nâng cao |
| 4 | Changeset + thông báo nhanh, cảnh báo trễ mốc, eval, deploy | Demo Day |

## 9. Tài liệu trong brief này

| # | Tài liệu | Nội dung |
|---|---|---|
| 1 | [PRD](01-prd.md) | Yêu cầu sản phẩm: user story, FR/NFR, thiết kế agent, data model, API |
| 2 | [Wireframe / UI Flow](02-ui-flow.md) | Sitemap, luồng màn hình, wireframe từng màn, microcopy |
| 3 | [Use case đáng chú ý](04-usecases.md) | UC chính + 33 ngoại lệ + 2 kịch bản chuyên sâu |
