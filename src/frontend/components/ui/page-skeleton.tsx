export function PageSkeleton() {
  return (
    <div
      className="page-skeleton"
      aria-busy="true"
      aria-label="Đang tải nội dung"
    >
      <div className="skeleton-heading" />
      <div className="skeleton-banner" />
      <div className="skeleton-grid">
        <div />
        <div />
        <div />
        <div />
      </div>
      <div className="skeleton-content" />
    </div>
  );
}
