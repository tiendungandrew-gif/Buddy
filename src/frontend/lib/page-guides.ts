export type TourStep = {
  target: string;
  title: string;
  description: string;
  action?: "click";
};

export type PageGuide = {
  title: string;
  steps: readonly [string, ...string[]];
  tour?: readonly TourStep[];
};

const pageGuides: Record<string, PageGuide> = {
  "/me": {
    title: "Hôm nay",
    tour: [
      { target: '[data-tour="summary"] > :first-child', title: "Theo dõi tiến độ của bạn", description: "Thẻ này cho biết phần trăm lộ trình đã hoàn thành. Các thẻ bên cạnh cho biết ngày trong hành trình, số việc đã xong và số việc đang chờ xác nhận." },
      { target: '[data-tour="journey"] li:nth-child(3) > details > summary', title: "Thử mở một chặng", description: "Mỗi chặng có các công việc và hướng dẫn riêng. Hãy bấm vào chặng đang nhấp nháy để mở danh sách công việc.", action: "click" },
      { target: '[data-tour="journey"] > li:nth-child(3) .timeline-tasks', title: "Công việc của chặng vừa mở", description: "Đây là danh sách việc cần làm trong chặng. Mỗi dòng cho biết tên việc, hạn và trạng thái. Bấm tên việc để mở hướng dẫn, hoặc chọn “Tiếp theo” để tiếp tục tour." },
      { target: '[data-tour="buddy"]', title: "Hỏi Buddy khi cần hỗ trợ", description: "Nút này mở cửa sổ chat ngay trên trang. Bạn có thể hỏi về onboarding hoặc tìm người phụ trách. Chọn “Tiếp theo” để xem nơi bắt đầu công việc." },
      { target: '[data-tour="next-task"]', title: "Bắt đầu công việc tiếp theo", description: "Buddy chọn công việc cần ưu tiên cho bạn. Hãy bấm nút được đánh dấu để mở hướng dẫn từng bước; tour sẽ kết thúc và công việc được mở thật.", action: "click" },
    ],
    steps: [
      "Chọn “Xem hướng dẫn việc tiếp theo” để mở công việc Buddy đang gợi ý cho bạn.",
      "Chọn một chặng trong lộ trình để xem các việc cần làm. Bấm tên công việc để mở hướng dẫn từng bước.",
      "Xem lịch hôm nay và tiến độ. Các việc chờ IT hoặc người duyệt cần bộ phận phụ trách xác nhận; bạn có thể tiếp tục các việc khác.",
    ],
  },
  "/me/checklist": {
    title: "Lịch công việc",
    steps: [
      "Chọn ngày trên lịch nhỏ hoặc dùng mũi tên để đổi tuần/ngày. Chọn “Hôm nay” để trở lại ngày hiện tại.",
      "Đổi dạng lịch giữa “Tuần” và “Ngày”. Bật hoặc tắt bộ lọc “Cần thực hiện”, “Chờ xác nhận”, “Đã hoàn thành” để tìm việc cần xem.",
      "Bấm một công việc để xem nhanh, rồi chọn “Mở công việc” để thực hiện theo từng bước.",
    ],
  },
  "/me/checklist/[id]": {
    title: "Thực hiện công việc",
    steps: [
      "Đọc hướng dẫn của bước hiện tại, địa điểm, hạn và người phụ trách. Nguồn hướng dẫn nằm trong phần “Buddy hướng dẫn bạn”.",
      "Thực hiện yêu cầu rồi tích ô xác nhận và chọn “Tiếp tục”. Dùng “Quay lại” khi cần xem bước trước.",
      "Ở bước cuối, chọn “Xác nhận hoàn thành” nếu công việc cho phép tự xác nhận. Việc cần người duyệt giữ trạng thái chờ; khi đã hoàn thành, chọn “Xem việc tiếp theo”.",
    ],
  },
  "/me/contacts": {
    title: "Người liên hệ",
    steps: [
      "Tìm HR khi cần hỗ trợ hồ sơ, thủ tục và chính sách nhân sự.",
      "Tìm mentor của khoa khi cần hỏi về công việc, lịch ca hoặc quy trình chuyên môn; tìm IT khi cần tài khoản, quyền truy cập và thiết bị.",
      "Xem địa điểm, số nội bộ và email trên thẻ liên hệ. Xác nhận với HR nếu thông tin liên hệ cần cập nhật.",
    ],
  },
  "/me/profile": {
    title: "Hồ sơ của tôi",
    steps: [
      "Kiểm tra họ tên, vị trí, khoa và ngày bắt đầu để biết hồ sơ đang được dùng cho lộ trình của bạn.",
      "Xem quản lý trực tiếp và HR phụ trách. Nếu thông tin cần sửa, chọn “Nhờ HR cập nhật thông tin” để mở người liên hệ.",
      "Làm thủ tục giấy tờ cá nhân qua kênh bảo mật của HR. Trang này không nhận CCCD, giấy tờ y tế hoặc tài khoản ngân hàng.",
    ],
  },
  "/me/procedures": {
    title: "Thủ tục onboarding",
    steps: [
      "Xem mục “Yêu cầu tài khoản” để kiểm tra hệ thống, phạm vi quyền và các yêu cầu đang chờ IT duyệt.",
      "Mở công việc cấp quyền trong lộ trình, điền hệ thống, phạm vi quyền và lý do rồi gửi phiếu cho HR duyệt.",
      "Theo dõi trạng thái phiếu tại đây. HR xác nhận sau khi IT cấp quyền ngoài hệ thống; Buddy không tự cấp tài khoản.",
    ],
  },
  "/hr": {
    title: "Tổng quan onboarding",
    tour: [
      { target: '.metrics-grid > :first-child', title: "Nắm tình hình onboarding", description: "Các chỉ số cho biết số nhân viên đang onboarding, tiến độ trung bình và những trường hợp cần hỗ trợ hoặc phê duyệt." },
      { target: '.employee-panel .tabs button:nth-child(2)', title: "Lọc người cần hỗ trợ", description: "Hãy bấm “Cần chú ý” để danh sách chỉ còn những nhân viên có công việc quá hạn.", action: "click" },
      { target: '[data-tour="attention"]', title: "Ưu tiên việc cần bạn xử lý", description: "Bấm chuông thông báo để xem yêu cầu chờ duyệt, công việc quá hạn và câu hỏi cần HR xác nhận. Chọn một mục để mở nơi xử lý." },
      { target: '[data-tour="intake"]', title: "Nhập đợt tuyển mới", description: "Nút này mở nơi tải danh sách Excel và CV để lập lộ trình riêng. Hãy bấm vào đây để mở trang nhập đợt tuyển; chưa có dữ liệu nào được gửi ở bước này.", action: "click" },
    ],
    steps: [
      "Xem các chỉ số và bấm chuông thông báo để chọn việc cần ưu tiên: quyền truy cập, công việc quá hạn hoặc câu hỏi cần HR xác nhận.",
      "Chọn nhân viên trong danh sách để xem hồ sơ và tiến độ. Dùng tìm kiếm hoặc bộ lọc trạng thái để thu hẹp danh sách.",
      "Chọn “Nhập đợt tuyển” khi cần đưa danh sách mới vào hệ thống. Các chỉ số đầu trang giúp theo dõi tiến độ và trường hợp cần hỗ trợ.",
    ],
  },
  "/hr/employees": {
    title: "Nhân viên",
    steps: [
      "Nhập tên nhân viên vào ô tìm kiếm hoặc chọn phòng ban để lọc danh sách.",
      "Chọn “Cần chú ý” để xem người cần hỗ trợ, hoặc “Hoàn thành” để xem người đã hoàn tất lộ trình.",
      "Bấm tên nhân viên hoặc nút xem hồ sơ để mở thông tin, các chặng và công việc của người đó.",
    ],
  },
  "/hr/employees/[id]": {
    title: "Hồ sơ nhân viên",
    steps: [
      "Kiểm tra thông tin nhân viên và tiến độ onboarding ở đầu trang.",
      "Xem công việc theo từng chặng, hạn và trạng thái để biết mục nào đã xong, quá hạn hoặc đang chờ xác nhận.",
      "Xác nhận hoặc yêu cầu bổ sung cho từng việc cần người duyệt; khi mọi việc đã đóng, ghi nhận hoàn tất onboarding. Hộp thư và hàng đợi phê duyệt nằm ở menu HR.",
    ],
  },
  "/hr/approvals": {
    title: "Phê duyệt",
    steps: [
      "Lọc yêu cầu chờ duyệt hoặc quá SLA. Kiểm tra nhân viên, hệ thống và phạm vi quyền trên từng yêu cầu.",
      "Chọn phê duyệt hoặc từ chối, nhập lý do quyết định rồi xác nhận trong cửa sổ mở ra.",
      "Quyết định được lưu vào phiếu và cập nhật công việc liên quan. Việc cấp quyền trong HIS/EMR vẫn do IT thực hiện bên ngoài Buddy.",
    ],
  },
  "/hr/inbox": {
    title: "Hộp thư hỗ trợ",
    steps: [
      "Đọc câu hỏi nhân viên đã chủ động chuyển HR và lý do Buddy cần người thật xác nhận.",
      "Nhập phản hồi rõ ràng, kèm bước tiếp theo cho nhân viên, vào ô trả lời.",
      "Chọn “Gửi phản hồi”. Nhân viên có thể xem câu trả lời trong mục trao đổi với HR trên trang chat.",
    ],
  },
  "/hr/knowledge": {
    title: "Kho tri thức",
    steps: [
      "Tìm tài liệu theo tên hoặc chủ đề. Bấm tên tài liệu để xem phiên bản, ngày hiệu lực và trạng thái.",
      "Chọn “Thêm tài liệu”, điền thông tin và chọn tệp. Tệp gốc được lưu ở trạng thái chờ duyệt.",
      "Chọn “Xem đợt cập nhật” để theo dõi các tài liệu cần được đối soát cùng nhau trước khi phát hành.",
    ],
  },
  "/hr/knowledge/changesets/[id]": {
    title: "Đợt cập nhật tài liệu",
    steps: [
      "Xem danh sách tài liệu trong đợt và trạng thái xử lý của từng tài liệu.",
      "Đọc tệp gốc, phạm vi áp dụng, ngày hiệu lực và các tài liệu trong cùng đợt.",
      "Chọn “Phát hành cả đợt” sau khi xác minh nguồn. Tài liệu đã phát hành được dùng để trả lời chat và rút trích bộ yêu cầu.",
    ],
  },
  "/hr/requirements": {
    title: "Bộ yêu cầu bắt buộc",
    steps: [
      "Nhập tên và phạm vi vị trí, phòng ban, loại hợp đồng rồi chọn “Rút trích đề xuất”. Chỉ tài liệu đã phát hành mới được đọc.",
      "Đọc từng yêu cầu cùng câu trích nguồn; bỏ chọn mục không phù hợp trước khi duyệt.",
      "Chọn “Duyệt và nạp” để tạo bộ yêu cầu dùng cho các đợt tuyển mới trong phạm vi đã chọn.",
    ],
  },
  "/hr/notices/new": {
    title: "Tạo thông báo",
    steps: [
      "Nhập tiêu đề và nội dung, nêu rõ điều gì thay đổi và nhân viên cần làm gì. Kiểm tra thẻ xem trước bên cạnh.",
      "Chọn mức ưu tiên, phạm vi áp dụng, ngày hiệu lực và người xác nhận thẩm quyền. Ngày kết thúc phải bằng hoặc sau ngày bắt đầu.",
      "Chọn “Gửi thông báo”. Thông báo được lưu và hiển thị cho nhân viên đúng phạm vi, thời hạn áp dụng.",
    ],
  },
  "/hr/readiness": {
    title: "Kiểm tra sẵn sàng",
    steps: [
      "Chọn ngày bắt đầu để xem nhân viên và số công việc còn mở trong ngày đó.",
      "Mở hồ sơ của người cần chú ý để xử lý công việc, minh chứng hoặc phê duyệt còn chờ.",
      "Kiểm tra số tài liệu còn ở bản nháp; mở kho tri thức để xác minh và phát hành cả đợt.",
    ],
  },
  "/hr/intake": {
    title: "Nhập đợt tuyển",
    steps: [
      "Chọn “Tải mẫu Excel”, điền danh sách trúng tuyển theo mẫu rồi chọn tệp .xlsx ở mục bắt buộc.",
      "Chọn CV dạng PDF hoặc DOCX nếu có. Vị trí, phòng ban và ngày bắt đầu lấy từ Excel; CV giúp đề xuất lộ trình riêng.",
      "Chọn “Bắt đầu xử lý” để gửi đợt tuyển và mở trang duyệt. Nếu phiên hết hạn, đăng nhập lại bằng tài khoản HR trước khi thử lại.",
    ],
  },
  "/hr/intake/[id]": {
    title: "Duyệt đợt tuyển",
    steps: [
      "Lọc các dòng cần xử lý, mở từng người và kiểm tra thông tin từ danh sách trúng tuyển cùng kết quả ghép CV.",
      "Sửa thông tin thiếu hoặc lộ trình đề xuất rồi lưu thay đổi. Các mục yêu cầu bắt buộc cần được giữ; bạn có thể chỉ giữ yêu cầu bắt buộc nếu cần.",
      "Duyệt các dòng hợp lệ trước khi tạo hồ sơ và lộ trình. Kiểm tra kết quả tạo; các dòng chưa đủ thông tin cần xử lý tiếp.",
    ],
  },
};

export function getPageGuide(pathname: string): PageGuide | undefined {
  const path = pathname.replace(/\/+$/, "") || "/";
  if (pageGuides[path]) return pageGuides[path];
  const segments = path.split("/");
  return Object.entries(pageGuides).find(([pattern]) => {
    const parts = pattern.split("/");
    return parts.length === segments.length && parts.every((part, index) =>
      part === "[id]" ? Boolean(segments[index]) : part === segments[index],
    );
  })?.[1];
}

type Rectangle = { top: number; left: number; width: number; height: number };

export function positionTour({ target, viewport, panel }: {
  target: Rectangle;
  viewport: { width: number; height: number };
  panel: { width: number; height: number };
}) {
  const margin = 8;
  const gap = 52;
  const left = Math.max(margin, target.left - 6);
  const top = Math.max(margin, target.top - 6);
  const right = Math.min(viewport.width - margin, target.left + target.width + 6);
  const bottom = Math.min(viewport.height - margin, target.top + target.height + 6);
  const panelTop = bottom + gap + panel.height <= viewport.height - margin
    ? bottom + gap
    : top - gap - panel.height >= margin
      ? top - gap - panel.height
      : Math.max(margin, viewport.height - panel.height - margin);
  return {
    spotlight: { left, top, width: Math.max(0, right - left), height: Math.max(0, bottom - top) },
    panel: { left: Math.max(margin, Math.min(left, viewport.width - panel.width - margin)), top: panelTop },
  };
}
