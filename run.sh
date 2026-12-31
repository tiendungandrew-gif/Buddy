#!/usr/bin/env bash
# ==============================================================================
# Script tự động cài đặt môi trường và khởi chạy dự án Buddy
# Tương thích: macOS, Linux, Windows (Git Bash, MSYS2, MinGW, Cygwin, WSL)
# ==============================================================================

set -e

# Thiết lập màu sắc hiển thị (tự động tắt nếu terminal không hỗ trợ)
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
  C_RESET='\033[0m'
  C_BOLD='\033[1m'
  C_GREEN='\033[32m'
  C_BLUE='\033[34m'
  C_CYAN='\033[36m'
  C_YELLOW='\033[33m'
  C_RED='\033[31m'
else
  C_RESET=''
  C_BOLD=''
  C_GREEN=''
  C_BLUE=''
  C_CYAN=''
  C_YELLOW=''
  C_RED=''
fi

info()    { echo -e "${C_CYAN}[INFO]${C_RESET} $*"; }
success() { echo -e "${C_GREEN}[SUCCESS]${C_RESET} $*"; }
warn()    { echo -e "${C_YELLOW}[WARNING]${C_RESET} $*"; }
error()   { echo -e "${C_RED}[ERROR]${C_RESET} $*"; }
step()    { echo -e "\n${C_BOLD}${C_BLUE}==>${C_RESET} ${C_BOLD}$*${C_RESET}"; }

# ------------------------------------------------------------------------------
# 0. Định vị thư mục gốc dự án
# ------------------------------------------------------------------------------
SOURCE="${BASH_SOURCE[0]}"
while [ -h "$SOURCE" ]; do
  DIR="$(cd -P "$(dirname "$SOURCE")" && pwd)"
  SOURCE="$(readlink "$SOURCE")"
  [[ $SOURCE != /* ]] && SOURCE="$DIR/$SOURCE"
done
SCRIPT_DIR="$(cd -P "$(dirname "$SOURCE")" && pwd)"

# Nếu script được gọi từ thư mục cha có chứa thư mục con Buddy
if [ -f "$SCRIPT_DIR/requirements.txt" ]; then
  PROJECT_DIR="$SCRIPT_DIR"
elif [ -d "$SCRIPT_DIR/Buddy" ] && [ -f "$SCRIPT_DIR/Buddy/requirements.txt" ]; then
  PROJECT_DIR="$SCRIPT_DIR/Buddy"
else
  PROJECT_DIR="$(pwd)"
fi

cd "$PROJECT_DIR"

if [ ! -f "requirements.txt" ]; then
  error "Không tìm thấy requirements.txt tại: $PROJECT_DIR"
  exit 1
fi

# ------------------------------------------------------------------------------
# 1. Nhận diện Hệ điều hành
# ------------------------------------------------------------------------------
OS_NAME="unknown"
IS_WINDOWS=false

case "$(uname -s 2>/dev/null || echo "$OSTYPE")" in
  Darwin*)
    OS_NAME="macOS"
    ;;
  Linux*)
    OS_NAME="Linux"
    ;;
  MINGW*|MSYS*|CYGWIN*|Windows_NT*)
    OS_NAME="Windows"
    IS_WINDOWS=true
    ;;
  *)
    OS_NAME="Unix-like"
    ;;
esac

echo -e "${C_BOLD}======================================================${C_RESET}"
echo -e "${C_BOLD}          Buddy Agent - Auto Setup & Run             ${C_RESET}"
echo -e "${C_BOLD}======================================================${C_RESET}"
info "Hệ điều hành phát hiện: ${C_BOLD}$OS_NAME${C_RESET}"
info "Thư mục làm việc: $PROJECT_DIR"

# ------------------------------------------------------------------------------
# 2. Tìm kiếm và kiểm tra phiên bản Python (Yêu cầu Python >= 3.11)
# ------------------------------------------------------------------------------
is_python_valid() {
  local py_cmd="$1"
  $py_cmd -c "import sys; exit(0 if sys.version_info >= (3, 11) else 1)" 2>/dev/null
}

is_python_310() {
  local py_cmd="$1"
  $py_cmd -c "import sys; exit(0 if sys.version_info >= (3, 10) else 1)" 2>/dev/null
}

find_system_python() {
  # 1. Thử py launcher trên Windows
  if [ "$IS_WINDOWS" = true ] || command -v py >/dev/null 2>&1; then
    if py -3.11 -c "import sys" 2>/dev/null; then
      echo "py -3.11"
      return 0
    elif py -3 -c "import sys; exit(0 if sys.version_info >= (3, 11) else 1)" 2>/dev/null; then
      echo "py -3"
      return 0
    fi
  fi

  # 2. Thử các lệnh python phổ biến trong PATH
  local candidates=("python3.11" "python3" "python")
  for cand in "${candidates[@]}"; do
    if command -v "$cand" >/dev/null 2>&1; then
      if is_python_valid "$cand"; then
        echo "$cand"
        return 0
      fi
    fi
  done

  # 3. Trên Windows Git Bash: Quét các đường dẫn cài đặt Python mặc định nếu PATH bị thiếu
  if [ "$IS_WINDOWS" = true ]; then
    shopt -s nullglob 2>/dev/null || true
    local win_paths=(
      /c/Users/*/AppData/Local/Programs/Python/Python311/python.exe
      /c/Users/*/AppData/Local/Programs/Python/Python31*/python.exe
      "/c/Program Files/Python311/python.exe"
      "/c/Program Files/Python31"*/python.exe
      "/c/Program Files (x86)/Python311/python.exe"
      /c/Python311/python.exe
    )
    for wp in "${win_paths[@]}"; do
      if [ -x "$wp" ] && is_python_valid "$wp"; then
        shopt -u nullglob 2>/dev/null || true
        echo "$wp"
        return 0
      fi
    done
    shopt -u nullglob 2>/dev/null || true
  fi

  # 4. Fallback: Kiểm tra nếu có Python 3.10
  for cand in "${candidates[@]}"; do
    if command -v "$cand" >/dev/null 2>&1; then
      if is_python_310 "$cand"; then
        echo "$cand"
        return 0
      fi
    fi
  done

  return 1
}

# ------------------------------------------------------------------------------
# 3. Quản lý Môi trường ảo (.venv)
# ------------------------------------------------------------------------------
resolve_venv_paths() {
  if [ -f ".venv/Scripts/activate" ]; then
    VENV_ACTIVATE=".venv/Scripts/activate"
    VENV_PYTHON=".venv/Scripts/python"
    VENV_PIP=".venv/Scripts/pip"
    VENV_UVICORN=".venv/Scripts/uvicorn"
    VENV_PYTEST=".venv/Scripts/pytest"
    VENV_RUFF=".venv/Scripts/ruff"
  elif [ -f ".venv/bin/activate" ]; then
    VENV_ACTIVATE=".venv/bin/activate"
    VENV_PYTHON=".venv/bin/python"
    VENV_PIP=".venv/bin/pip"
    VENV_UVICORN=".venv/bin/uvicorn"
    VENV_PYTEST=".venv/bin/pytest"
    VENV_RUFF=".venv/bin/ruff"
  elif [ "$IS_WINDOWS" = true ]; then
    VENV_ACTIVATE=".venv/Scripts/activate"
    VENV_PYTHON=".venv/Scripts/python"
    VENV_PIP=".venv/Scripts/pip"
    VENV_UVICORN=".venv/Scripts/uvicorn"
    VENV_PYTEST=".venv/Scripts/pytest"
    VENV_RUFF=".venv/Scripts/ruff"
  else
    VENV_ACTIVATE=".venv/bin/activate"
    VENV_PYTHON=".venv/bin/python"
    VENV_PIP=".venv/bin/pip"
    VENV_UVICORN=".venv/bin/uvicorn"
    VENV_PYTEST=".venv/bin/pytest"
    VENV_RUFF=".venv/bin/ruff"
  fi
}

setup_environment() {
  resolve_venv_paths

  # Tạo .venv nếu chưa tồn tại
  if [ ! -d ".venv" ] || [ ! -f "$VENV_ACTIVATE" ]; then
    step "Bước 1/3: Khởi tạo môi trường ảo Python (.venv)..."
    local sys_py
    if ! sys_py=$(find_system_python); then
      error "Không tìm thấy Python 3.11+ trên hệ thống!"
      echo -e "\nHướng dẫn cài đặt:"
      if [ "$OS_NAME" = "macOS" ]; then
        echo -e "  ${C_CYAN}brew install python@3.11${C_RESET}"
      elif [ "$IS_WINDOWS" = true ]; then
        echo -e "  Tải installer tại: ${C_CYAN}https://www.python.org/downloads/windows/${C_RESET}"
        echo -e "  ${C_YELLOW}(LƯU Ý: Nhớ tích chọn 'Add Python to PATH' khi cài đặt)${C_RESET}"
      else
        echo -e "  ${C_CYAN}sudo apt update && sudo apt install -y python3.11 python3.11-venv${C_RESET}"
      fi
      exit 1
    fi

    info "Sử dụng Python: $sys_py ($($sys_py --version 2>&1))"
    $sys_py -m venv .venv
    resolve_venv_paths
    success "Đã tạo môi trường ảo .venv thành công."
  else
    info "Đã phát hiện môi trường ảo .venv có sẵn."
  fi

  # Kích hoạt .venv
  # shellcheck disable=SC1090
  source "$VENV_ACTIVATE"
  info "Đã kích hoạt môi trường ảo: $(python --version 2>&1)"

  # Cài đặt / cập nhật dependencies
  step "Bước 2/3: Cài đặt các thư viện từ requirements.txt..."
  python -m pip install --upgrade --quiet --disable-pip-version-check pip
  python -m pip install --disable-pip-version-check -r requirements.txt | grep -v 'Requirement already satisfied' || true
  success "Đã hoàn thành kiểm tra và cài đặt thư viện phụ thuộc."

  # Cấu hình file .env
  step "Bước 3/3: Thiết lập cấu hình biến môi trường (.env)..."
  if [ ! -f ".env" ]; then
    if [ -f ".env.example" ]; then
      cp .env.example .env
      success "Đã tạo file .env từ .env.example."
    else
      touch .env
      warn "Không tìm thấy .env.example. Đã tạo file .env trống."
    fi
  else
    info "File .env đã tồn tại."
  fi

  # Cảnh báo cấu hình API key cần thiết
  if grep -q "OPENAI_API_KEY=sk-your-key-here" .env 2>/dev/null || grep -q "OPENAI_API_KEY=$" .env 2>/dev/null; then
    warn "OPENAI_API_KEY trong file .env chưa được cấu hình key thực tế."
    warn "Vui lòng mở file .env và cập nhật OPENAI_API_KEY để sử dụng đầy đủ các tính năng LLM."
  fi
}

# ------------------------------------------------------------------------------
# 4. Xử lý các lệnh thực thi (Action Router)
# ------------------------------------------------------------------------------
ACTION="${1:-run}"

case "$ACTION" in
  setup)
    setup_environment
    echo -e "\n${C_GREEN}${C_BOLD}======================================================${C_RESET}"
    echo -e "${C_GREEN}${C_BOLD}        CÀI ĐẶT DỰ ÁN HOÀN TẤT THÀNH CÔNG!            ${C_RESET}"
    echo -e "${C_GREEN}${C_BOLD}======================================================${C_RESET}"
    echo -e "Để khởi động server, bạn có thể chạy: ${C_CYAN}./run.sh${C_RESET} hoặc ${C_CYAN}make run${C_RESET}\n"
    ;;

  run|start|dev)
    setup_environment
    echo -e "\n${C_GREEN}${C_BOLD}======================================================${C_RESET}"
    echo -e "${C_GREEN}${C_BOLD}       ĐANG KHỞI ĐỘNG FASTAPI BACKEND SERVER...       ${C_RESET}"
    echo -e "${C_GREEN}${C_BOLD}======================================================${C_RESET}"
    echo -e "➜  ${C_BOLD}Local:${C_RESET}        ${C_CYAN}http://localhost:8000${C_RESET}"
    echo -e "➜  ${C_BOLD}Swagger UI:${C_RESET}   ${C_CYAN}http://localhost:8000/docs${C_RESET}"
    echo -e "➜  ${C_BOLD}Healthcheck:${C_RESET}  ${C_CYAN}http://localhost:8000/health${C_RESET}"
    echo -e "➜  ${C_YELLOW}Nhấn Ctrl+C để dừng server${C_RESET}\n"

    # Ưu tiên chạy uvicorn từ venv đã kích hoạt
    if command -v uvicorn >/dev/null 2>&1; then
      exec uvicorn backend.main:app --reload --app-dir src --host 0.0.0.0 --port 8000
    elif [ -x "$VENV_UVICORN" ]; then
      exec "$VENV_UVICORN" backend.main:app --reload --app-dir src --host 0.0.0.0 --port 8000
    else
      exec python -m uvicorn backend.main:app --reload --app-dir src --host 0.0.0.0 --port 8000
    fi
    ;;

  test)
    setup_environment
    step "Chạy kiểm thử (pytest)..."
    pytest -v
    ;;

  lint)
    setup_environment
    step "Kiểm tra cú pháp và định dạng (ruff)..."
    ruff check src/backend tests db
    ruff format --check src/backend tests
    ;;

  format)
    setup_environment
    step "Định dạng lại code (ruff format)..."
    ruff format src/backend tests
    ;;

  clean)
    step "Dọn dẹp cache..."
    find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
    find . -type d -name .pytest_cache -exec rm -rf {} + 2>/dev/null || true
    find . -type d -name .ruff_cache -exec rm -rf {} + 2>/dev/null || true
    success "Đã xoá sạch các thư mục cache."
    ;;

  help|--help|-h)
    echo -e "${C_BOLD}Cách sử dụng:${C_RESET} ./run.sh [lệnh]"
    echo ""
    echo -e "Các lệnh hỗ trợ:"
    echo -e "  ${C_CYAN}./run.sh${C_RESET} (hoặc ./run.sh run) : Tự động kiểm tra setup và chạy server FastAPI"
    echo -e "  ${C_CYAN}./run.sh setup${C_RESET}              : Chỉ thực hiện cài đặt môi trường và .env"
    echo -e "  ${C_CYAN}./run.sh test${C_RESET}               : Chạy bộ test với pytest"
    echo -e "  ${C_CYAN}./run.sh lint${C_RESET}               : Kiểm tra linting với ruff"
    echo -e "  ${C_CYAN}./run.sh format${C_RESET}             : Tự động format code với ruff"
    echo -e "  ${C_CYAN}./run.sh clean${C_RESET}              : Dọn dẹp các thư mục cache (__pycache__, pytest, ruff)"
    echo -e "  ${C_CYAN}./run.sh help${C_RESET}               : Hiển thị trợ giúp này"
    ;;

  *)
    error "Lệnh không hợp lệ: '$ACTION'"
    echo -e "Chạy '${C_CYAN}./run.sh help${C_RESET}' để xem danh sách các lệnh hỗ trợ."
    exit 1
    ;;
esac
