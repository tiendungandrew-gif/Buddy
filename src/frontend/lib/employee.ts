/** Đường dữ liệu của người mới: /me, /me/checklist, /me/contacts, /me/access-requests.
 *
 * Mọi thứ đi qua cookie phiên — không có id nhân viên nào trong URL hay body, vì server lấy
 * `employee_id` từ token. Nên FE không có cách nào hỏi dữ liệu của người khác, kể cả khi sửa
 * request bằng tay.
 */

"use client";

import { useCallback, useEffect, useMemo, useRef } from "react";
import { api } from "./api.ts";
import type { LearningProgress, PlanItem, Profile } from "./plan.ts";
import { useApi } from "./use-api.ts";

type Listener = () => void;
const checklistListeners = new Set<Listener>();
let sseSource: EventSource | null = null;
let sseReconnectTimer: ReturnType<typeof setTimeout> | null = null;
let sseConsecutiveErrors = 0;

function notifyListeners() {
  checklistListeners.forEach((listener) => {
    try {
      listener();
    } catch (err) {
      console.error("Error in checklist realtime listener:", err);
    }
  });
}

function initChecklistSSE() {
  if (typeof window === "undefined" || typeof EventSource === "undefined") return;
  if (sseSource || sseReconnectTimer) return;

  try {
    const es = new EventSource("/api/v1/me/checklist/stream");
    sseSource = es;

    es.onopen = () => {
      sseConsecutiveErrors = 0;
    };

    es.addEventListener("checklist_updated", () => {
      notifyListeners();
    });

    es.onerror = () => {
      if (es.readyState === EventSource.CLOSED) {
        es.close();
        sseSource = null;
        sseConsecutiveErrors++;
        if (sseConsecutiveErrors > 5) {
          return;
        }
        if (checklistListeners.size > 0 && !sseReconnectTimer) {
          const delay = Math.min(30000, 3000 * Math.pow(1.5, Math.min(sseConsecutiveErrors, 5)));
          sseReconnectTimer = setTimeout(() => {
            sseReconnectTimer = null;
            initChecklistSSE();
          }, delay);
        }
      }
    };
  } catch (err) {
    console.error("Failed to establish checklist SSE stream:", err);
  }
}

function closeChecklistSSE() {
  if (checklistListeners.size === 0) {
    if (sseReconnectTimer) {
      clearTimeout(sseReconnectTimer);
      sseReconnectTimer = null;
    }
    if (sseSource) {
      sseSource.close();
      sseSource = null;
    }
    sseConsecutiveErrors = 0;
  }
}

/** Đăng ký nhận sự kiện realtime khi lộ trình / checklist có thay đổi */
export function subscribeChecklistStream(listener: Listener): () => void {
  checklistListeners.add(listener);
  initChecklistSSE();
  return () => {
    checklistListeners.delete(listener);
    closeChecklistSSE();
  };
}

/** Hook lắng nghe sự kiện realtime từ backend (SSE) để tự động cập nhật UI */
export function useChecklistStream(onUpdate: () => void, enabled: boolean = true) {
  const onUpdateRef = useRef(onUpdate);
  useEffect(() => {
    onUpdateRef.current = onUpdate;
  }, [onUpdate]);

  useEffect(() => {
    if (!enabled) return;
    return subscribeChecklistStream(() => {
      onUpdateRef.current();
    });
  }, [enabled]);
}

export type Contact = {
  id: string;
  kind: "manager" | "mentor" | "topic_owner";
  full_name: string;
  title: string | null;
  department: string | null;
  email: string | null;
  phone: string | null;
};

export const CONTACT_ROLES: Record<Contact["kind"], string> = {
  manager: "Quản lý trực tiếp",
  mentor: "Người hướng dẫn",
  topic_owner: "Người phụ trách chủ đề",
};

export type AccessRequest = {
  id: string;
  plan_item_id: string | null;
  kind: string;
  payload: Record<string, unknown>;
  status: string;
  reason: string | null;
  requested_at: string;
  sla_due_at: string;
  decided_at: string | null;
  approver_name: string | null;
};

export type Notice = {
  id: string;
  title: string;
  body: string;
  priority: "normal" | "attention" | "urgent";
  authority: string;
  effective_from: string;
  expires_at: string;
};

export type EvidenceInput = { note: string; files: File[] };

export type Identity = {
  user_id: string;
  email: string;
  role: "employee" | "hr" | "approver";
  full_name: string;
  title: string | null;
  department: string | null;
  employee_id: string | null;
};

/** Người đang đăng nhập. Dùng cho thanh tiêu đề, cả HR lẫn nhân viên. */
export function useIdentity() {
  return useApi<Identity>("/auth/session");
}

/** Hồ sơ và lộ trình của chính người đang đăng nhập.
 *
 * `items` là mảng rỗng khi chưa tải xong, để trang không phải xử lý null ở mọi chỗ; `loading`
 * phân biệt "chưa có dữ liệu" với "lộ trình trống" — hai thứ hiện ra khác nhau.
 */
export function useMe() {
  const profile = useApi<Profile>("/me");
  const checklist = useApi<PlanItem[]>("/me/checklist");
  const items = useMemo(() => checklist.data ?? [], [checklist.data]);

  const profileReload = profile.reload;
  const checklistReload = checklist.reload;
  const reload = useCallback(() => {
    profileReload();
    checklistReload();
  }, [profileReload, checklistReload]);

  useChecklistStream(reload, Boolean(profile.data?.id));

  /** Nộp minh chứng: mục chuyển sang chờ xác nhận, không phải hoàn thành. */
  const submitEvidence = useCallback(
    async (id: string, evidence: EvidenceInput) => {
      try {
        const body = new FormData();
        body.set("note", evidence.note);
        evidence.files.forEach((file) => body.append("files", file));
        await api<PlanItem>(`/me/checklist/${id}/evidence-files`, {
          method: "POST",
          body,
        });
        checklist.reload();
        return "";
      } catch (cause) {
        return cause instanceof Error ? cause.message : "Không gửi được minh chứng. Hãy thử lại.";
      }
    },
    [checklist],
  );

  return {
    profile: profile.data,
    items,
    loading: (!profile.data && !profile.error) || (!checklist.data && !checklist.error),
    error: profile.error || checklist.error,
    reload,
    submitEvidence,
  };
}

export function useContacts() {
  return useApi<Contact[]>("/me/contacts");
}

export function useAccessRequests() {
  return useApi<AccessRequest[]>("/me/access-requests");
}

/** Tiến độ học tập của chính mình. Cùng số với hồ sơ HR xem (`EmployeeDetail.learning`). */
export function useLearning() {
  return useApi<LearningProgress>("/me/learning");
}

export function useNotices() {
  return useApi<Notice[]>("/me/notices");
}

/** Đăng nhập. Trả về role và cờ bắt buộc đổi mật khẩu để biết mở /me/change-password, /me/preparing hay /me. */
export async function login(email: string, password: string) {
  return api<{
    authenticated: true;
    expires_in: number;
    role: string;
    first_login: boolean;
    must_change_password: boolean;
  }>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

/** Đổi mật khẩu tài khoản và nhận phiên đăng nhập mới. */
export async function changePassword(currentPassword: string, newPassword: string) {
  return api<{ ok: boolean; message: string }>("/auth/change-password", {
    method: "POST",
    body: JSON.stringify({
      current_password: currentPassword,
      new_password: newPassword,
    }),
  });
}

export async function logout() {
  // 204 nên không có body để parse; `api()` luôn gọi .json() nên gọi fetch trực tiếp ở đây.
  await fetch("/api/v1/auth/logout", { method: "POST", credentials: "same-origin" });
}
