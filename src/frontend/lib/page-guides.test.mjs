import assert from "node:assert/strict";
import { getPageGuide, positionTour } from "./page-guides.ts";

assert.equal(getPageGuide("/me/checklist").title, "Lịch công việc");
assert.equal(getPageGuide("/me/checklist/his").title, "Thực hiện công việc");
assert.equal(getPageGuide("/hr/intake").title, "Nhập đợt tuyển");
assert.equal(getPageGuide("/hr/intake/batch-1").title, "Duyệt đợt tuyển");
assert.equal(getPageGuide("/hr/employees/nam").title, "Hồ sơ nhân viên");
assert.equal(getPageGuide("/hr/knowledge/changesets/26-09").title, "Đợt cập nhật tài liệu");
assert.equal(getPageGuide("/me/checklist/"), getPageGuide("/me/checklist"));
for (const path of ["/", "/login", "/me/chat", "/me/checklist-extra", "/me/checklist/his/extra", "/hr/intake//extra"]) {
  assert.equal(getPageGuide(path), undefined, path);
}
for (const path of ["/me", "/me/checklist", "/me/contacts", "/me/profile", "/me/procedures", "/hr", "/hr/employees", "/hr/approvals", "/hr/inbox", "/hr/knowledge", "/hr/notices/new", "/hr/readiness", "/hr/intake"]) {
  const guide = getPageGuide(path);
  assert.ok(guide?.steps.length && guide.steps.every((step) => step.trim()), path);
}
for (const path of ["/me", "/hr"]) {
  const tour = getPageGuide(path).tour;
  assert.ok(tour.length > 1 && tour.some((step) => step.action === "click"), path);
  assert.ok(tour.every((step) => step.target && step.title && step.description), path);
}
assert.equal(getPageGuide("/me/checklist").tour, undefined);
const below = positionTour({ target: { left: 100, top: 80, width: 200, height: 80 }, viewport: { width: 1200, height: 800 }, panel: { width: 360, height: 250 } });
assert.ok(below.panel.top >= below.spotlight.top + below.spotlight.height);
const above = positionTour({ target: { left: 900, top: 600, width: 250, height: 50 }, viewport: { width: 1200, height: 800 }, panel: { width: 360, height: 250 } });
assert.ok(above.panel.top + 250 < above.spotlight.top);
for (const width of [320, 390]) {
  const layout = positionTour({ target: { left: 16, top: 250, width: width - 32, height: 100 }, viewport: { width, height: 740 }, panel: { width: width - 32, height: 290 } });
  assert.ok(layout.panel.left >= 8 && layout.panel.left + width - 32 <= width - 8);
  assert.ok(layout.panel.top >= 8 && layout.panel.top + 290 <= 732);
}
console.log("Page guide checks passed: routes, interactive steps and desktop/mobile positioning");
