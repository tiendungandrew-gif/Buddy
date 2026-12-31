export function Progress({ value }: { value: number }) {
  return (
    <div className="progress-line">
      <span
        className="progress-track"
        role="progressbar"
        aria-label="Tiến độ onboarding"
        aria-valuenow={value}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        <span style={{ width: `${value}%` }} />
      </span>
      <span>{value}%</span>
    </div>
  );
}
