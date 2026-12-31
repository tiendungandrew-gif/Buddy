"""Database — một Postgres cho dữ liệu nghiệp vụ, vector và checkpoint."""


class DatabaseSection:
    database_url: str = "postgresql://p145:p145@localhost:5433/p145"

    @property
    def sqlalchemy_url(self) -> str:
        """Render/psql cho URL trần; SQLAlchemy cần tên driver."""
        return self.database_url.replace("postgresql://", "postgresql+psycopg://", 1)
