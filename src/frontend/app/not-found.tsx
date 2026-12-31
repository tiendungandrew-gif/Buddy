import Link from "next/link";

export default function NotFound() {
  return (
    <main className="flex min-h-full flex-1 items-center justify-center px-4 py-12">
      <div className="max-w-sm text-center">
        <h1 className="text-lg font-bold">Không tìm thấy trang này</h1>
        <p className="mt-1 text-sm text-ink-2">
          Có thể đường dẫn đã cũ hoặc hồ sơ đã được chuyển sang người phụ trách khác.
        </p>
        <Link href="/login" className="mt-4 inline-block text-sm font-semibold text-brand-ink underline">
          Về trang đăng nhập
        </Link>
      </div>
    </main>
  );
}
