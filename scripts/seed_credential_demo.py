"""Seed credential-workflow accounts for the checked-in certificate test flow. Development only."""

import asyncio
import sys
from pathlib import Path

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from backend.auth import hash_password  # noqa: E402
from backend.config import get_settings  # noqa: E402
from backend.db import Session, engine  # noqa: E402

PASSWORD = "Test1234!"
ACCOUNTS = (
    {
        "staff_id": "c2ed0000-0000-0000-0000-000000000001",
        "user_id": "c2ed0000-0000-0000-0000-000000000101",
        "email": "credential-ncv@bx.example",
        "name": "Nguyễn Công Viên",
        "title": "Bác sĩ",
        "department": "Khoa Nội",
        "role": "employee",
        "employee_id": "c2ed0000-0000-0000-0000-000000000201",
    },
    {
        "staff_id": "c2ed0000-0000-0000-0000-000000000002",
        "user_id": "c2ed0000-0000-0000-0000-000000000102",
        "email": "credential-hr@bx.example",
        "name": "SIM-HR HỒ SƠ",
        "title": "Tiếp nhận hồ sơ",
        "department": "Nhân sự",
        "role": "hr",
        "employee_id": None,
    },
    {
        "staff_id": "c2ed0000-0000-0000-0000-000000000003",
        "user_id": "c2ed0000-0000-0000-0000-000000000103",
        "email": "credential-approver@bx.example",
        "name": "SIM-PHỤ TRÁCH CHUYÊN MÔN",
        "title": "Người phụ trách chuyên môn kỹ thuật",
        "department": "Ban chuyên môn",
        "role": "approver",
        "employee_id": None,
    },
)


async def main() -> None:
    settings = get_settings()
    if settings.app_env == "production":
        raise SystemExit("Từ chối seed tài khoản demo trong APP_ENV=production")
    password_hash = await asyncio.to_thread(hash_password, PASSWORD)
    async with Session() as session:
        for account in ACCOUNTS:
            await session.execute(text("""
                INSERT INTO staff(id,full_name,title,department,email)
                VALUES (CAST(:staff_id AS uuid),:name,:title,:department,:email)
                ON CONFLICT (id) DO UPDATE SET full_name=EXCLUDED.full_name,title=EXCLUDED.title,
                    department=EXCLUDED.department,email=EXCLUDED.email,is_active=true
            """), account)
            await session.execute(text("""
                INSERT INTO users(id,staff_id,email,password_hash,role,is_active)
                VALUES (CAST(:user_id AS uuid),CAST(:staff_id AS uuid),:email,:password_hash,:role,true)
                ON CONFLICT (id) DO UPDATE SET email=EXCLUDED.email,password_hash=EXCLUDED.password_hash,
                    role=EXCLUDED.role,is_active=true
            """), {**account, "password_hash": password_hash})
            if account["employee_id"]:
                await session.execute(text("""
                    INSERT INTO employees(id,staff_id,position,department,branch,contract_type,start_date,status,consent_at)
                    VALUES (CAST(:employee_id AS uuid),CAST(:staff_id AS uuid),'Bác sĩ','Khoa Nội','TEST',
                            'probation',current_date,'preboarding',now())
                    ON CONFLICT (id) DO UPDATE SET position=EXCLUDED.position,department=EXCLUDED.department,
                        branch=EXCLUDED.branch,status=EXCLUDED.status
                """), account)
                await session.execute(text("""
                    INSERT INTO onboarding_plans(employee_id,status,generated_by)
                    SELECT CAST(:employee_id AS uuid),'active','credential-demo'
                    WHERE NOT EXISTS (
                        SELECT 1 FROM onboarding_plans
                        WHERE employee_id=CAST(:employee_id AS uuid) AND status='active'
                    )
                """), account)
                await session.execute(text("""
                    INSERT INTO plan_items(id,plan_id,title,description,phase,due_at,
                                           verify_by,action_type,required)
                    SELECT 'c2ed0000-0000-0000-0000-000000000301',id,
                           'Nộp minh chứng onboarding thử nghiệm',
                           'Dùng ảnh/PDF mô phỏng; HR tải lại và xác nhận trên hồ sơ nhân viên.',
                           'week1',now(),'approver','evidence',false
                    FROM onboarding_plans WHERE employee_id=CAST(:employee_id AS uuid) AND status='active'
                    ON CONFLICT (id) DO NOTHING
                """), account)
                await session.execute(text("""
                    INSERT INTO credential_profiles(employee_id,date_of_birth,provenance)
                    VALUES (CAST(:employee_id AS uuid),'1960-04-05','SELF_DECLARED')
                    ON CONFLICT (employee_id) DO UPDATE SET date_of_birth=EXCLUDED.date_of_birth,
                        provenance=EXCLUDED.provenance,version=credential_profiles.version+1,
                        updated_at=now()
                """), account)
        await session.commit()
    await engine.dispose()
    print("Credential demo accounts seeded (development only):")
    for account in ACCOUNTS:
        print(f"- {account['role']}: {account['email']}")
    print(f"Password: {PASSWORD}")
    print("Employee fixture: 008380/HCM-CCHN — upload data/certificate_for_test/NCV-CCHN_page-0001-728x1024.jpg")


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())

