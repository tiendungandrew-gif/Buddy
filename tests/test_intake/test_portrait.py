"""CV portrait extraction and intake photo flags."""

import io
import zipfile
from uuid import uuid4

import pytest
from PIL import Image

from backend.api.controllers import employee as employee_controller
from backend.api.controllers import intake as controller
from backend.domain import IntakeFlag
from backend.exceptions import InvalidInputError
from backend.models.auth import AuthenticatedUser, EvidenceSubmission
from backend.services.intake.portraits import _extract, from_cv

from .builders import docx, roster_row, xlsx
from .fake_store import FakeStore
from .test_controller import HR, DummySession


def image_bytes(width: int, height: int) -> bytes:
    output = io.BytesIO()
    Image.new("RGB", (width, height), "#aabbcc").save(output, format="JPEG")
    return output.getvalue()


def cv_with_images(*images: bytes) -> bytes:
    source = docx("Nguyễn Văn Nam", "Điều dưỡng khoa Nội từ năm 2020 đến năm 2025 tại bệnh viện ABC.")
    output = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(source)) as original, zipfile.ZipFile(output, "w") as archive:
        for name in original.namelist():
            archive.writestr(name, original.read(name))
        for index, data in enumerate(images):
            archive.writestr(f"word/media/image{index}.jpg", data)
    return output.getvalue()


def test_unrelated_artwork_is_not_a_portrait():
    photo = image_bytes(360, 480)
    assert from_cv("nam.docx", cv_with_images(photo)) is None
    output = io.BytesIO()
    Image.new("RGB", (360, 480), "#aabbcc").save(output, format="PDF")
    assert from_cv("nam.pdf", output.getvalue()) is None


@pytest.fixture
def detected_face(monkeypatch):
    import cv2
    import numpy as np

    class Detector:
        def detectMultiScale(self, *args, **kwargs):  # noqa: N802 - OpenCV API name
            return np.array([[100, 100, 100, 100]])

    monkeypatch.setattr(cv2, "CascadeClassifier", lambda *_: Detector())


def test_extracts_detected_face_from_docx_and_scan(detected_face):
    photo = image_bytes(360, 480)
    assert _extract("nam.docx", cv_with_images(photo)).startswith(b"\xff\xd8")
    output = io.BytesIO()
    Image.new("RGB", (360, 480), "#aabbcc").save(output, format="PDF")
    assert _extract("nam.pdf", output.getvalue()).startswith(b"\xff\xd8")


def test_multiple_faces_are_ambiguous(monkeypatch):
    import cv2
    import numpy as np

    class Detector:
        def detectMultiScale(self, *args, **kwargs):  # noqa: N802 - OpenCV API name
            return np.array([[20, 20, 80, 80], [180, 20, 80, 80]])

    monkeypatch.setattr(cv2, "CascadeClassifier", lambda *_: Detector())
    with pytest.raises(ValueError, match="multiple faces"):
        _extract("nam.docx", cv_with_images(image_bytes(360, 480)))


@pytest.mark.asyncio
async def test_batch_flags_photo_from_cv_and_missing_photo(monkeypatch, detected_face):
    monkeypatch.setattr(controller, "from_cv", _extract)
    store = FakeStore().install(monkeypatch)
    rows = [roster_row(**{"File CV": "nam.docx"}), roster_row(**{
        "Họ tên": "Lê Thị Hoa", "Email cá nhân": "hoa@gmail.com", "SĐT": "0902000000", "File CV": None,
    })]
    batch = await controller.create_batch(
        DummySession(), HR,
        roster=controller.UploadedFile("ds.xlsx", xlsx(rows)),
        cvs=[controller.UploadedFile("nam.docx", cv_with_images(image_bytes(360, 480)))],
    )
    nam, hoa = store.rows(batch)
    assert IntakeFlag.HAS_PHOTO in nam["flags"] and IntakeFlag.NO_PHOTO not in nam["flags"]
    assert nam["photo_source"] == "cv" and nam["photo"].startswith(b"\xff\xd8")
    assert IntakeFlag.NO_PHOTO in hoa["flags"] and IntakeFlag.HAS_PHOTO not in hoa["flags"]


@pytest.mark.asyncio
async def test_photo_task_cannot_be_closed_with_generic_evidence(monkeypatch):
    async def task(*_):
        return {"action_type": "upload", "rationale": {"portrait_upload": True}}

    monkeypatch.setattr(employee_controller, "get_checklist_item", task)
    user = AuthenticatedUser(user_id=uuid4(), employee_id=uuid4(), role="employee", email="new@example.test")
    with pytest.raises(InvalidInputError, match="biểu mẫu"):
        await employee_controller.submit_evidence(None, user, uuid4(), EvidenceSubmission(note="đã xong", files=[]))
