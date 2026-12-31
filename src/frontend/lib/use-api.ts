"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "./api.ts";

/** GET một lần, kèm `reload` cho các màn có thao tác ghi. Lỗi trả về chuỗi để hiện thẳng.
 *
 * `path` rỗng = chưa đủ dữ kiện để gọi (ví dụ còn chờ id): hook đứng yên, không gọi gì.
 */
export function useApi<T>(path: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [errorStatus, setErrorStatus] = useState<number | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!path) return;
    let mounted = true;
    api<T>(path)
      .then((result) => { if (mounted) { setData(result); setError(""); setErrorStatus(null); } })
      .catch((cause) => { if (mounted) { setData(null); setError(cause instanceof Error ? cause.message : "Không tải được dữ liệu."); setErrorStatus(cause instanceof ApiError ? cause.status : null); } });
    return () => { mounted = false; };
  }, [path, tick]);
  return { data, error, errorStatus, reload: useCallback(() => setTick((n) => n + 1), []) };
}
