"use client";

import { Button } from "@/components/ui/button";

/** Nói rõ chuyện gì và làm gì tiếp. Không hiện stack trace. */
export default function Error({ retry }: { error: Error; retry: () => void }) {
  return (
    <main className="flex min-h-full flex-1 items-center justify-center px-4 py-12">
      <div className="max-w-sm text-center">
        <h1 className="text-lg font-bold">Màn hình này chưa tải được</h1>
        <p className="mt-1 text-sm text-ink-2">
          Dữ liệu chưa về. Bạn thử lại giúp mình nhé — nếu vẫn lỗi và việc đang gấp, gọi chị Lan
          (HR) 0912 345 678.
        </p>
        <div className="mt-4">
          <Button type="button" className="bg-brand px-3.5 py-2 text-on-brand hover:bg-brand-ink" onClick={retry}>
            Thử lại
          </Button>
        </div>
      </div>
    </main>
  );
}
