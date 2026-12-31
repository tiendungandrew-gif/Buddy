# Tổng Quan Dự Án BO-06 — Onboarding Buddy Agent

Tài liệu này là bản tóm tắt ngắn gọn để bạn và mentor có thể nắm nhanh bài toán, hướng giải quyết, và cách hệ thống hoạt động. Trang [architecture_infographic.html](architecture_infographic.html) là phần trực quan hóa kiến trúc; tài liệu này đóng vai trò phần thuyết minh.

## 1. Bài toán

Dự án giải quyết vấn đề onboarding cho nhân viên mới. Thực tế, HR phải trả lời lặp lại nhiều câu hỏi, nhân viên mới không biết hôm nay cần làm gì, checklist dễ bị bỏ sót, và các việc như cấp quyền, nhắc hạn, theo dõi tiến độ thường bị phân tán ở nhiều công cụ khác nhau.

Mục tiêu của hệ thống là tạo một agent có trạng thái, đồng hành cùng nhân viên mới từ trước ngày đi làm đến hết 90 ngày thử việc. Agent không chỉ trả lời chat, mà còn biết giao checklist, nhắc việc đúng lúc, tra cứu tài liệu nội bộ có nguồn trích dẫn, và chuyển các việc cần duyệt cho HR/IT.

## 2. Giá trị chính

Hệ thống giúp nhân viên mới luôn trả lời được ba câu hỏi quan trọng: hôm nay làm gì, hỏi ai, và còn thiếu gì. Với HR, hệ thống giảm câu hỏi lặp lại, cho phép theo dõi ai đang chậm tiến độ, và tạo một màn hình duy nhất để can thiệp khi cần.

Điểm quan trọng là đây không phải chatbot thông thường. Agent phải giữ trạng thái qua nhiều ngày, chủ động lên tiếng bằng bảng biểu(scheduler), và mọi hành động có tác động thật như cấp quyền đều phải đi qua người duyệt để đảm bảo an toàn.

## 3. Người dùng chính

- Nhân viên mới: xem lộ trình cá nhân, checklist, chat hỏi đáp, và gửi yêu cầu khi cần.
- HR / IT approver: duyệt yêu cầu, theo dõi tiến độ, can thiệp khi có vấn đề.
- Hệ thống nội bộ: cung cấp tài liệu, task, lịch, và các dữ liệu hỗ trợ onboarding.

## 4. Phạm vi triển khai

MVP của dự án tập trung vào 4 khối chức năng:

- Xác thực và phân quyền theo vai trò `employee` và `hr`.
- Sinh lộ trình và checklist cá nhân hóa theo hồ sơ nhân viên.
- Chat hỏi đáp dựa trên tài liệu nội bộ, có citation và cơ chế từ chối khi không chắc.
- Dashboard cho HR để theo dõi tiến độ, cần chú ý, và xử lý các yêu cầu cần duyệt.

Các tính năng nâng cao như memory dài hạn, nhắc việc theo lịch, HITL cho cấp quyền, và quản lý tri thức theo changeset là phần mở rộng để hệ thống đủ thực tế và an toàn hơn.

## 5. Team đã làm được gì

Qua rà soát repo hiện tại, team đã hoàn thành phần khởi tạo nền tảng của dự án, tức là đã có sẵn khung để phát triển tiếp thay vì bắt đầu từ số 0.

- Đã init repo theo cấu trúc template của dự án AI20K, có tách lớp rõ giữa backend, frontend, DB, tests, scripts và docs.
- Đã có backend skeleton với FastAPI, LangGraph, config, DB layer, API routes, models và services.
- Đã có frontend skeleton trong `src/frontend/` với cấu hình Next.js riêng.
- Đã có bộ tài liệu nền gồm PRD, architecture diagram, guide, checklist và các file thuyết minh cho Demo Day.
- Đã có database migration / schema / check schema để chuẩn bị cho phần dữ liệu nghiệp vụ và checkpoint.
- Đã có scripts để cài đặt môi trường, dựng DB, chạy app và setup hook ghi log AI usage.
- Đã có test skeleton cho backend, gồm test API và test agent.
- Đã có Dockerfile, docker-compose và CI workflow để hỗ trợ chạy, kiểm thử và triển khai.

Nói ngắn gọn khi trình bày: team hiện đã hoàn tất phần khởi tạo dự án, dựng sẵn kiến trúc khung, và chuẩn bị đầy đủ các mảnh ghép chính để bắt đầu xây các luồng onboarding thật.

## 6. Kiến trúc tổng thể

Hệ thống có 4 lớp chính:

1. Frontend Next.js: giao diện cho nhân viên mới và HR.
2. Backend FastAPI + LangGraph: xử lý API, điều phối agent, gọi tool, và quản lý state.
3. PostgreSQL + pgvector: lưu hồ sơ, checklist, hội thoại, tài liệu, embedding, checkpoint, và audit log.
4. Lớp vận hành: scheduler, LangSmith tracing, Docker, CI/CD, và logging AI usage.

Luồng hoạt động chính là: người dùng gọi API, backend làm sạch dữ liệu nhạy cảm, nạp context từ DB, định tuyến ý định bằng model nhỏ, rồi đi vào node phù hợp trong graph. Nếu cần hành động thật, hệ thống sẽ dừng để chờ duyệt thay vì tự ý thực thi.

## 7. Các thành phần đáng nhấn mạnh khi trình bày

### LangGraph agent

Agent có state riêng, chạy theo graph thay vì một hàm chat đơn giản. Điều này cho phép hệ thống giữ trạng thái qua nhiều lượt, tóm tắt hội thoại dài, và chia nhánh theo intent như FAQ, checklist, action, hoặc escalation.

### RAG có kiểm soát

Phần hỏi đáp không trả lời “đoán”. Hệ thống truy xuất tài liệu nội bộ, lọc theo ngữ cảnh nhân viên, và luôn gắn nguồn. Nếu tài liệu chưa đủ tin cậy hoặc đang stale, agent sẽ từ chối nhẹ nhàng và chuyển HR.

### HITL cho hành động có rủi ro

Các việc như cấp quyền hệ thống, đổi lộ trình, hoặc ngoại lệ chính sách phải qua interrupt để HR/IT duyệt. Đây là cơ chế bảo vệ bắt buộc để tránh agent tự thực thi sai.

### Scheduler chủ động

Hệ thống có cron riêng để nhắc việc theo giờ làm việc, không phụ thuộc hoàn toàn vào người dùng nhắn tin. Đây là điểm khác biệt lớn so với chatbot thông thường.

### Memory và checkpoint

State dài hạn được lưu trong PostgreSQL để agent có thể tiếp tục sau nhiều ngày. Điều này rất quan trọng vì onboarding không phải một cuộc hội thoại ngắn, mà là một tiến trình kéo dài.

## 8. Cách giải thích ngắn cho mentor

Bạn có thể nói theo mạch này:

“Dự án của em là một onboarding buddy agent cho nhân viên mới. Bài toán là giảm tải cho HR và giúp nhân viên mới không bị lạc trong 90 ngày đầu. Hệ thống dùng LangGraph để giữ trạng thái dài hạn, FastAPI làm backend, PostgreSQL lưu toàn bộ dữ liệu và checkpoint, còn frontend Next.js phục vụ cho cả nhân viên mới lẫn HR. Điểm đáng chú ý là agent không chỉ chat mà còn chủ động nhắc việc, tra cứu tài liệu có nguồn, và các hành động rủi ro như cấp quyền thì phải qua người duyệt.”

## 9. Điểm khác biệt so với chatbot thường

- Có state qua nhiều ngày, không chỉ một phiên chat.
- Có scheduler để chủ động nhắc việc.
- Có dashboard cho HR thay vì chỉ giao diện chat.
- Có HITL cho các hành động ảnh hưởng thật.
- Có RAG kèm citation và cơ chế stale để tránh trả lời sai.

## 10. Khi mentor hỏi sâu hơn

Nếu mentor hỏi vì sao cần kiến trúc này, câu trả lời ngắn là: onboarding là bài toán dài hạn, có nhiều trạng thái, nhiều bên liên quan, và có rủi ro nghiệp vụ. Vì vậy cần agent có state, có kiểm soát, có audit trail, và có khả năng mở rộng từ chat sang tác vụ thật.

Nếu mentor hỏi phần kỹ thuật, bạn có thể nhấn mạnh 3 ý:

- LangGraph giúp điều phối luồng nhiều nhánh và giữ checkpoint.
- PostgreSQL + pgvector đủ để lưu cả dữ liệu nghiệp vụ lẫn RAG.
- HITL và audit log đảm bảo an toàn cho các hành động nhạy cảm.

## 11. Gợi ý cách dùng tài liệu này

- Dùng phần 1 đến 4 nếu chỉ cần giới thiệu rất nhanh.
- Dùng phần 5 đến 6 khi mentor hỏi về kiến trúc.
- Dùng phần 7 đến 9 để trả lời theo kiểu trình bày miệng.

## 12. PRD tóm tắt nhanh theo nhóm

Phần này để mentor nhìn một lần là hiểu dự án gồm những nhóm bài toán nào. Mình chia theo luồng nghiệp vụ, thay vì chép lại toàn bộ PRD.

| Nhóm | Vấn đề chính | Đầu ra mong đợi | PRD gốc |
|---|---|---|---|
| Onboarding cá nhân | Nhân viên mới không biết hôm nay cần làm gì | Lộ trình theo vị trí/phòng ban, checklist theo giai đoạn, trạng thái rõ ràng | M2, M3, US-01, US-03 |
| Hỏi đáp tri thức | Người mới hỏi chính sách/quy trình nhưng tài liệu rải rác | Chat RAG có citation, không biết thì nói không biết, trả lời theo nguồn | M4, US-02 |
| Nhắc việc & tiến độ | Việc dễ trễ, HR theo dõi thủ công | Scheduler, nhắc theo khung giờ làm việc, dashboard tiến độ, cảnh báo trễ | M5, M7, US-04, US-06 |
| HITL / duyệt hành động | Cấp quyền hoặc ngoại lệ có rủi ro | Quy trình duyệt, interrupt, audit trail, idempotency | M6, US-07, US-08 |
| Quản lý tri thức | Tài liệu thay đổi liên tục, có bản cũ/bản mới | Upload, changeset, stale flag, cache, đối soát cuối ngày | M8 |
| Quan sát & chi phí | Hội thoại dài dễ tốn kém và khó kiểm soát | Trace, cost tracking, rate limit, semantic cache | M9, G5 |

### Cách nói nhanh khi trình bày PRD

1. Bài toán trung tâm là onboarding kéo dài nhiều tuần, không phải chatbot ngắn.
2. Người mới cần lộ trình, checklist, hỏi đáp, và nhắc việc.
3. HR cần dashboard, duyệt hành động, và audit trail.
4. Hệ thống phải kiểm soát sai sót tri thức, chi phí, và rủi ro cấp quyền.

## 13. SAD tương ứng cho từng nhóm

Đây là phần mentor thường muốn nghe sau PRD: nhóm chức năng đó sẽ nằm ở thành phần nào của hệ thống, và luồng chạy ra sao.

| Nhóm PRD | Thành phần SAD | Quyết định kiến trúc | Hình nên show |
|---|---|---|---|
| Onboarding cá nhân | Frontend `/me/*`, backend `/me/*`, LangGraph state | State lưu Postgres, checklist đọc bằng tool, không nhét toàn bộ vào prompt | Sơ đồ 3 tầng + agent graph |
| Hỏi đáp tri thức | RAG service, pgvector, document pipeline | Truy xuất theo scope, citation bắt buộc, ngưỡng tự tin, stale topic | Luồng RAG có citation |
| Nhắc việc & tiến độ | Scheduler, reminders, plan_items, dashboard | Cron riêng, nội dung soạn lúc gửi, quét quá hạn độc lập web | Luồng scheduler 15 phút |
| HITL / duyệt | approvals, interrupt, tool runner | Dừng graph, chờ quyết định, resume bằng checkpoint, idempotency | Sequence HITL |
| Quản lý tri thức | documents, doc_chunks, changesets, topic_flags | Chuyển staging -> active trong 1 transaction, đọc snapshot nhất quán | State changeset |
| Quan sát & chi phí | LangSmith, audit_log, cost tracker | Trace từng lượt graph, ghi chi phí, rate limit theo user | Bảng observability |

### Mermaid cho slide kiến trúc tổng thể

```mermaid
graph LR
	U[Nhân viên mới / HR] --> FE[Next.js]
	FE --> API[FastAPI]
	API --> AG[LangGraph Agent]
	AG --> PG[(PostgreSQL + pgvector)]
	SCH[Scheduler] --> API
	AG --> LS[LangSmith]
```

### Mermaid cho slide luồng SAD chính

```mermaid
sequenceDiagram
	autonumber
	participant U as User
	participant FE as Frontend
	participant API as FastAPI
	participant AG as LangGraph
	participant PG as PostgreSQL
	participant HR as HR / Approver

	U->>FE: Gửi câu hỏi / yêu cầu
	FE->>API: REST hoặc SSE
	API->>AG: invoke(thread_id, employee_id)
	AG->>PG: load state + profile + docs
	AG->>AG: route_intent
	alt cần duyệt
		AG-->>HR: interrupt / pending approval
		HR->>API: approve or reject
		API->>AG: resume checkpoint
	else câu hỏi thường
		AG->>PG: retrieve + answer
	end
	AG-->>FE: response + citation / status
```

## 14. Gợi ý bộ slide / tài liệu để share

Để tránh show một doc toàn chữ, có thể chia thành 4 phần share riêng:

| File / slide | Mục đích | Nội dung nên có |
|---|---|---|
| [docs/architecture_infographic.html](architecture_infographic.html) | 1 trang hình lớn | Toàn bộ kiến trúc tổng quan, dễ nói trong 3-5 phút |
| [docs/mentor-project-overview.md](mentor-project-overview.md) | Tài liệu thuyết minh | Bài toán, team đã làm gì, PRD nhanh, SAD mapping |
| [docs/brief/01-prd.md](brief/01-prd.md) | Tài liệu gốc PRD | User story, FR, NFR, roadmap, open questions |
| [ARCHITECTURE.md](../ARCHITECTURE.md) | Tài liệu SAD chi tiết | Nguyên tắc kiến trúc, component, data model, flow, security |

Nếu cần đưa cho mentor ở dạng “nói nhanh”, chỉ cần 3 slide:

1. PRD nhóm nào đang giải quyết vấn đề gì.
2. SAD tương ứng: component nào xử lý nhóm đó.
3. 1 sơ đồ kiến trúc tổng quan + 1 sequence diagram HITL/RAG.
