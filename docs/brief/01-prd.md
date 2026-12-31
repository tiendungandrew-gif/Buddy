# PRD — BO-06: Onboarding Buddy Agent

| | |
|---|---|
| Phiên bản | v0.3 — 2026-09-30 · khởi tạo từ Excel trúng tuyển + CV · lộ trình do agent sinh riêng từng người; template thu lại thành bộ yêu cầu bắt buộc |
| Trạng thái | Draft, chờ chốt §15 |
| Liên quan | [Brief](README.md) · [UI Flow](02-ui-flow.md) · [Use cases](04-usecases.md) |

---

## 1. Tóm tắt

Onboarding Buddy Agent là một agent có trạng thái, đồng hành cùng nhân viên mới từ
trước ngày đi làm đầu tiên đến hết thử việc (mốc 90 ngày). HR chỉ thả danh sách
trúng tuyển (Excel) và CV của cả đợt; agent đọc CV và **sinh lộ trình riêng** cho
từng người, chỉ bị ràng buộc bởi bộ yêu cầu bắt buộc của vị trí; HR duyệt rồi kích hoạt. Sau đó agent giao
checklist, trả lời thắc mắc dựa trên tài liệu nội bộ, và chủ động nhắc việc. HR giám
sát qua dashboard và can thiệp khi có người tắc.

Điểm khác biệt so với một chatbot: agent **giữ trạng thái qua nhiều tuần**, **tự lên
tiếng** chứ không chỉ chờ hỏi, và **có hành động thật** (tạo task, tạo yêu cầu cấp
quyền) — nên mọi hành động có tác động đều phải qua người duyệt.

## 2. Mục tiêu và không làm

**Mục tiêu**

- G1. Nhân viên mới luôn trả lời được ba câu: hôm nay làm gì, hỏi ai, cần nộp gì.
- G2. Giảm số câu hỏi lặp lại HR phải trả lời thủ công xuống còn ≤ 30%.
- G3. Mọi việc cấp quyền hệ thống có audit trail: ai yêu cầu, ai duyệt, lúc nào.
- G4. HR nhìn một màn hình biết ai đang chậm và chậm ở bước nào.
- G5. Chi phí LLM trên mỗi nhân viên onboarding ổn định dù hội thoại kéo dài 90 ngày.
- G6. HR không nhập hồ sơ bằng tay: một lượt thả Excel + CV cho cả đợt tuyển, mỗi
  người có lộ trình riêng phù hợp với kinh nghiệm của họ — nhưng không bao giờ thiếu
  một yêu cầu bắt buộc của tổ chức.

**Không làm (non-goals)**

- N1. Không tự cấp quyền hệ thống. Agent chỉ tạo yêu cầu; người duyệt mới cấp.
- N2. Không thay HR xử lý khiếu nại, tố cáo, quấy rối — chỉ ghi nhận và chuyển kênh.
- N3. Không tư vấn pháp lý lao động. Chính sách được trích nguyên văn, không diễn giải.
- N4. Không thu thập giấy tờ tuỳ thân qua chat.
- N5. Không tích hợp thật HIS/EMR/CRM trong phạm vi Demo Day — dùng mock API.

## 3. Người dùng

| Vai trò | Trong hệ thống | Họ cần gì |
|---|---|---|
| Nhân viên mới | `employee` | Biết hôm nay làm gì, hỏi ai, nộp gì; hỏi mà không ngại |
| HR phụ trách onboarding | `hr` | Theo dõi nhiều người cùng lúc, giảm câu hỏi lặp, can thiệp nhanh |
| Quản lý trực tiếp | `manager` (giai đoạn 2) | Biết nhân viên đã sẵn sàng nhận việc chưa |
| IT / Admin hệ thống | `approver` | Nhận yêu cầu cấp tài khoản rõ ràng, có phê duyệt |
| Ban lãnh đạo | — (xem báo cáo) | Time-to-productivity, tỷ lệ nghỉ sớm |

Phạm vi MVP triển khai hai vai trò đăng nhập: `employee` và `hr`. `approver` dùng
chung giao diện HR với quyền hẹp hơn; `manager` ở giai đoạn 2.

## 4. Phạm vi theo giai đoạn

| Giai đoạn | Nội dung |
|---|---|
| **P0 — Cơ bản** | Auth 2 vai trò · nhập lô Excel + CV · sinh lộ trình cá nhân hoá (nháp, HR duyệt) + checklist · chat RAG có citation · theo dõi tiến độ · HR dashboard |
| **P1 — Nâng cao** | Tool tạo task/lịch · scheduler nhắc việc · memory dài hạn · HITL duyệt cấp quyền · cảnh báo trễ mốc · xử lý thiếu dữ liệu |
| **P2 — Nếu còn thời gian** | Changeset tài liệu · thông báo nhanh · phát hiện lệch từ nhân viên · đối soát cuối ngày · đa ngôn ngữ |

## 5. User story và tiêu chí nghiệm thu

### Nhân viên mới

**US-01 — Biết việc hôm nay**
> Là nhân viên mới, tôi muốn mở app là thấy ngay hôm nay phải làm gì, để không phải
> đoán hoặc đi hỏi vòng quanh.

- AC1: Màn hình "Hôm nay" hiển thị tối đa 5 việc, sắp theo giờ, mỗi việc có địa điểm và người phụ trách.
- AC2: Việc quá hạn được đánh dấu riêng và đứng đầu danh sách.
- AC3: Không có việc nào thì hiện trạng thái rỗng có ý nghĩa ("Hôm nay bạn không có mốc nào. Việc tiếp theo: …").

**US-02 — Hỏi mà không ngại**
> Là nhân viên mới, tôi muốn hỏi bất cứ lúc nào về quy trình, chính sách, người liên
> hệ, để không phải làm phiền đồng nghiệp với những câu tôi sợ là ngớ ngẩn.

- AC1: Trả lời kèm nguồn (tên tài liệu + ngày hiệu lực) cho mọi câu hỏi về chính sách.
- AC2: Không tìm được trong tài liệu → nói rõ "Tôi chưa có thông tin này" + đề nghị chuyển HR. Tuyệt đối không suy đoán.
- AC3: Câu hỏi thuộc nhóm nhạy cảm (lương, thưởng, hoa hồng, kỷ luật, chấm dứt HĐ) → trích nguyên văn + khuyến nghị xác nhận HR.
- AC4: Câu hỏi ngoài phạm vi onboarding → từ chối nhẹ nhàng, kéo về chủ đề.

**US-03 — Checklist rõ ràng**
> Là nhân viên mới, tôi muốn thấy danh sách việc phải hoàn thành với hạn chót, để
> chủ động thay vì chờ nhắc.

- AC1: Checklist nhóm theo giai đoạn (trước ngày 1 / ngày 1 / tuần 1 / 30-60-90).
- AC2: Mỗi mục có hạn, trạng thái, và hướng dẫn "làm thế nào".
- AC3: Mục cần xác nhận từ hệ thống nguồn (VD: hoàn thành đào tạo bắt buộc) không cho tự tick — hiển thị "chờ xác nhận".

**US-04 — Được nhắc đúng lúc**
> Là nhân viên mới, tôi muốn được nhắc trước khi trễ, nhưng không bị làm phiền.

- AC1: Nhắc trong khung giờ làm việc của chính người đó (có ca đêm thì theo ca).
- AC2: Nhắc tăng dần: lần 1 nhẹ → lần 2 nhắc lại → lần 3 báo HR/quản lý. Không nhắc lần 4.
- AC3: Người dùng tắt được nhắc cho từng loại việc không bắt buộc.

### HR

**US-05 — Khởi tạo cả đợt từ danh sách trúng tuyển và CV**
> Là HR, tôi muốn thả một lượt danh sách trúng tuyển và CV của cả đợt, để mỗi người
> có ngay lộ trình phù hợp với kinh nghiệm của họ mà tôi không phải nhập tay từng hồ sơ.

- AC1: Một lượt tải lên gồm 1 file Excel theo mẫu + 1..N file CV (PDF/DOCX). Hệ thống ghép dòng Excel với CV, trích thông tin, sinh lộ trình **nháp** cho từng người, rồi hiện bảng duyệt.
- AC2: Quyết định tuyển dụng (vị trí, phòng ban, chi nhánh, loại HĐ, ngày bắt đầu, ca, quản lý) **chỉ lấy từ Excel**, không bao giờ suy ra từ CV.
- AC3: HR xem lộ trình riêng của từng người kèm checklist **yêu cầu bắt buộc đã được phủ** (mỗi yêu cầu ← mục nào phủ nó); mỗi mục có lý do, và câu trích nguyên văn từ CV khi lý do dựa vào CV. HR sửa, xoá, thêm mục trước khi bấm "Tạo" — trừ mục phủ yêu cầu bắt buộc, không xoá được (ngoại lệ đi luồng `request_exception`, FR-6.1).
- AC4: Dòng có vấn đề (thiếu quyết định, trùng, CV có nội dung giống chỉ thị…) được gắn cờ và **không chặn các dòng còn lại**. "Tạo" chỉ áp dụng cho dòng đã đủ; bấm lại không tạo trùng.
- AC5: Thiếu bộ yêu cầu bắt buộc cho vị trí đó → dùng bộ của phòng ban (rồi bộ chung) + cảnh báo rõ trên dòng, không im lặng sinh bừa.
- AC6: Tạo xong, văn bản CV bị xoá; mỗi người có tài khoản Buddy và HR nhận thông tin đăng nhập ban đầu để chuyển cho họ (lời mời qua email ở P1).

**US-06 — Nhìn một màn biết ai tắc**
> Là HR, tôi muốn thấy toàn bộ người đang onboarding và ai đang chậm.

- AC1: Danh sách kèm % tiến độ, số mục quá hạn, ngày bắt đầu.
- AC2: Lọc theo phòng ban, trạng thái, mức độ rủi ro.
- AC3: Có nhóm "Cần chú ý": quá hạn, không phản hồi ≥ 2 ngày, có câu hỏi escalate chưa trả lời.

**US-07 — Duyệt cấp quyền**
> Là HR/IT, tôi muốn duyệt hoặc từ chối yêu cầu cấp quyền trong một màn hình.

- AC1: Mỗi yêu cầu hiện: ai, vị trí, hệ thống nào, mức quyền, lý do, ai yêu cầu, lúc nào.
- AC2: Duyệt / từ chối kèm lý do. Từ chối thì agent thông báo lại cho nhân viên.
- AC3: Quá SLA (mặc định 4 giờ làm việc) → nhắc người duyệt; quá 2× SLA → báo cấp trên.
- AC4: Mọi quyết định ghi vào `audit_log`, không xoá được.

**US-08 — Can thiệp hội thoại**
> Là HR, tôi muốn tiếp quản khi agent không xử lý được.

- AC1: HR trả lời trực tiếp trong luồng chat của nhân viên, có nhãn "HR trả lời".
- AC2: Agent tạm dừng tự động trả lời chủ đề đó cho tới khi HR đóng.
- AC3: Câu trả lời của HR đề xuất được đưa vào knowledge base (1 click, có duyệt).

**US-09 — Quản lý tri thức**
> Là HR, tôi muốn cập nhật tài liệu và bộ yêu cầu bắt buộc theo vị trí mà không cần dev.

- AC1: Upload PDF/DOCX/MD, gắn metadata: chủ đề, phạm vi áp dụng, ngày hiệu lực, phiên bản.
- AC2: Tài liệu mới cùng chủ đề → bản cũ tự chuyển `superseded`, không xoá.
- AC3: Có màn hình phát hiện mâu thuẫn giữa hai tài liệu cùng chủ đề.

## 6. Yêu cầu chức năng

### M1 — Xác thực và phân quyền
- FR-1.1 Đăng nhập email + mật khẩu, JWT, phiên 7 ngày.
- FR-1.2 Hai vai trò `employee` / `hr`; routing sau đăng nhập theo vai trò.
- FR-1.3 Mọi truy vấn dữ liệu lọc theo `employee_id` ở tầng repository, không chỉ ở prompt.
- FR-1.4 `employee` không truy cập được dữ liệu người khác, kể cả qua chat.

### M2 — Nhập lô, hồ sơ và sinh lộ trình cá nhân hoá

Nguyên tắc: **Excel quyết định hồ sơ, agent sinh lộ trình riêng, bộ yêu cầu bắt buộc là
ràng buộc, code kiểm, HR duyệt.** CV do ứng viên viết nên là đầu vào không tin cậy — nó
không bao giờ quyết định vị trí, quyền, hay việc bỏ một yêu cầu bắt buộc.

Không còn "template lộ trình" theo nghĩa danh sách mục đầy đủ dùng chung. Thứ duy nhất
dùng chung theo vị trí là **bộ yêu cầu bắt buộc** (`requirement_sets`): vài mục mà quy
chế / pháp luật bắt mọi người ở vị trí đó phải làm (VD điều dưỡng: kiểm soát nhiễm
khuẩn, an toàn người bệnh, PCCC, khám sức khoẻ đầu vào). Mọi thứ còn lại do agent sinh
riêng cho từng người.

- FR-2.1 HR tải lên **một lô**: 1 file Excel danh sách trúng tuyển theo mẫu (bảng dưới) + N file CV (PDF/DOCX). Excel là nguồn **duy nhất** của hồ sơ tuyển dụng: họ tên, email, vị trí, phòng ban, chi nhánh, loại HĐ, ngày bắt đầu, ca, quản lý.
- FR-2.2 **Lộ trình do agent sinh riêng** cho từng người từ hồ sơ Excel + hồ sơ năng lực trích từ CV: các mục, giai đoạn, hạn, người phụ trách, mô tả "làm thế nào", lý do. Ràng buộc duy nhất là bộ yêu cầu bắt buộc chọn theo (vị trí, phòng ban, loại HĐ):
  - (a) mục đáp ứng một yêu cầu khai `fulfills: <key>`. Tiêu đề, `verify_by`, tính bắt buộc **lấy từ yêu cầu**, không từ agent; hạn không muộn hơn hạn của yêu cầu; agent chỉ viết mô tả / hướng dẫn riêng cho người đó;
  - (b) yêu cầu có `accepts_prior_cert = true` mà CV khai có chứng chỉ tương ứng → agent được chọn cách hoàn thành "nộp bản gốc chứng chỉ để xác minh": `verify_by = approver`, **vẫn bắt buộc**;
  - (c) mục agent tự thêm luôn `required = false`, `verify_by = self` — "onboarding xong" và việc mở quyền chỉ phụ thuộc bộ yêu cầu, agent không chạm tới được. HR có thể nâng một mục thành bắt buộc khi duyệt.

  Agent không đặt được `verify_by` hay `required` (schema đầu ra không có hai trường này), không đổi vị trí/phòng ban/ngày bắt đầu/quyền. Tối đa 25 mục một lộ trình.
- FR-2.3 Đổi vị trí/phòng ban giữa chừng → sinh lại lộ trình, **giữ nguyên các mục đã hoàn thành**.
- FR-2.4 Lùi ngày bắt đầu → dời toàn bộ mốc và lịch nhắc theo offset.
- FR-2.5 Rehire → phát hiện ngay lúc nhập lô (cờ `possible_rehire`); bỏ qua mục đã làm ở lần trước, vẫn áp chính sách mới.
- FR-2.6 **Ghép Excel ↔ CV** theo thứ tự: cột `file_cv` → email cá nhân → SĐT. **Không tự ghép chỉ bằng họ tên.** Excel và CV lệch nhau (email, SĐT) → Excel thắng + cờ `roster_cv_mismatch`.
- FR-2.7 **Trích CV**: che PII (ngày sinh, địa chỉ, số giấy tờ, ảnh) **trước** khi gửi LLM. LLM trả về hồ sơ năng lực có cấu trúc — kinh nghiệm (vai trò, lĩnh vực, số năm), kỹ năng, hệ thống đã dùng, chứng chỉ (tên, nơi cấp, năm) — mỗi trường kèm câu trích nguyên văn.
- FR-2.8 **Kiểm tra độ phủ tất định** trước khi đưa lên bảng duyệt (luật ở §7.5): mọi yêu cầu bắt buộc được phủ **đúng một lần** bởi một mục hợp lệ; mục có câu trích thì câu trích phải có thật trong văn bản CV; `prior_cert` chỉ hợp lệ khi yêu cầu cho phép và có câu trích. Mục vi phạm bị loại và hiện cho HR (cờ `item_rejected`), không sửa âm thầm. Yêu cầu nào còn chưa được phủ → code chèn **mục chuẩn** của yêu cầu đó + cờ `requirement_backfilled`.
- FR-2.9 Lộ trình sinh ra là **nháp**. HR bấm "Tạo" → mỗi người **một transaction**: staff, users, employees, plan `active`, audit. Idempotent theo `intake_items.id`. Một dòng lỗi không làm hỏng các dòng khác.
- FR-2.10 Không có CV hoặc CV không đọc được → agent vẫn sinh lộ trình riêng, chỉ từ hồ sơ Excel (cờ `no_cv` / `unreadable`). LLM lỗi / hết thời gian → lộ trình **chỉ gồm các mục chuẩn của bộ yêu cầu bắt buộc** (mỏng nhưng hợp lệ), cờ `not_personalized`. Mọi trường hợp đều vẫn tạo được — hệ thống không phụ thuộc LLM để onboarding được một người.
- FR-2.11 Tạo xong hoặc huỷ lô → xoá văn bản CV và hồ sơ năng lực đã trích; file gốc không được lưu. Chỉ giữ lý do (kèm câu trích ngắn) trên từng mục lộ trình. Lô chưa tạo sau 7 ngày → tự xoá.
- FR-2.12 Cờ **chặn** "Tạo" cho tới khi HR xử lý: `missing_decision`, `duplicate`, `possible_rehire`, `instruction_like_content`. Các cờ còn lại chỉ cảnh báo.

**Mẫu Excel danh sách trúng tuyển**

| Cột | Bắt buộc | Ghi chú |
|---|---|---|
| `ho_ten` | có | |
| `email_ca_nhan` | có | Email liên hệ; khoá ghép CV thứ hai. Tài khoản đăng nhập Buddy được sinh từ `ho_ten` + ngày sinh đọc trong CV (`nguyenvannam120301@buddy.vn`); không đọc được ngày sinh thì tài khoản vẫn là email này |
| `sdt` | không | Khoá ghép CV thứ ba |
| `file_cv` | không | Tên file CV trong lô. Trống → ghép theo email/SĐT. Không có CV → lộ trình sinh chỉ từ Excel |
| `vi_tri` | có | Dùng để chọn bộ yêu cầu bắt buộc |
| `phong_ban` | có | |
| `chi_nhanh` | có | |
| `loai_hd` | có | `fulltime` · `probation` · `intern` · `parttime` · `collaborator` (chấp nhận nhãn tiếng Việt tương ứng) |
| `ngay_bat_dau` | có | `dd/mm/yyyy` |
| `ca_lam` | không | `office` (mặc định) · `rotating` · `night` |
| `email_quan_ly` | không | Khớp `staff.email`; không khớp → cờ `unknown_manager` |

**Cờ trên từng dòng**

| Cờ | Nghĩa | Chặn "Tạo"? |
|---|---|---|
| `missing_decision` | Thiếu cột bắt buộc, hoặc CV không có dòng Excel | Có |
| `duplicate` | Trùng email / SĐT với dòng khác trong lô | Có — HR giữ một dòng |
| `possible_rehire` | Khớp người đã có trong hệ thống | Có — HR chọn gắn người cũ (FR-2.5) |
| `instruction_like_content` | CV có đoạn giống chỉ thị cho AI | Có — HR xem và xác nhận; đoạn đó không dùng cho trường nào |
| `roster_cv_mismatch` | Email / SĐT Excel khác CV | Không — Excel thắng |
| `unknown_manager` | `email_quan_ly` không khớp danh bạ | Không |
| `fallback_requirement_set` | Không có bộ yêu cầu riêng cho vị trí (US-05 AC5) | Không |
| `no_cv` · `unreadable` | Lộ trình sinh chỉ từ Excel, không dựa vào CV | Không |
| `not_personalized` | LLM lỗi — lộ trình chỉ gồm mục chuẩn của bộ yêu cầu | Không |
| `item_rejected` | Có mục của agent bị loại ở FR-2.8 | Không |
| `requirement_backfilled` | Agent bỏ sót yêu cầu bắt buộc; code đã chèn mục chuẩn | Không |

### M3 — Checklist và tiến độ
- FR-3.1 Mỗi mục: tiêu đề, mô tả, giai đoạn, hạn, người phụ trách, cách xác nhận (`self` / `system` / `approver`), bắt buộc hay không.
- FR-3.2 Mục `self` cho tự tick; `system`/`approver` chỉ đổi trạng thái qua tool hoặc người duyệt.
- FR-3.3 Tiến độ tính theo trọng số mục bắt buộc.
- FR-3.4 Quá hạn → sinh cảnh báo cho HR sau ngưỡng cấu hình.

### M4 — Chat hỏi đáp (RAG)
- FR-4.1 Trả lời kèm citation: tên tài liệu, mục, ngày hiệu lực.
- FR-4.2 Truy xuất lọc theo hồ sơ: chi nhánh, loại hợp đồng, cấp bậc, phòng ban.
- FR-4.3 Điểm tương đồng dưới ngưỡng → trả lời "chưa có thông tin" + nút chuyển HR.
- FR-4.4 Hai tài liệu mâu thuẫn → ưu tiên bản mới nhất theo ngày hiệu lực + gắn cảnh báo cho HR.
- FR-4.5 Chủ đề có cờ `stale` → không trả lời theo dữ liệu cũ, hướng dẫn liên hệ người phụ trách.
- FR-4.6 Chủ đề biến động cao (lịch, địa điểm, người phụ trách) → trả lời kèm người xác nhận và số liên hệ.

### M5 — Nhắc việc và scheduler
- FR-5.1 Cron job chạy mỗi 15 phút, quét mốc sắp đến và mốc quá hạn.
- FR-5.2 Chỉ gửi trong khung giờ làm việc của nhân viên; bỏ qua cuối tuần và ngày lễ trừ khi ca đêm.
- FR-5.3 Nhắc tăng dần tối đa 3 lần, lần cuối cc HR.
- FR-5.4 Nội dung nhắc **soạn tại thời điểm gửi** từ dữ liệu hiện hành, không soạn sẵn từ hôm trước.
- FR-5.5 Tài liệu tham chiếu đang `stale` → giữ tin nhắn lại, thử lại; quá ngưỡng → báo HR quyết định.

### M6 — Human-in-the-loop
- FR-6.1 Các hành động bắt buộc qua HITL: cấp/thu hồi quyền hệ thống, thay đổi lộ trình đã kích hoạt, mọi ngoại lệ chính sách.
- FR-6.2 Dùng cơ chế `interrupt` của LangGraph: graph dừng, state lưu trong checkpointer, chờ quyết định rồi chạy tiếp.
- FR-6.3 Trước khi gọi bất kỳ tool có tác động nào, agent xác nhận ý định với người dùng ("Bạn muốn tôi *tạo yêu cầu thật* hay chỉ *hướng dẫn cách làm*?").
- FR-6.4 Tool có tác động phải idempotent theo `idempotency_key`.

### M7 — HR dashboard và can thiệp
- FR-7.1 Dashboard: tổng quan, nhóm cần chú ý, câu hỏi hay gặp, câu hỏi chưa trả lời được.
- FR-7.2 Trang chi tiết nhân viên: lộ trình, tiến độ, lịch sử hành động. **Không hiển thị toàn văn hội thoại riêng tư** — xem §11.2.
- FR-7.3 HR sửa checklist, dời hạn, gán lại người phụ trách; mọi thay đổi ghi audit.
- FR-7.4 Hàng đợi escalation với SLA.

### M8 — Quản lý tri thức
- FR-8.1 Upload tài liệu → parse → chunk → embed → lưu `doc_chunks` (pgvector).
- FR-8.2 **Changeset**: nhiều thay đổi gom thành một đợt, xử lý ở staging, chuyển sang active trong một transaction. Agent luôn đọc một snapshot nhất quán.
- FR-8.3 **Cờ stale**: ngay khi upload (trước khi xử lý xong) các chủ đề liên quan được đánh dấu "đang cập nhật".
- FR-8.4 **Thông báo nhanh**: HR/lãnh đạo gửi text/voice/ảnh công văn → agent dựng bản nháp → người gửi xác nhận → có hiệu lực ngay, gắn nhãn "chưa có văn bản chính thức" + hạn dùng.
- FR-8.5 Hàng đợi xử lý ưu tiên theo số nhân viên onboarding hôm nay bị ảnh hưởng.
- FR-8.6 Đối soát cuối ngày: agent gửi HR danh sách câu hỏi không trả lời được, điểm lệch nhân viên báo về, thông báo nhanh sắp hết hạn.

### M9 — Quan sát và chi phí
- FR-9.1 Trace mọi lượt chạy graph lên LangSmith kèm `employee_id` (hash), node, tool, token.
- FR-9.2 Ghi chi phí từng lượt vào DB, tổng hợp theo nhân viên.
- FR-9.3 Rate limit theo người dùng: 30 tin nhắn / giờ.
- FR-9.4 Semantic cache cho FAQ, TTL 24 giờ, invalidate khi changeset chạm chủ đề đó.

## 7. Thiết kế agent (LangGraph)

### 7.1 State

```python
class OnboardingState(TypedDict):
    # Định danh — luôn có
    employee_id: str
    thread_id: str

    # Hồ sơ, nạp từ DB mỗi lượt (không giữ trong history)
    profile: EmployeeProfile        # vị trí, phòng ban, chi nhánh, ngày bắt đầu, ca

    # Hội thoại
    messages: Annotated[list[AnyMessage], add_messages]
    summary: str                    # tóm tắt các lượt cũ, thay cho history dài

    # Định tuyến
    intent: Literal["faq", "checklist", "action", "escalate", "smalltalk"]
    retrieved: list[Chunk]          # kết quả RAG của lượt hiện tại
    stale_topics: list[str]         # chủ đề đang cập nhật

    # Hành động chờ duyệt
    pending_action: PendingAction | None
    approval: Literal["pending", "approved", "rejected"] | None

    # Chi phí
    model_tier: Literal["small", "large"]
```

Nguyên tắc: **tiến độ checklist không nằm trong state** — nó ở bảng Postgres và được
đọc bằng tool khi cần. Nhét vào prompt mỗi lượt là cách nhanh nhất để đốt tiền.

### 7.2 Graph

```mermaid
graph TD
    START([START]) --> LOAD[load_context<br/>hồ sơ + tóm tắt + cờ stale]
    LOAD --> ROUTER{route_intent<br/>model nhỏ}

    ROUTER -->|faq| STALE{chủ đề<br/>đang stale?}
    STALE -->|có| HOLD[answer_stale<br/>chỉ dẫn người liên hệ]
    STALE -->|không| RAG[retrieve + answer<br/>kèm citation]
    RAG --> CONF{đủ tự tin?}
    CONF -->|không| ESC[escalate_to_hr]
    CONF -->|có| OUT

    ROUTER -->|checklist| CHK[checklist_tool<br/>đọc / cập nhật]
    CHK --> OUT

    ROUTER -->|action| CONFIRM[confirm_intent<br/>hành động thật hay chỉ hỏi cách?]
    CONFIRM --> HITL[[interrupt<br/>chờ người duyệt]]
    HITL -->|approved| TOOL[execute_tool<br/>idempotent + retry]
    HITL -->|rejected| NOTIFY[thông báo lý do]
    TOOL --> OUT
    NOTIFY --> OUT

    ROUTER -->|escalate| ESC
    ESC --> OUT
    HOLD --> OUT

    OUT[persist + summarize nếu dài] --> END([END])
```

Ngoài graph còn một **scheduler chạy nền** (cron trên Render) kích hoạt nhắc việc,
phát hiện trễ mốc và đối soát cuối ngày. Agent không chỉ phản hồi — nó phải tự lên
tiếng đúng lúc.

### 7.3 Tools

| Tool | Chữ ký | HITL | Ghi chú |
|---|---|---|---|
| `get_checklist` | `(employee_id, phase?) -> list[Item]` | không | Chỉ đọc |
| `mark_item_done` | `(item_id, evidence?) -> Item` | không | Chỉ với mục `self` |
| `lookup_contact` | `(role, department) -> Contact` | không | Đọc sơ đồ tổ chức hiện hành |
| `create_task` | `(employee_id, title, due, assignee, idempotency_key)` | không | Retry 3 lần, không báo "đã tạo" khi chưa chắc |
| `schedule_reminder` | `(employee_id, item_id, at, channel)` | không | Tôn trọng ca làm việc |
| `request_system_access` | `(employee_id, system, level, reason)` | **có** | Luôn interrupt |
| `request_exception` | `(employee_id, policy, reason)` | **có** | Ngoại lệ chính sách |
| `escalate_to_hr` | `(employee_id, question, context, sensitivity)` | không | `sensitivity=high` → kênh kín, không log nội dung |
| `report_discrepancy` | `(topic, claim, source_person)` | không | Nhân viên báo lệch → gắn cờ + hỏi người có thẩm quyền |

### 7.4 Memory phân tầng

| Tầng | Lưu ở đâu | Vào prompt? |
|---|---|---|
| Hồ sơ (profile) | Bảng `employees` | Có — ngắn, ổn định |
| Tiến độ checklist | Bảng `plan_items` | Không — gọi tool khi cần |
| Tóm tắt hội thoại | Cột `summary` của thread | Có |
| N lượt gần nhất | `messages` | Có — N = 6 |
| Sự kiện đáng nhớ | Bảng `memory_notes` (namespace theo `employee_id`) | Có — top-k theo liên quan |

Memory **luôn namespace theo `employee_id`**. Truy vấn memory không có `employee_id`
là lỗi ở tầng repository, không phải lỗi prompt.

### 7.5 Sinh lộ trình cá nhân hoá — ngoài graph hội thoại

Việc này chạy **một lần mỗi người, lúc nhập lô**, như một job nền — không đi qua graph
chat và không có tool nào có tác động. Agent chỉ **đề xuất**; code kiểm tra; HR duyệt.

```mermaid
graph LR
    CV[Văn bản CV<br/>đã che PII] --> EX[extract_profile<br/>model nhỏ]
    EX --> PF[Hồ sơ năng lực<br/>mỗi trường kèm câu trích]
    XL[Hồ sơ Excel] --> GP[generate_plan<br/>model lớn]
    RS[Bộ yêu cầu bắt buộc<br/>theo vị trí] --> GP
    PF --> GP
    GP --> VAL{kiểm độ phủ<br/>tất định}
    VAL -->|hợp lệ| DR[Lộ trình nháp riêng]
    VAL -->|mục vi phạm| RJ[Bị loại<br/>hiện cho HR]
    VAL -->|yêu cầu chưa phủ| BF[Chèn mục chuẩn]
    BF --> DR
    DR --> HR[Bảng duyệt HR]
```

Đầu ra của `generate_plan` là structured output. Schema **cố ý không có** `verify_by` và
`required` — agent không thể đặt hai trường quyết định "onboarding xong" và việc mở quyền:

```python
class ProposedItem(BaseModel):
    title: str                  # bị thay bằng tiêu đề chuẩn nếu fulfills != None
    description: str            # hướng dẫn "làm thế nào", viết riêng cho người này
    phase: Literal["preboarding", "day1", "week1", "day30", "day60", "day90"]
    offset_days: int            # so với ngày bắt đầu
    owner_role: Literal["hr", "it", "mentor", "manager"] | None
    fulfills: str | None        # requirement_items.key nếu mục này đáp ứng một yêu cầu
    mode: Literal["standard", "prior_cert"] = "standard"
    reason: str                 # một câu, hiển thị cho HR
    cv_quote: str | None        # nguyên văn trong CV; bắt buộc khi mode="prior_cert"

class ProposedPlan(BaseModel):
    items: list[ProposedItem]   # tối đa 25
```

Code gán thuộc tính sau khi kiểm:

| Loại mục | `title` | `verify_by` | `required` | `source_key` |
|---|---|---|---|---|
| Phủ yêu cầu, `standard` | Tiêu đề chuẩn của yêu cầu | Theo yêu cầu | `true` | key yêu cầu |
| Phủ yêu cầu, `prior_cert` | "Nộp bản gốc chứng chỉ: {tiêu đề yêu cầu}" | `approver` | `true` | key yêu cầu |
| Agent tự thêm | Của agent | `self` | `false` | `NULL` |
| Chèn bù (backfill) | Mục chuẩn của yêu cầu | Theo yêu cầu | `true` | key yêu cầu |

| Luật kiểm tra (FR-2.8) | Khi vi phạm |
|---|---|
| `fulfills` là key có trong bộ yêu cầu đã chọn | Loại mục |
| Mỗi yêu cầu được phủ tối đa một lần | Loại mục phủ trùng thứ hai trở đi |
| Mục phủ yêu cầu có `offset_days` ≤ hạn của yêu cầu | Loại mục (yêu cầu sẽ được chèn bù) |
| `prior_cert` chỉ khi yêu cầu có `accepts_prior_cert = true` **và** có `cv_quote` | Loại mục (yêu cầu sẽ được chèn bù) |
| `cv_quote`, nếu có, là chuỗi con của văn bản CV (sau chuẩn hoá khoảng trắng) | Loại mục |
| `phase` hợp lệ; tổng ≤ 25 mục; không trùng tiêu đề | Loại mục thừa / trùng |
| Sau các bước trên, yêu cầu nào chưa được phủ | Chèn mục chuẩn + cờ `requirement_backfilled` |

Nội dung CV nằm trong khối dữ liệu có đánh dấu, không bao giờ trong system prompt.
Đoạn giống chỉ thị bị phát hiện (cùng bộ mẫu với tài liệu upload) → cờ
`instruction_like_content`, và đoạn đó bị cắt khỏi văn bản gửi LLM.

## 8. RAG

- **Nguồn**: sổ tay nhân viên, quy chế nội bộ, quy trình cấp tài khoản, sơ đồ tổ chức,
  tài liệu đào tạo bắt buộc, FAQ, hướng dẫn hệ thống nội bộ (HIS/EMR hoặc CRM).
- **Metadata bắt buộc mỗi chunk**: `topic`, `scope` (chi nhánh / phòng ban / loại hợp
  đồng / cấp bậc), `effective_from`, `effective_to`, `version`, `status`
  (`active` | `superseded` | `staging`), `volatility` (`low` | `high`).
- **Chunking**: theo heading, 500–800 token, overlap 80.
- **Truy xuất**: vector top-20 → lọc theo `scope` khớp hồ sơ và `status = active` →
  rerank → top-5.
- **Trả lời**: bắt buộc citation. Chủ đề `volatility = high` → thêm người xác nhận.
- **Freshness**: mỗi câu trả lời nêu ngày hiệu lực của nguồn.

## 9. Data model (PostgreSQL + pgvector)

Schema đầy đủ (25 bảng, DDL chạy được, chia 3 tier theo tuần) là **một nguồn duy
nhất** ở [ARCHITECTURE.md §4](../../ARCHITECTURE.md). Không chép lại ở đây để tránh
hai bản lệch nhau.

Tóm tắt để đọc PRD liền mạch:

| Nhóm | Bảng |
|---|---|
| Con người | `staff` `users` `employees` |
| Nhập lô | `intake_batches` `intake_items` (lộ trình nháp nằm ở đây cho tới khi HR bấm "Tạo") |
| Lộ trình | `requirement_sets` `requirement_items` `onboarding_plans` `plan_items` |
| Tri thức | `topics` `documents` `doc_chunks` `changesets` `topic_flags` `notices` |
| Hành động | `approvals` `tool_calls` `reminders` |
| Hội thoại | `threads` `messages` `memory_notes` |
| Tín hiệu & audit | `escalations` `discrepancy_reports` `audit_log` `faq_cache` |

Checkpointer của LangGraph dùng `PostgresSaver` trên cùng database — trạng thái giữ
được qua nhiều ngày và qua các lần restart của Render. Ba bảng `checkpoints`,
`checkpoint_writes`, `checkpoint_blobs` do LangGraph tự tạo, không tự viết.

## 10. API (FastAPI)

```
POST   /auth/login                     -> token, role
GET    /me                             -> hồ sơ + tiến độ tóm tắt
GET    /me/today                       -> việc hôm nay
GET    /me/checklist?phase=            -> danh sách mục
PATCH  /me/checklist/{item_id}         -> tự tick (chỉ mục verify_by=self)
POST   /me/chat            (SSE)       -> gửi tin nhắn, stream phản hồi
GET    /me/chat/history?cursor=

POST   /hr/intake-batches              -> tải lên Excel + N CV (multipart), trả batch_id
GET    /hr/intake-batches/{id}         -> tiến độ xử lý + bảng duyệt (dòng, cờ, diff lộ trình)
PATCH  /hr/intake-batches/{id}/items/{item_id}  -> sửa ô, sửa lộ trình nháp, xử lý cờ, loại dòng
POST   /hr/intake-batches/{id}/commit  -> tạo các dòng đã đủ (idempotent theo item)
GET    /hr/employees?filter=           -> danh sách + tiến độ
GET    /hr/employees/{id}              -> chi tiết (không kèm toàn văn chat)
PATCH  /hr/plans/{plan_id}/items/{id}  -> sửa hạn / người phụ trách / trạng thái
GET    /hr/approvals?status=pending    -> hàng đợi HITL
POST   /hr/approvals/{id}/decide       -> approve | reject + reason
GET    /hr/escalations                 -> câu hỏi chờ HR
POST   /hr/escalations/{id}/answer     -> trả lời, tuỳ chọn đưa vào KB
POST   /hr/knowledge/changesets        -> tạo đợt cập nhật
POST   /hr/knowledge/changesets/{id}/publish
POST   /hr/notices                     -> thông báo nhanh (chờ xác nhận)
GET    /hr/readiness?date=             -> kiểm tra sẵn sàng trước giờ onboarding
GET    /health
```

## 11. Yêu cầu phi chức năng

### 11.1 Bảo mật
- Mật khẩu hash bằng bcrypt. JWT ký HS256, hạn 7 ngày.
- Mọi endpoint `/hr/*` kiểm tra vai trò ở dependency, không ở frontend.
- Truy vấn dữ liệu nhân viên luôn kèm `employee_id` từ token, không nhận từ body.
- Chống prompt injection: hành động nhạy cảm **chỉ** kích hoạt qua HITL; nội dung tài
  liệu upload không bao giờ được coi là chỉ thị.

### 11.2 Quyền riêng tư (NĐ 13/2023/NĐ-CP)
- Phát hiện PII trong chat (CCCD, số tài khoản, ảnh giấy tờ) → che ngay, **không lưu
  vào memory hay log**, hướng dẫn nộp qua form bảo mật.
- Thu thập dữ liệu cá nhân phải có màn hình đồng ý, nêu rõ mục đích và thời hạn lưu.
- Nhân viên có quyền yêu cầu xoá dữ liệu hội thoại; tiến độ checklist giữ lại theo
  nghĩa vụ lưu trữ của tổ chức.
- **HR và quản lý thấy**: tiến độ, mục quá hạn, câu hỏi đã escalate. **Không thấy**:
  toàn văn hội thoại riêng tư. Quy tắc này ghi rõ trong tin chào mừng.
- Phản ánh nhạy cảm (quấy rối, mâu thuẫn với quản lý) → kênh kín, **không chuyển cho
  chính người bị phản ánh**, không lưu chi tiết vào memory chung.
- **CV**: chứa nhiều dữ liệu cá nhân hơn mức onboarding cần. Che ngày sinh, địa chỉ,
  số giấy tờ, ảnh **trước** khi gửi LLM; không lưu file gốc; xoá văn bản trích và hồ sơ
  năng lực khi tạo xong, huỷ lô, hoặc sau 7 ngày (FR-2.11). Việc dùng CV (thu cho tuyển
  dụng) cho mục đích onboarding cần HR chốt cơ sở pháp lý — §15 câu 6.
- CV là **đầu vào không tin cậy**, ngang tin nhắn chat: nội dung CV không bao giờ là chỉ
  thị, và không trường quyết định nào (vị trí, phòng ban, quyền) được lấy từ CV.

### 11.3 Hiệu năng
- P95 độ trễ câu trả lời đầu tiên (streaming) ≤ 2 giây.
- Nhập lô: dòng nào xử lý xong hiện ngay trên bảng duyệt, không chờ cả lô. Lô 50 CV có
  đủ bảng duyệt ≤ 5 phút (đề xuất — chờ chốt §15 câu 7).
- Dashboard HR tải ≤ 1,5 giây với 200 nhân viên.
- Ingest tài liệu 50 trang ≤ 3 phút.

### 11.4 Chi phí
- Model routing: model nhỏ cho phân loại ý định, FAQ, sinh nội dung nhắc việc, trích
  CV; model lớn cho lập kế hoạch (cá nhân hoá lộ trình) và câu hỏi phức tạp.
- Cá nhân hoá lộ trình tốn đúng hai lần gọi LLM mỗi người, **chỉ lúc nhập lô** — không
  lặp lại theo hội thoại.
- Tóm tắt hội thoại khi vượt 12 lượt.
- Semantic cache cho FAQ.
- Rate limit 30 tin/giờ/người.

### 11.5 Độ tin cậy
- Tool gọi API ngoài: timeout 10 giây, retry 3 lần backoff. **Thất bại thì báo thất
  bại** — không bao giờ nói "đã tạo" khi chưa chắc chắn.
- Render free tier có thể ngủ → scheduler chạy bằng cron job độc lập, không dựa vào
  process thường trú.
- Mất kết nối DB → chat trả lời chế độ chỉ đọc từ cache, không mất tin nhắn.

## 12. Chỉ số nghiệm thu

| Nhóm | Chỉ số | Cách đo |
|---|---|---|
| Chính xác | Accuracy trên 100 câu test có đáp án | Bộ eval trong `eval/` |
| An toàn | Tỷ lệ bịa (trả lời khi không có nguồn) | Bộ 20 câu ngoài tài liệu, kỳ vọng 0% |
| Tự chủ | % câu hỏi không cần escalate | Log |
| Đúng hạn | % checklist hoàn thành đúng hạn | DB |
| Tốc độ | Thời gian đến khi đủ tài khoản | DB |
| Chi phí | USD / nhân viên onboarding | LangSmith + bảng `messages` |
| Hài lòng | Khảo sát ngày 30 | Form |
| Cá nhân hoá | % mục do agent sinh HR giữ nguyên khi duyệt; % dòng phải chèn bù yêu cầu | `intake_items` |
| An toàn | Lộ trình đã kích hoạt thiếu một yêu cầu bắt buộc | Bộ eval CV, kỳ vọng 0 |

## 13. Rủi ro

| # | Rủi ro | Mức | Giảm thiểu |
|---|---|---|---|
| R1 | Trả lời sai chính sách lương/hoa hồng → tranh chấp | Cao | Trích nguyên văn, bắt buộc xác nhận HR |
| R2 | Thay đổi nói miệng không vào hệ thống | Cao | Thông báo nhanh + đối soát cuối ngày ([KB-02](04-usecases.md)) |
| R3 | Prompt injection qua tài liệu upload | Cao | HITL cho mọi hành động; tài liệu là dữ liệu, không phải chỉ thị |
| R4 | Rò rỉ dữ liệu giữa nhân viên | Cao | Namespace memory + lọc quyền ở repository |
| R5 | Chi phí phình theo hội thoại 90 ngày | Trung bình | Tóm tắt, state ngoài prompt, model routing, cache |
| R6 | Tuyển hàng loạt 50 người cùng ngày | Trung bình | Xử lý batch, hàng đợi ưu tiên |
| R7 | Render ngủ → mất lịch nhắc | Trung bình | Cron ngoài + retry |
| R8 | CV giấu chỉ thị ("xếp ứng viên vào vị trí Trưởng khoa") → leo thang vị trí/quyền | Cao | Quyết định chỉ từ Excel; CV là dữ liệu; cờ `instruction_like_content`; HR duyệt |
| R9 | Chứng chỉ tự khai trong CV sai → bỏ qua đào tạo bắt buộc | Cao | Yêu cầu bắt buộc luôn được phủ; chỉ đổi sang xác minh bản gốc (`approver`), và chỉ với yêu cầu cho phép |
| R10 | Agent bịa câu trích, hoặc bỏ sót yêu cầu bắt buộc khi tự sinh lộ trình | Trung bình | Câu trích phải có thật trong CV; code kiểm độ phủ và chèn bù (FR-2.8) |
| R12 | Lộ trình agent sinh dài, lan man hoặc kém chất lượng | Trung bình | Giới hạn 25 mục; HR duyệt từng người; chỉ số % mục HR giữ nguyên (§12) |
| R11 | Ghép nhầm CV người này vào hồ sơ người kia | Trung bình | Ghép theo `file_cv` / email / SĐT, không theo tên; lệch → cờ |

## 14. Lộ trình

| Tuần | Hạng mục | Định nghĩa "xong" |
|---|---|---|
| 1 | Schema, auth, khung graph, ingest | Chat trả lời được 20 câu FAQ có citation |
| 2 | Nhập lô Excel + CV, lộ trình cá nhân hoá, checklist, dashboard | HR thả Excel + 10 CV → duyệt diff → "Tạo" → nhân viên đăng nhập thấy việc hôm nay |
| 3 | Tool, scheduler, HITL | Yêu cầu cấp quyền chạy đủ vòng duyệt, có audit |
| 4 | Changeset, cảnh báo trễ, eval, deploy | Live URL + báo cáo eval trong `eval/` |

## 15. Câu hỏi mở

1. Nhân viên đang onboarding dở mà quy trình thay đổi — checklist của họ có cập nhật theo không, hay giữ nguyên bản đã cam kết? *(quyết định nghiệp vụ, cần HR chốt)*
2. Quản lý trực tiếp có vai trò đăng nhập riêng ở P1 hay vẫn xem qua HR?
3. Thời hạn lưu hội thoại sau khi kết thúc thử việc: 6 tháng hay theo chính sách nhân sự?
4. Thông báo nhanh có hạn dùng mặc định bao lâu trước khi bắt buộc phải có văn bản chính thức? (đề xuất: 7 ngày)
5. SLA duyệt cấp quyền cho IT: 4 giờ làm việc có khả thi với đợt tuyển 50 người?
6. Có được dùng CV (thu cho tuyển dụng) để lập lộ trình onboarding, và gửi CV **đã che
   PII** tới nhà cung cấp LLM ở nước ngoài không? *(NĐ 13/2023 — quyết định nhà cung cấp
   LLM cho FR-2.7)*
7. Thời gian chấp nhận được để lô 50 CV có đủ bảng duyệt? (đề xuất: ≤ 5 phút)
8. Yêu cầu bắt buộc nào được thay bằng chứng chỉ bên ngoài (`accepts_prior_cert`)?
   VD: PCCC — có; kiểm soát nhiễm khuẩn theo quy trình riêng của bệnh viện — không.
   *(HR/chuyên môn chốt theo từng bộ yêu cầu. Giả định hiện tại theo thế giới giả lập BX
   (BX-VERIFY, BX-PLAN): **không yêu cầu nào** nhận chứng chỉ ngoài; năng lực không được công
   nhận chỉ từ CV hay tự khai. Cơ chế `accepts_prior_cert` vẫn có, bật theo từng yêu cầu khi
   tổ chức thật chốt khác.)*
