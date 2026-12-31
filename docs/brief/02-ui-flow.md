# Wireframe & UI Flow — BO-06: Onboarding Buddy Agent

| | |
|---|---|
| Phiên bản | v0.2 — 2026-09-30 |
| Frontend | Next.js (App Router) · Tailwind |
| Liên quan | [Brief](README.md) · [PRD](01-prd.md) · [Use cases](04-usecases.md) |

Wireframe dưới đây vẽ bằng ASCII, đủ để dựng giao diện mà không khoá cứng phong cách
thiết kế. Ưu tiên: **mobile-first cho nhân viên** (họ dùng điện thoại trong tuần đầu,
tay còn xách laptop và giấy tờ), **desktop-first cho HR** (họ ngồi máy, cần bảng).

---

## 1. Sitemap

```
/login                          Đăng nhập, chọn vai trò tự động theo tài khoản

Nhân viên mới (role: employee)
  /me                           Hôm nay — màn hình mặc định
  /me/checklist                 Checklist theo giai đoạn
  /me/chat                      Hỏi đáp với agent
  /me/plan                      Lộ trình 30-60-90
  /me/contacts                  Người liên hệ
  /me/profile                   Hồ sơ + form khai báo bảo mật

HR (role: hr)
  /hr                           Dashboard
  /hr/employees                 Danh sách nhân viên đang onboarding
  /hr/employees/[id]            Chi tiết một người
  /hr/intake                    Nhập đợt tuyển: Excel trúng tuyển + CV
  /hr/intake/[id]               Bảng duyệt lô + lộ trình riêng từng người
  /hr/approvals                 Hàng đợi duyệt (HITL)
  /hr/inbox                     Câu hỏi escalate
  /hr/knowledge                 Tài liệu + bộ yêu cầu bắt buộc theo vị trí
  /hr/knowledge/changesets/[id] Một đợt cập nhật
  /hr/notices/new               Thông báo nhanh
  /hr/readiness                 Kiểm tra sẵn sàng trước giờ onboarding
```

## 2. Luồng chính

### 2.1 Đăng nhập và định tuyến

```mermaid
graph LR
    A[/login] --> B{Xác thực}
    B -->|sai| A
    B -->|role=employee| C[/me]
    B -->|role=hr| D[/hr]
    C --> E{Lần đầu đăng nhập?}
    E -->|có| F[Màn hình chào mừng<br/>+ đồng ý xử lý dữ liệu<br/>+ tuyên bố giới hạn của agent]
    E -->|không| C
```

Màn hình chào mừng lần đầu **bắt buộc** hiển thị một đoạn định khung kỳ vọng:

> Mình trả lời dựa trên tài liệu cập nhật đến **[ngày giờ]**. Nếu HR hoặc quản lý
> trực tiếp của bạn thông báo khác, hãy theo thông báo của họ và báo lại cho mình nhé.

Một câu này quyết định việc nhân viên tin ai khi có mâu thuẫn. Không được bỏ.

### 2.2 Ngày đầu tiên của nhân viên

```mermaid
graph TD
    A[07:30 nhận tin chào mừng<br/>soạn tại thời điểm gửi] --> B[08:00 mở app → /me]
    B --> C[Thấy 3 việc hôm nay]
    C --> D{Có thắc mắc?}
    D -->|có| E[/me/chat]
    E --> F{Agent trả lời được?}
    F -->|có| G[Trả lời + citation]
    F -->|chủ đề đang stale| H[Báo đang cập nhật<br/>+ số HR phụ trách]
    F -->|không có trong tài liệu| I[Chuyển HR<br/>+ hẹn thời gian trả lời]
    D -->|không| J["Làm việc, tick checklist"]
    J --> K[Agent nhắc mốc tiếp theo]
```

### 2.3 Yêu cầu cấp quyền hệ thống — HITL

```mermaid
sequenceDiagram
    participant NV as Nhân viên
    participant AG as Agent
    participant HR as HR/IT
    NV->>AG: "Em cần quyền vào HIS"
    AG->>NV: Bạn muốn mình TẠO YÊU CẦU THẬT hay chỉ HƯỚNG DẪN CÁCH LÀM?
    NV->>AG: Tạo yêu cầu
    AG->>AG: interrupt — graph dừng, state lưu checkpoint
    AG->>HR: Yêu cầu vào /hr/approvals
    Note over HR: Quá SLA 4h → nhắc<br/>Quá 8h → báo cấp trên
    HR->>AG: Duyệt / Từ chối + lý do
    AG->>NV: Kết quả + bước tiếp theo
    AG->>AG: Ghi audit_log
```

### 2.4 HR cập nhật tài liệu bằng changeset

```mermaid
graph LR
    A[Tạo changeset] --> B[Thêm 1..n tài liệu]
    B --> C[Gắn cờ stale<br/>NGAY khi upload]
    C --> D[Worker xử lý ở staging<br/>ưu tiên theo ảnh hưởng]
    D --> E{Xong hết?}
    E -->|chưa| D
    E -->|rồi| F[Chuyển active<br/>trong 1 transaction]
    F --> G[Gỡ cờ · xoá cache · ghi audit]
```

### 2.5 HR nhập đợt tuyển — Excel + CV → lộ trình cá nhân hoá

```mermaid
sequenceDiagram
    participant HR as HR
    participant UI as /hr/intake
    participant JOB as Job nhập lô
    participant LLM as LLM
    HR->>UI: thả danh_sach.xlsx + N CV
    UI->>JOB: tạo lô, validate Excel theo mẫu
    loop mỗi dòng, song song có giới hạn
        JOB->>JOB: ghép CV (file_cv → email → SĐT) · che PII
        JOB->>LLM: trích hồ sơ năng lực
        JOB->>LLM: sinh lộ trình riêng (ràng buộc: bộ yêu cầu bắt buộc)
        JOB->>JOB: kiểm độ phủ tất định → lộ trình nháp + cờ
        JOB-->>UI: dòng sẵn sàng (hiện ngay, không chờ cả lô)
    end
    HR->>UI: xem lộ trình + độ phủ yêu cầu từng người, sửa, xử lý cờ
    HR->>UI: [Tạo N người đã đủ]
    UI->>JOB: mỗi người một transaction → tài khoản + lộ trình active
    JOB->>JOB: xoá văn bản CV
```

Thứ tự quyết định không đổi được: **Excel quyết định hồ sơ, agent sinh lộ trình riêng,
bộ yêu cầu bắt buộc ràng buộc, HR duyệt.** Màn
hình không có ô nào cho phép lấy vị trí hay phòng ban từ CV.

## 3. Wireframe — Nhân viên mới

### 3.1 `/me` — Hôm nay (mobile)

```
┌─────────────────────────────┐
│ ☰  Onboarding Buddy      👤 │
├─────────────────────────────┤
│                             │
│  Chào Nam 👋                │
│  Ngày 1 / 90 · Điều dưỡng   │
│  Khoa Nội                   │
│                             │
│  ████████░░░░░░░░  42%      │
│                             │
│  HÔM NAY (3)                │
│ ┌─────────────────────────┐ │
│ │ 🔴 QUÁ HẠN              │ │
│ │ Nộp giấy khám sức khoẻ  │ │
│ │ Hạn: hôm qua            │ │
│ │ → Chị Lan (HR), P.201   │ │
│ └─────────────────────────┘ │
│ ┌─────────────────────────┐ │
│ │ 09:30  Gặp HR           │ │
│ │ Phòng 201, tầng 2       │ │
│ │ Chị Lan · 09xx xxx xxx  │ │
│ │              [Chỉ đường]│ │
│ └─────────────────────────┘ │
│ ┌─────────────────────────┐ │
│ │ 14:00  Gặp mentor       │ │
│ │ Anh Minh · Khoa Nội     │ │
│ └─────────────────────────┘ │
│                             │
│  [ Xem toàn bộ checklist ]  │
│                             │
├─────────────────────────────┤
│  🏠     ☑️      💬     👥   │
│ Hôm nay Checklist Chat Liên hệ│
└─────────────────────────────┘
```

Quy tắc hiển thị: tối đa 5 thẻ. Quá hạn luôn lên đầu, viền đỏ. Mỗi thẻ có **địa điểm
và người phụ trách** — đây là hai thứ nhân viên mới hỏi nhiều nhất.

### 3.2 `/me/checklist`

```
┌─────────────────────────────┐
│ ←  Checklist            42% │
├─────────────────────────────┤
│ [Tất cả][Chưa xong][Quá hạn]│
│                             │
│ ▼ TRƯỚC NGÀY 1      (3/3) ✓ │
│   ☑ Ký hợp đồng             │
│   ☑ Nộp hồ sơ cá nhân       │
│   ☑ Xác nhận ngày đi làm    │
│                             │
│ ▼ NGÀY 1            (2/5)   │
│   ☑ Nhận thẻ nhân viên      │
│   ☑ Gặp HR                  │
│   ☐ Nộp giấy khám sức khoẻ  │
│     🔴 Quá hạn · Bắt buộc   │
│     [Cách nộp] [Đã nộp]     │
│   ⏳ Cấp tài khoản HIS      │
│     Chờ IT duyệt · gửi 09:15│
│     ⓘ Mục này do hệ thống   │
│       xác nhận, bạn không   │
│       cần tự đánh dấu       │
│   ☐ Nhận laptop             │
│                             │
│ ▶ TUẦN 1            (0/6)   │
│ ▶ 30 NGÀY           (0/4)   │
└─────────────────────────────┘
```

Ba trạng thái phân biệt rõ bằng ký hiệu: `☑` xong · `☐` tự tick được · `⏳` chờ hệ
thống hoặc người duyệt (không cho tick). Nhầm lẫn ở đây sinh ra đúng cái lỗi "báo đã
xong nhưng thực tế chưa".

### 3.3 `/me/chat`

```
┌─────────────────────────────┐
│ ←  Hỏi Buddy                │
├─────────────────────────────┤
│                             │
│  ┌─────────────────────────┐│
│  │ Mình trả lời theo tài   ││
│  │ liệu cập nhật đến       ││
│  │ 19/09/2026. HR hoặc     ││
│  │ quản lý nói khác thì    ││
│  │ theo họ nhé.            ││
│  └─────────────────────────┘│
│                             │
│              ┌─────────────┐│
│              │ Em xin nghỉ ││
│              │ phép thế nào?│
│              └─────────────┘│
│  ┌─────────────────────────┐│
│  │ Bạn nộp đơn trên cổng   ││
│  │ nội bộ trước 3 ngày,    ││
│  │ quản lý trực tiếp duyệt.││
│  │                         ││
│  │ 📄 Quy chế nghỉ phép    ││
│  │    v2.1 · hiệu lực      ││
│  │    01/07/2026           ││
│  │    [Xem đoạn trích]     ││
│  └─────────────────────────┘│
│                             │
│  ┌─────────────────────────┐│
│  │ ⚠️ Lịch hôm nay vừa có  ││
│  │ điều chỉnh và đang được ││
│  │ cập nhật. Bạn chờ vài   ││
│  │ phút, hoặc gọi chị Lan  ││
│  │ (HR) 09xx xxx xxx nhé.  ││
│  └─────────────────────────┘│
│                             │
│ [Nghỉ phép?][Chấm công?][+] │
│ ┌─────────────────────┐ [→] │
│ │ Nhập câu hỏi...     │     │
│ └─────────────────────┘     │
└─────────────────────────────┘
```

Bốn kiểu bong bóng khác nhau về thị giác:

| Kiểu | Dấu hiệu | Khi nào |
|---|---|---|
| Trả lời thường | Nền trắng + thẻ citation | Có nguồn, đủ tự tin |
| Đang cập nhật | Nền vàng + ⚠️ + số điện thoại người phụ trách | Chủ đề có cờ `stale` |
| Chuyển HR | Nền xám + "Đã chuyển chị Lan, thường trả lời trong 2 giờ" | Không có trong tài liệu |
| HR trả lời | Nền xanh + avatar HR + nhãn "Chị Lan (HR)" | HR can thiệp trực tiếp |

### 3.4 `/me/contacts`

```
┌─────────────────────────────┐
│ ←  Người liên hệ            │
├─────────────────────────────┤
│  KHI CẦN GẤP                │
│ ┌─────────────────────────┐ │
│ │ 👤 Chị Lan — HR         │ │
│ │ Hồ sơ, chính sách       │ │
│ │ 09xx xxx xxx   [Gọi]    │ │
│ └─────────────────────────┘ │
│ ┌─────────────────────────┐ │
│ │ 👤 Anh Minh — Mentor    │ │
│ │ Chuyên môn, quy trình   │ │
│ │ khoa                    │ │
│ │ 09xx xxx xxx   [Gọi]    │ │
│ └─────────────────────────┘ │
│ ┌─────────────────────────┐ │
│ │ 👤 IT Support           │ │
│ │ Tài khoản, máy tính     │ │
│ │ Ext. 123       [Gọi]    │ │
│ └─────────────────────────┘ │
│                             │
│  Cập nhật 19/09/2026        │
│  Thông tin sai? [Báo lại]   │
└─────────────────────────────┘
```

Nút **[Báo lại]** là cảm biến rẻ nhất của hệ thống: nhân viên đang ở văn phòng, họ
biết chị Hoa đã chuyển bộ phận trước cả khi ai đó nhớ ra phải cập nhật tài liệu.

### 3.5 `/me/profile` — khai báo thông tin

```
┌─────────────────────────────┐
│ ←  Hồ sơ của bạn            │
├─────────────────────────────┤
│  🔒 Biểu mẫu bảo mật        │
│  Thông tin dưới đây được mã │
│  hoá. Đừng gửi giấy tờ qua  │
│  khung chat.                │
│                             │
│  Số CCCD                    │
│  ┌─────────────────────────┐│
│  │                         ││
│  └─────────────────────────┘│
│  Số tài khoản ngân hàng     │
│  ┌─────────────────────────┐│
│  │                         ││
│  └─────────────────────────┘│
│  Ảnh CCCD  [ Tải lên ]      │
│                             │
│  ☐ Tôi đồng ý cho công ty   │
│    xử lý dữ liệu cá nhân    │
│    theo [Chính sách]        │
│                             │
│        [ Gửi hồ sơ ]        │
└─────────────────────────────┘
```

Nếu nhân viên vẫn dán CCCD vào chat: agent che dữ liệu ngay trong bong bóng, **không
ghi vào memory hay log**, và trả lời "Mình đã ẩn thông tin này. Bạn nộp ở mục Hồ sơ
nhé" kèm nút mở thẳng màn hình trên.

## 4. Wireframe — HR

### 4.1 `/hr` — Dashboard

```
┌────────────────────────────────────────────────────────────────────────┐
│  Onboarding Buddy · HR          🔔 5    Chị Lan ▾                      │
├────────────────────────────────────────────────────────────────────────┤
│ ┌──────────┬──────────┬──────────┬──────────┬──────────┐              │
│ │ Đang OB  │ Đúng hạn │ Cần chú ý│ Chờ duyệt│ Câu hỏi  │              │
│ │   24     │   19     │    5     │    3     │ chưa trả │              │
│ │          │   79%    │   🔴     │   ⏳     │    2     │              │
│ └──────────┴──────────┴──────────┴──────────┴──────────┘              │
│                                                                        │
│  ⚠️ CẦN CHÚ Ý                                        [Xem tất cả →]    │
│ ┌────────────────────────────────────────────────────────────────────┐ │
│ │ Nguyễn Văn Nam · Điều dưỡng · Ngày 3                               │ │
│ │ 🔴 2 mục quá hạn · Chưa có tài khoản HIS (chờ IT 26h)               │ │
│ │                                    [Nhắc] [Mở chi tiết]            │ │
│ ├────────────────────────────────────────────────────────────────────┤ │
│ │ Trần Thị Mai · Sale BĐS · Ngày 5                                   │ │
│ │ 🟡 Không phản hồi 2 ngày · Chưa xong đào tạo sản phẩm               │ │
│ │                                    [Nhắc] [Mở chi tiết]            │ │
│ └────────────────────────────────────────────────────────────────────┘ │
│                                                                        │
│  ❓ CÂU HỎI AGENT KHÔNG TRẢ LỜI ĐƯỢC (2)                               │
│ ┌────────────────────────────────────────────────────────────────────┐ │
│ │ "Trực đêm có được tính phụ cấp ăn ca không?"   Nam · 2h trước      │ │
│ │                                      [Trả lời] [Thêm vào KB]       │ │
│ └────────────────────────────────────────────────────────────────────┘ │
│                                                                        │
│  📊 CÂU HỎI HAY GẶP TUẦN NÀY                                           │
│  Chấm công 18 · Nghỉ phép 14 · Gửi xe 11 · BHXH 9 · Căng tin 7        │
└────────────────────────────────────────────────────────────────────────┘
```

Thứ tự khối cố định theo mức khẩn: **Cần chú ý** trước, **Câu hỏi chưa trả lời** sau,
thống kê cuối. HR mở dashboard là để biết phải làm gì, không phải để ngắm biểu đồ.

### 4.2 `/hr/employees/[id]` — chi tiết

```
┌────────────────────────────────────────────────────────────────────────┐
│ ← Nguyễn Văn Nam · Điều dưỡng · Khoa Nội · Bắt đầu 18/09/2026          │
├────────────────────────────────────────────────────────────────────────┤
│ [Lộ trình] [Hoạt động] [Câu hỏi đã chuyển] [Ghi chú]                   │
│                                                                        │
│ Tiến độ  ████████░░░░░░░░  42%   (8/19 mục bắt buộc)                   │
│                                                                        │
│ NGÀY 1                                                                 │
│  ☑ Nhận thẻ nhân viên          hoàn thành 18/09 08:40                 │
│  ☑ Gặp HR                      hoàn thành 18/09 09:35                 │
│  🔴 Nộp giấy khám sức khoẻ     quá hạn 1 ngày    [Dời hạn] [Đánh dấu] │
│  ⏳ Cấp tài khoản HIS          chờ IT 26h  ⚠️ quá SLA  [Nhắc IT]      │
│                                                                        │
│ TUẦN 1                                                                 │
│  ☐ Đào tạo kiểm soát nhiễm khuẩn   hạn 25/09   [Dời hạn]              │
│  ☐ Đào tạo an toàn người bệnh      hạn 25/09                          │
│                                                                        │
│                          [+ Thêm mục]  [Sinh lại lộ trình]            │
│ ┌────────────────────────────────────────────────────────────────────┐ │
│ │ 🔒 Bạn xem được tiến độ và các câu hỏi Nam chủ động chuyển cho HR. │ │
│ │ Hội thoại riêng giữa Nam và agent không hiển thị ở đây.            │ │
│ └────────────────────────────────────────────────────────────────────┘ │
└────────────────────────────────────────────────────────────────────────┘
```

Khối khoá 🔒 ở cuối không phải trang trí — nó là cam kết quyền riêng tư đã hứa với
nhân viên ở tin chào mừng, hiển thị ngay chỗ HR có thể kỳ vọng ngược lại.

### 4.3 `/hr/approvals` — hàng đợi HITL

```
┌────────────────────────────────────────────────────────────────────────┐
│ ← Chờ duyệt (3)                        [Tất cả][Quá SLA][Cấp quyền]    │
├────────────────────────────────────────────────────────────────────────┤
│ ┌────────────────────────────────────────────────────────────────────┐ │
│ │ ⚠️ QUÁ SLA 22h                                                     │ │
│ │ Cấp quyền HIS — mức "Điều dưỡng, chỉ khoa Nội"                     │ │
│ │ Cho: Nguyễn Văn Nam · Điều dưỡng · Khoa Nội                        │ │
│ │ Lý do: mục bắt buộc trong lộ trình ngày 1                          │ │
│ │ Yêu cầu bởi: Agent thay mặt Nam · 18/09 09:15                      │ │
│ │ ⓘ Chứng chỉ hành nghề: đã xác minh 17/09                           │ │
│ │                                                                    │ │
│ │  [✓ Duyệt]  [✗ Từ chối]  Lý do: ┌────────────────────────┐        │ │
│ │                                  └────────────────────────┘        │ │
│ └────────────────────────────────────────────────────────────────────┘ │
│ ┌────────────────────────────────────────────────────────────────────┐ │
│ │ Ngoại lệ chính sách — nghỉ 2 ngày trong tuần thử việc đầu          │ │
│ │ Cho: Trần Thị Mai · Sale BĐS                                       │ │
│ │ Lý do nhân viên nêu: việc gia đình                                 │ │
│ │                                          [✓ Duyệt] [✗ Từ chối]     │ │
│ └────────────────────────────────────────────────────────────────────┘ │
└────────────────────────────────────────────────────────────────────────┘
```

Với miền y tế, thẻ cấp quyền HIS/EMR luôn hiện dòng ⓘ về chứng chỉ hành nghề. Duyệt
quyền chạm dữ liệu bệnh nhân mà không thấy trạng thái chứng chỉ là một lỗi thiết kế.

### 4.4 `/hr/notices/new` — thông báo nhanh

```
┌────────────────────────────────────────────────────────────────────────┐
│ ← Thông báo nhanh                                                      │
├────────────────────────────────────────────────────────────────────────┤
│  Dùng khi có thay đổi đã xảy ra nhưng chưa có văn bản chính thức.      │
│                                                                        │
│  Nội dung                                                              │
│  ┌──────────────────────────────────────────────────────────────────┐ │
│  │ Từ hôm nay yêu cầu cấp tài khoản do IT duyệt, không qua HR nữa.  │ │
│  └──────────────────────────────────────────────────────────────────┘ │
│  [🎤 Ghi âm]  [📷 Chụp công văn]                                       │
│                                                                        │
│  Agent hiểu như sau — kiểm tra giúp:                                   │
│  ┌──────────────────────────────────────────────────────────────────┐ │
│  │ Chủ đề:      Quy trình cấp tài khoản                             │ │
│  │ Thay đổi:    Người duyệt HR → IT                                 │ │
│  │ Áp dụng cho: [Toàn công ty ▾]                                    │ │
│  │ Từ:          [20/09/2026 ▾]  Đến: [27/09/2026 ▾]                 │ │
│  │ Thẩm quyền:  Trưởng phòng HR                                     │ │
│  └──────────────────────────────────────────────────────────────────┘ │
│                                                                        │
│  ⓘ Thông báo có hiệu lực ngay, gắn nhãn "chưa có văn bản chính thức"  │
│    và hết hạn sau 7 ngày. Agent sẽ nhắc bạn bổ sung văn bản.          │
│                                                                        │
│                                      [Huỷ]  [Xác nhận đăng]            │
└────────────────────────────────────────────────────────────────────────┘
```

Toàn bộ màn hình này tồn tại để việc cập nhật tốn **10 giây** thay vì 10 phút. Nếu
quy trình upload đắt hơn thế, người ta sẽ không làm, và agent sẽ nói sai — xem
[KB-02](04-usecases.md).

### 4.5 `/hr/readiness` — kiểm tra trước giờ G

```
┌────────────────────────────────────────────────────────────────────────┐
│ ← Sẵn sàng cho hôm nay · 20/09/2026 · 07:45                            │
├────────────────────────────────────────────────────────────────────────┤
│  👥 20 người onboarding hôm nay, giờ bắt đầu 08:00                     │
│                                                                        │
│  CẬP NHẬT TÀI LIỆU                                                     │
│   ✅ 4/5 thay đổi đã áp dụng                                           │
│   ⏳ 1 đang xử lý — Quy định chấm công (ETA 07:52)                     │
│                                                                        │
│  TIN NHẮN                                                              │
│   ⏸️ 2 tin chào mừng đang bị giữ lại                                   │
│      Lý do: tham chiếu tài liệu đang cập nhật                          │
│      [Gửi kèm cảnh báo]  [Chờ tiếp]  [Tôi tự nhắn]                    │
│                                                                        │
│  XUNG ĐỘT                                                              │
│   ⚠️ FAQ "Phòng đào tạo ở đâu" vẫn ghi tầng 3                          │
│      Tài liệu mới ghi tầng 5                     [Sửa FAQ]            │
│                                                                        │
│  ┌──────────────────────────────────────────────────────────────────┐ │
│  │  Trạng thái: CHƯA SẴN SÀNG — còn 1 xung đột cần xử lý            │ │
│  └──────────────────────────────────────────────────────────────────┘ │
└────────────────────────────────────────────────────────────────────────┘
```

Màn hình này chạy tự động lúc **T–15 phút** trước giờ onboarding của ngày. Nó tồn tại
vì kịch bản [KB-01](04-usecases.md): thời điểm hệ thống dễ sai nhất trùng đúng lúc
nhân viên hỏi nhiều nhất.

### 4.6 `/hr/knowledge` — changeset

```
┌────────────────────────────────────────────────────────────────────────┐
│ ← Kho tri thức                            [+ Đợt cập nhật mới]         │
├────────────────────────────────────────────────────────────────────────┤
│  ĐỢT #42 — nháp                                     [Phát hành cả đợt] │
│   📄 Sơ đồ phòng đào tạo.pdf        Chủ đề: Địa điểm    ⚡ 20 người     │
│   📄 Lịch onboarding T9.xlsx        Chủ đề: Lịch ngày 1 ⚡ 20 người     │
│   📄 Phân công mentor.docx          Chủ đề: Người LH    ⚡ 20 người     │
│   📄 Quy trình cấp TK v3.pdf        Chủ đề: Cấp TK      ⚡ 20 người     │
│   📄 Quy định chấm công v2.pdf      Chủ đề: Chấm công   · 0 người      │
│                                                                        │
│   ⓘ Cả đợt được xử lý ở vùng chờ và chỉ có hiệu lực cùng lúc. Agent    │
│     không bao giờ đọc nửa cũ nửa mới.                                  │
│                                                                        │
│  TÀI LIỆU ĐANG HIỆU LỰC                          [Lọc ▾] [Tìm...]      │
│   Quy chế nghỉ phép          v2.1  01/07/2026   ✅ active              │
│   Quy chế nghỉ phép          v2.0  01/01/2026   ⊘ superseded           │
│   Sổ tay nhân viên           v4    15/08/2026   ✅ active              │
│   ⚠️ FAQ onboarding          v1    02/03/2026   mâu thuẫn với Sơ đồ PĐT│
└────────────────────────────────────────────────────────────────────────┘
```

### 4.7 `/hr/intake` — nhập đợt tuyển

```
┌────────────────────────────────────────────────────────────────────────┐
│ ← Nhập đợt tuyển                                    [Tải mẫu Excel]    │
├────────────────────────────────────────────────────────────────────────┤
│  1. DANH SÁCH TRÚNG TUYỂN (bắt buộc)                                   │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │ 📊 Kéo thả file .xlsx theo mẫu                                   │  │
│  │    danh_sach_T10.xlsx · 12 dòng · ✅ đúng mẫu                    │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│  2. CV CỦA CẢ ĐỢT (PDF, DOCX)                                          │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │ 📄 Kéo thả nhiều file cùng lúc                                   │  │
│  │    11 file · ghép sẵn 10/12 dòng theo cột file_cv                │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│                                                                        │
│  🔒 CV được che thông tin cá nhân trước khi xử lý và bị xoá sau khi    │
│     tạo hồ sơ. Vị trí, phòng ban, ngày bắt đầu chỉ lấy từ Excel.      │
│                                              [Huỷ] [Bắt đầu xử lý]    │
└────────────────────────────────────────────────────────────────────────┘
```

Excel sai mẫu (thiếu cột, sai định dạng ngày) báo lỗi **ngay khi thả file**, chỉ rõ
dòng và cột — không đợi xử lý xong mới báo.

### 4.8 `/hr/intake/[id]` — bảng duyệt lô và lộ trình riêng

```
┌────────────────────────────────────────────────────────────────────────┐
│ ← Đợt T10 · 12 người · đã xử lý 12/12           [Tạo 9 người đã đủ]    │
├────────────────────────────────────────────────────────────────────────┤
│ [Tất cả 12] [Sẵn sàng 9] [Cần xử lý 3]                                 │
│                                                                        │
│    Họ tên           Vị trí · Khoa     Bắt đầu  Lộ trình                │
│ ✅ Nguyễn Văn Nam   Điều dưỡng · Nội  01/10    17 mục · 5/5 yêu cầu ✓  │
│ ✅ Lê Thị Hoa       Điều dưỡng · Nội  01/10    14 mục · 5/5 yêu cầu ✓  │
│ 🟡 Trần Văn Bình    Bác sĩ · Ngoại    01/10    16 mục · 4/4 yêu cầu ✓  │
│                                     ⚠ dùng bộ yêu cầu chung Khoa Ngoại │
│ 🟡 Vũ An            Điều dưỡng · Nội  01/10    5 mục · chỉ yêu cầu BB  │
│                                     ⚠ agent lỗi — chưa cá nhân hoá     │
│ 🔴 Phạm Thu         —                 —        CV không có dòng Excel  │
│ 🔴 Đỗ Minh          KTV · CĐHA        03/10    CV có đoạn giống chỉ thị│
│                                                [Xem đoạn] [Xác nhận]   │
└────────────────────────────────────────────────────────────────────────┘
```

Mở một dòng:

```
┌────────────────────────────────────────────────────────────────────────┐
│ Nguyễn Văn Nam · Điều dưỡng · Khoa Nội · Bắt đầu 01/10/2026            │
│ Nguồn: dòng 3 Excel · CV nam_nguyen.pdf (ghép theo file_cv)            │
├────────────────────────────────────────────────────────────────────────┤
│ YÊU CẦU BẮT BUỘC — bộ "Điều dưỡng · Khoa Nội" v2          5/5 đã phủ   │
│  🔒 Khám sức khoẻ đầu vào      ← mục #1                                │
│  🔒 Kiểm soát nhiễm khuẩn      ← mục #6 · không thay bằng chứng chỉ    │
│  🔒 An toàn người bệnh         ← mục #7                                │
│  🔒 PCCC                       ← mục #3 · ↻ nộp bản gốc chứng chỉ      │
│  🔒 Sơ cấp cứu                 ← mục #9 · ⊕ chèn bù (agent bỏ sót)     │
│                                                                        │
│ LỘ TRÌNH RIÊNG — 17 mục do agent sinh                                  │
│  TRƯỚC NGÀY 1                                                          │
│  #1 🔒 Khám sức khoẻ đầu vào                    hạn -3 · HR            │
│  #2    Đọc trước quy trình tiếp nhận Khoa Nội   không bắt buộc         │
│        Chưa làm Khoa Nội · «3 năm điều dưỡng khoa Ngoại, BV Đa khoa Y» │
│  #3 🔒 Nộp bản gốc chứng chỉ: PCCC              xác minh: HR           │
│        «Chứng chỉ PCCC, Cảnh sát PCCC TP.HCM, cấp 03/2025»             │
│  TUẦN 1                                                                │
│  #4    Kèm cặp thực hành tại Khoa Nội với mentor  không bắt buộc       │
│  #5    Làm quen HIS: tiếp nhận, y lệnh           không bắt buộc        │
│        CV không nêu kinh nghiệm dùng HIS/EMR                           │
│  ...                                                                   │
│                                                                        │
│  ⊘ 1 mục bị loại: câu trích không có trong CV                [Xem]     │
│                                                                        │
│    [+ Thêm mục]  [Sinh lại]  [Chỉ giữ yêu cầu bắt buộc]                │
└────────────────────────────────────────────────────────────────────────┘
```

Quy tắc hiển thị:

- **Khối yêu cầu bắt buộc đứng đầu**, mỗi yêu cầu chỉ rõ mục nào phủ nó. HR nhìn một
  khối là biết lộ trình có hợp lệ không, trước khi đọc 17 mục bên dưới.
- Mục phủ yêu cầu mang 🔒: HR sửa được hạn và mô tả, **không xoá được** — ngoại lệ đi
  luồng `request_exception`. Mục agent tự thêm không có 🔒, HR sửa/xoá tự do, và có
  thể nâng thành bắt buộc.
- Mỗi mục có lý do; lý do dựa vào CV thì kèm câu trích nguyên văn («…»).
- Mục chèn bù (⊕) và mục bị loại (⊘) luôn hiện. Giấu đi thì HR không biết agent đã bỏ
  sót hay đã thử gì.
- "Chỉ giữ yêu cầu bắt buộc" bỏ mọi mục agent tự thêm — đường lùi khi HR không tin kết
  quả. "Sinh lại" gọi agent lần nữa cho riêng dòng này.

## 5. Trạng thái giao diện

Mỗi màn hình phải thiết kế đủ 5 trạng thái, không chỉ trạng thái đẹp:

| Trạng thái | Xử lý |
|---|---|
| Loading | Skeleton, không spinner toàn trang. Chat stream từng token. |
| Rỗng | Câu có ích, không phải "Không có dữ liệu". VD: "Hôm nay bạn không có mốc nào. Việc tiếp theo: Đào tạo an toàn người bệnh, 25/09." |
| Lỗi | Nói rõ chuyện gì và làm gì tiếp. Có nút thử lại và số HR. Không hiện stack trace. |
| Đang cập nhật (`stale`) | Nền vàng, nêu chủ đề nào đang cập nhật, kèm người liên hệ thay thế. |
| Chờ duyệt | Hiện rõ đang chờ ai, từ lúc nào, SLA còn bao lâu. |
| Đang xử lý (nhập lô) | Từng dòng có trạng thái riêng: đang đọc CV → đang lập lộ trình → sẵn sàng / cần xử lý. Dòng xong hiện ngay. |

## 6. Microcopy — các câu cố định

| Tình huống | Câu |
|---|---|
| Chào mừng lần đầu | "Mình trả lời dựa trên tài liệu cập nhật đến {ngày}. Nếu HR hoặc quản lý trực tiếp thông báo khác, hãy theo họ và báo lại cho mình nhé." |
| Không có thông tin | "Mình chưa có thông tin này trong tài liệu. Mình chuyển câu hỏi cho chị {HR} nhé — chị thường trả lời trong khoảng 2 giờ." |
| Chủ đề đang cập nhật | "{Chủ đề} vừa có điều chỉnh và đang được cập nhật. Bạn chờ vài phút, hoặc liên hệ {tên} theo số {sđt} để có thông tin chính xác nhất." |
| Câu hỏi nhạy cảm | "Theo {tài liệu} ngày {ngày}: «{trích nguyên văn}». Đây là vấn đề có ảnh hưởng đến quyền lợi, bạn nên xác nhận lại với {HR} trước khi làm theo." |
| Xác nhận hành động | "Bạn muốn mình **tạo yêu cầu thật** gửi IT, hay chỉ **hướng dẫn cách tự làm**?" |
| Nhân viên báo lệch | "Cảm ơn bạn. Thông tin từ quản lý được ưu tiên hơn tài liệu của mình. Mình đã gửi xác nhận cho {người phụ trách} và sẽ báo lại bạn." |
| Tool thất bại | "Mình chưa tạo được yêu cầu (hệ thống task đang lỗi). Mình sẽ thử lại sau 5 phút và báo bạn. Cần gấp thì gọi IT ext. 123." |
| Phát hiện PII | "Mình đã ẩn thông tin này khỏi cuộc trò chuyện. Giấy tờ cá nhân bạn nộp ở mục Hồ sơ nhé — ở đó dữ liệu được mã hoá." |
| HR — lộ trình không cá nhân hoá được | "Chưa lập được lộ trình riêng cho {tên}. Lộ trình hiện chỉ gồm {n} yêu cầu bắt buộc của vị trí; bạn có thể bấm Sinh lại hoặc vẫn tạo hồ sơ." |
| HR — agent bỏ sót yêu cầu | "Lộ trình agent lập cho {tên} thiếu yêu cầu {yêu cầu}. Hệ thống đã tự thêm mục chuẩn." |
| HR — CV có đoạn giống chỉ thị | "CV của {tên} có đoạn văn giống lệnh gửi cho hệ thống. Đoạn này đã bị bỏ qua và không ảnh hưởng tới hồ sơ. Kiểm tra trước khi tạo." |
| Ngoài phạm vi | "Cái này ngoài phần mình hỗ trợ. Quay lại chuyện onboarding nhé — bạn có thắc mắc gì về việc hôm nay không?" |

## 7. Ghi chú thiết kế

- **Ngôn ngữ**: xưng "mình" với nhân viên mới (thân, không bề trên), xưng "hệ thống"
  ở màn hình HR (rõ ràng, không đùa).
- **Điện thoại là thiết bị chính** của nhân viên trong tuần đầu. `/me/*` phải dùng
  được bằng một tay. Nút gọi điện đặt to, đặt gần.
- **Không dùng màu đỏ cho mọi cảnh báo**: đỏ = quá hạn / bắt buộc; vàng = đang cập
  nhật / cần chú ý; xám = đang chờ người khác. Ba màu, đúng ba nghĩa.
- **Mỗi câu trả lời chính sách phải thấy nguồn mà không cần bấm**. Tên tài liệu và
  ngày hiệu lực hiển thị sẵn; chỉ đoạn trích mới giấu sau nút.
- **Đa ngôn ngữ (P2)**: người nước ngoài và người lớn tuổi ít quen công nghệ cần câu
  trả lời ngắn hơn và lối thoát gặp người thật hiển thị rõ ở mọi màn hình.
