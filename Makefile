.PHONY: setup run test lint format check clean db-up db-down migrate seed schema check-schema fe-dev fe-build requirements requirements-extract

VENV ?= .venv
BIN := $(if $(wildcard $(VENV)/bin),$(VENV)/bin/,$(if $(wildcard $(VENV)/Scripts),$(VENV)/Scripts/,))

# ---- Vòng đời dev ----
setup: db-up migrate             ## Dựng Postgres + schema

run:
	$(BIN)uvicorn backend.main:app --reload --app-dir src --host 0.0.0.0 --port 8000

test:
	$(BIN)pytest -v

lint:
	$(BIN)ruff check src/backend tests db

format:
	$(BIN)ruff format src/backend tests

check: lint test

# ---- Frontend ----
fe-dev:
	cd src/frontend && npm run dev

fe-build:
	cd src/frontend && npm run build

# ---- Database ----
db-up:
	docker compose up -d --wait db

db-down:
	docker compose down

migrate:
	DATABASE_URL=postgresql://p145:p145@localhost:5433/p145 $(BIN)alembic upgrade head

# Dữ liệu tối thiểu cho dev: 1 tài khoản HR và taxonomy chủ đề. Không dùng ở production.
seed:
	docker compose exec -T db psql -U p145 -d p145 -q -f - < db/seed.sql

# Bộ yêu cầu bắt buộc: nạp lại các file đã rút trích. Không gọi LLM.
# --force vì dữ liệu demo chưa có người duyệt (reviewed_by rỗng); bộ dùng thật thì phải điền.
requirements:
	@found=0; for f in db/requirements/*.json; do \
	  [ -e "$$f" ] || continue; found=1; \
	  $(BIN)python -m scripts.extract_requirements load --input "$$f" --force || exit 1; \
	done; \
	[ "$$found" = 1 ] || { echo "db/requirements/ chưa có file nào — chạy 'make requirements-extract' trước"; exit 1; }

# Rút trích lại từ KHO TRI THỨC (tài liệu HR đã tải lên và phát hành). Cần LLM.
# Ghi đè db/requirements/*.json để người đọc lại rồi `make requirements`.
requirements-extract:
	$(BIN)python -m scripts.extract_requirements extract --source db \
	  --name "Điều dưỡng · Khoa Nội" --audience nurse --position "Điều dưỡng" --department "Khoa Nội"
	$(BIN)python -m scripts.extract_requirements extract --source db \
	  --name "Hành chính" --audience admin --department "Hành chính"
	$(BIN)python -m scripts.extract_requirements extract --source db \
	  --name "Mặc định chung" --audience nurse,admin,manager

# db/schema.sql sinh từ ARCHITECTURE.md §4.3 — sửa DDL ở tài liệu rồi chạy lại target này.
schema:
	python3 -c "import re,pathlib; sql=re.findall(r'\`\`\`sql\n(.*?)\`\`\`', pathlib.Path('ARCHITECTURE.md').read_text(), re.S)[0]; pathlib.Path('db/schema.sql').write_text('-- Sinh tự động từ ARCHITECTURE.md §4.3 bằng \`make schema\`. Không sửa tay.\n'+sql)"

# Ràng buộc nghiệp vụ + 2 truy vấn ở §4.4 (ARCHITECTURE §4.5). Chạy trên DB tạm.
check-schema:
	docker compose exec -T db psql -U p145 -d postgres -q -c "DROP DATABASE IF EXISTS p145_check;" -c "CREATE DATABASE p145_check;"
	docker compose exec -T db psql -U p145 -d p145_check -q -v ON_ERROR_STOP=1 -f - < db/schema.sql
	docker compose exec -T db psql -U p145 -d p145_check -tA -f - < db/check_schema.sql
	docker compose exec -T db psql -U p145 -d postgres -q -c "DROP DATABASE p145_check;"

clean:
	find . -type d -name __pycache__ -exec rm -rf {} +
	find . -type d -name .pytest_cache -exec rm -rf {} +
	find . -type d -name .ruff_cache -exec rm -rf {} +
