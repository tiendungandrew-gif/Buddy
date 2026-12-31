import { NextResponse, type NextRequest } from "next/server";

/** Chặn route theo role TRƯỚC khi render, để người chưa đăng nhập không thấy khung trang rỗng.
 *
 * Đây là điều hướng, KHÔNG phải phân quyền. Proxy không kiểm chữ ký token (khoá bí mật nằm ở
 * backend, không đưa sang edge runtime), nên nó chỉ đọc phần payload để biết nên mở /me hay
 * /hr. Ai sửa cookie bằng tay thì vào được cái khung trang, rồi mọi lời gọi API trong đó đều bị
 * backend từ chối — chỗ phân quyền thật là `api/policies.py`, đọc role từ token đã xác thực.
 *
 * Tên tệp là `proxy.ts`: `middleware.ts` đã deprecated ở Next 16.
 */

const HOME: Record<string, string> = { employee: "/me", hr: "/hr", approver: "/approver" };

interface TokenClaims {
  role?: string;
  exp?: number;
  must_change_password?: boolean;
}

function claimsFromToken(token: string | undefined): TokenClaims | null {
  if (!token) return null;
  try {
    const payload = token.split(".")[1];
    if (!payload) return null;
    // base64url -> base64; atob có sẵn ở edge runtime, không cần thêm thư viện.
    const json = atob(payload.replace(/-/g, "+").replace(/_/g, "/"));
    const claims = JSON.parse(json) as TokenClaims;
    // Hết hạn thì coi như chưa đăng nhập: đỡ cho người dùng một vòng 401 rồi mới về /login.
    if (claims.exp && claims.exp * 1000 < Date.now()) return null;
    return claims.role && claims.role in HOME ? claims : null;
  } catch {
    return null;
  }
}

export function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const claims = claimsFromToken(request.cookies.get("access_token")?.value);
  const role = claims?.role;

  // Trang chủ và trang đăng nhập: đã đăng nhập thì về thẳng nhà của role, khỏi nhảy hai lần.
  if (pathname === "/" || pathname === "/login") {
    if (!role) return NextResponse.next();
    if (role === "employee" && claims?.must_change_password) {
      return NextResponse.redirect(new URL("/me/change-password", request.url));
    }
    return NextResponse.redirect(new URL(HOME[role], request.url));
  }

  if (!role) {
    const login = new URL("/login", request.url);
    // Quay lại đúng trang đang mở sau khi đăng nhập xong.
    login.searchParams.set("next", pathname);
    return NextResponse.redirect(login);
  }

  // Nhân viên bắt buộc đổi mật khẩu lần đầu: khóa mọi trang cho tới khi đổi xong.
  if (role === "employee" && claims?.must_change_password) {
    if (pathname === "/me/change-password") {
      return NextResponse.next();
    }
    return NextResponse.redirect(new URL("/me/change-password", request.url));
  }

  // Đã đổi mật khẩu rồi thì không mở lại trang đổi mật khẩu bắt buộc nữa.
  if (pathname === "/me/change-password") {
    return NextResponse.redirect(new URL("/me", request.url));
  }

  const area = pathname.startsWith("/hr") ? "hr" : pathname.startsWith("/approver") ? "approver" : "employee";
  return role === area ? NextResponse.next() : NextResponse.redirect(new URL(HOME[role], request.url));
}

export const config = {
  // Chỉ các trang có dữ liệu người dùng. /api đi qua rewrite sang FastAPI nên không chặn ở đây.
  matcher: ["/", "/login", "/me/:path*", "/hr/:path*", "/approver/:path*"],
};
