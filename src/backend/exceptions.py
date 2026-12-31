"""Transport-agnostic domain errors.

Controllers raise these; `api.errors` is the only place that turns them into
HTTP responses. Keeping them free of FastAPI lets controllers be tested, and
reused from a CLI or worker, without an HTTP layer.
"""


class DomainError(Exception):
    status_code = 400
    message = "Yêu cầu không thể xử lý"

    def __init__(self, message: str | None = None):
        self.message = message or type(self).message
        super().__init__(self.message)


class BadRequestError(DomainError):
    status_code = 400
    message = "Yêu cầu không hợp lệ"


class UnauthenticatedError(DomainError):
    status_code = 401
    message = "Phiên đăng nhập không hợp lệ hoặc đã hết hạn"


class ForbiddenError(DomainError):
    status_code = 403
    message = "Bạn không có quyền truy cập"


class NotFoundError(DomainError):
    status_code = 404
    message = "Không tìm thấy dữ liệu"


class ConflictError(DomainError):
    status_code = 409
    message = "Trạng thái hiện tại không cho phép thao tác này"


class InvalidInputError(DomainError):
    status_code = 422
    message = "Dữ liệu gửi lên không hợp lệ"


class UpstreamUnavailableError(DomainError):
    """Một dịch vụ bên ngoài (embedding, LLM) từ chối hoặc không trả lời. Lỗi cấu hình/vận hành,
    không phải lỗi dữ liệu người dùng gửi lên — nên nói rõ để người vận hành biết sửa ở đâu."""

    status_code = 503
    message = "Dịch vụ bên ngoài đang không phản hồi"
