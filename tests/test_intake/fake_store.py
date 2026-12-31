"""In-memory stand-in for the intake and employees repositories, for controller tests.

It mirrors the rules the real SQL enforces (checked against Postgres separately): atomic
claim, created/rejected rows are final, CV text purged on creation.
"""

from copy import deepcopy
from uuid import UUID, uuid4

from backend.domain import IntakeFlag
from backend.exceptions import ConflictError, NotFoundError
from backend.repositories.intake import CommitResult

SET_NOI = UUID("5eed0000-0000-0000-0000-0000000000b1")
SET_NGOAI = UUID("5eed0000-0000-0000-0000-0000000000b2")
MANAGER = UUID("5eed0000-0000-0000-0000-000000000002")

REQUIREMENTS = {
    SET_NOI: [
        {
            "key": "health-check",
            "title": "Khám sức khoẻ đầu vào",
            "description": "Nộp giấy khám",
            "phase": "preboarding",
            "offset_days": -3,
            "verify_by": "approver",
            "weight": 2,
            "owner_role": "hr",
            "accepts_prior_cert": False,
            "topic_key": None,
            "sort_order": 10,
            "source_document_id": "BX-START",
            "source_document_title": "Tiếp nhận ngày đầu",
            "source_quote": "Nhân viên mới nộp giấy khám sức khoẻ trước ngày bắt đầu.",
        },
        {
            "key": "fire-safety",
            "title": "Huấn luyện PCCC",
            "description": None,
            "phase": "week1",
            "offset_days": 10,
            "verify_by": "system",
            "weight": 1,
            "owner_role": "hr",
            "accepts_prior_cert": True,
            "topic_key": None,
            "sort_order": 20,
            "source_document_id": None,
            "source_document_title": None,
            "source_quote": None,
        },
    ],
    SET_NGOAI: [
        {
            "key": "health-check",
            "title": "Khám sức khoẻ đầu vào",
            "description": None,
            "phase": "preboarding",
            "offset_days": -3,
            "verify_by": "approver",
            "weight": 2,
            "owner_role": "hr",
            "accepts_prior_cert": False,
            "topic_key": None,
            "sort_order": 10,
            "source_document_id": None,
            "source_document_title": None,
            "source_quote": None,
        },
    ],
}


class FakeStore:
    def __init__(self):
        self.batches: dict[UUID, dict] = {}
        self.items: dict[UUID, dict] = {}
        self.employees: list[dict] = []
        self.logins: set[str] = set()
        self.staff = {"sim-manager-noi@bx.example": MANAGER}

    def install(self, monkeypatch):
        from backend.repositories import employees as employees_repo
        from backend.repositories import intake as intake_repo

        for name in (
            "purge_expired",
            "known_emails",
            "create_batch",
            "get_batch",
            "get_item",
            "pending_item_ids",
            "claim",
            "save_plan",
            "release_stuck",
            "update_item",
            "refresh_batch_status",
            "commit_item",
        ):
            monkeypatch.setattr(intake_repo, name, getattr(self, name))
        for name in ("best_matching_requirement_set", "matching_requirements", "requirement_set_names"):
            monkeypatch.setattr(employees_repo, name, getattr(self, name))
        return self

    # ---- employees repo ----
    async def best_matching_requirement_set(self, session, *, position, department, contract_type):
        if position.lower() == "điều dưỡng" and department == "Khoa Nội":
            return {"id": SET_NOI, "position_specific": True, "department_specific": True}
        if department == "Khoa Ngoại":
            return {"id": SET_NGOAI, "position_specific": False, "department_specific": True}
        return None

    async def matching_requirements(self, session, set_id, *, position, department, contract_type):
        return deepcopy(REQUIREMENTS[set_id])

    async def requirement_set_names(self, session, set_ids):
        return {SET_NOI: "Điều dưỡng · Khoa Nội v1", SET_NGOAI: "Mặc định Khoa Ngoại v1"}

    # ---- intake repo ----
    async def purge_expired(self, session):
        pass

    async def known_emails(self, session, emails):
        wanted = {e.lower() for e in emails if e}
        return self.logins & wanted, {e: i for e, i in self.staff.items() if e in wanted}

    async def create_batch(self, session, *, actor_user_id, roster_file, items):
        batch_id = uuid4()
        self.batches[batch_id] = {
            "id": batch_id,
            "roster_file": roster_file,
            "status": "processing",
            "created_at": "2026-09-30T08:00:00+07:00",
            "purge_after": "2026-10-07T08:00:00+07:00",
        }
        for item in items:
            item_id = uuid4()
            self.items[item_id] = {
                "id": item_id,
                "batch_id": batch_id,
                "row_number": None,
                "roster": None,
                "row_errors": {},
                "cv_filename": None,
                "match_method": None,
                "cv_text": None,
                "profile": None,
                "requirement_set_id": None,
                "draft_items": None,
                "rejected_items": [],
                "flags": [],
                "instruction_acknowledged": False,
                "status": "uploaded",
                "created_employee_id": None,
                **deepcopy(item),
            }
        return batch_id

    def rows(self, batch_id):
        return [i for i in self.items.values() if i["batch_id"] == batch_id]

    async def get_batch(self, session, batch_id):
        if batch_id not in self.batches:
            raise NotFoundError("Lô nhập không tồn tại")
        rows = sorted(self.rows(batch_id), key=lambda r: (r["row_number"] is None, r["row_number"] or 0))
        return dict(self.batches[batch_id]), deepcopy(rows)

    async def get_item(self, session, batch_id, item_id):
        item = self.items.get(item_id)
        if item is None or item["batch_id"] != batch_id:
            raise NotFoundError("Dòng không tồn tại trong lô")
        return deepcopy(item)

    async def pending_item_ids(self, session, batch_id):
        return [r["id"] for r in self.rows(batch_id) if r["status"] == "uploaded"]

    async def claim(self, session, item_id):
        item = self.items[item_id]
        if item["status"] != "uploaded":
            return None
        item["status"] = "extracting"
        return deepcopy({k: item[k] for k in ("id", "roster", "cv_text", "requirement_set_id")})

    async def save_plan(self, session, item_id, *, profile, draft_items, rejected, flags):
        item = self.items[item_id]
        if item["status"] == "extracting":
            item.update(
                status="needs_review",
                profile=profile,
                draft_items=deepcopy(draft_items),
                rejected_items=deepcopy(rejected),
                flags=sorted(set(item["flags"]) | set(flags)),
            )

    async def release_stuck(self, session, batch_id):
        stuck = [r for r in self.rows(batch_id) if r["status"] == "extracting"]
        for r in stuck:
            r["status"] = "uploaded"
        return len(stuck)

    async def update_item(self, session, batch_id, item_id, changes):
        item = self.items[item_id]
        if item["status"] in ("created", "rejected"):
            raise ConflictError("Dòng đã được tạo hoặc đã loại, không sửa được nữa")
        item.update(deepcopy(changes))

    async def refresh_batch_status(self, session, batch_id):
        statuses = {r["status"] for r in self.rows(batch_id)}
        self.batches[batch_id]["status"] = (
            "processing"
            if statuses & {"uploaded", "extracting"}
            else "committed"
            if statuses <= {"created", "rejected"}
            else "ready"
        )

    async def commit_item(self, session, *, batch_id, item_id, actor_user_id, password_hash):
        item = self.items[item_id]
        if item["status"] == "created":
            return CommitResult(item_id, item["created_employee_id"], already_created=True)
        if item["status"] != "needs_review" or item["draft_items"] is None:
            raise ConflictError("Dòng chưa sẵn sàng để tạo")
        if IntakeFlag.blocks(item["flags"], instruction_acknowledged=item["instruction_acknowledged"]):
            raise ConflictError("Dòng còn cờ chặn chưa xử lý")
        employee_id = uuid4()
        self.employees.append({"id": employee_id, "roster": item["roster"], "plan": item["draft_items"]})
        item.update(status="created", created_employee_id=employee_id, cv_text=None, profile=None)
        return CommitResult(item_id, employee_id)
