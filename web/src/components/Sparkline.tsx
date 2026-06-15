import type { ThroughputBucket } from "../types";

// A tiny dependency-free stacked bar chart: completed (emerald) over failed (rose).
export function Sparkline({
  buckets,
  height = 44,
}: {
  buckets: ThroughputBucket[];
  height?: number;
}) {
  const max = Math.max(1, ...buckets.map((b) => b.completed + b.failed));
  const count = buckets.length || 1;
  const width = 240;
  const barWidth = width / count;

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      preserveAspectRatio="none"
      className="block h-11 w-full"
      role="img"
      aria-label="Throughput timeline"
    >
      {buckets.map((bucket, index) => {
        const completedHeight = (bucket.completed / max) * (height - 2);
        const failedHeight = (bucket.failed / max) * (height - 2);
        const x = index * barWidth;
        const w = Math.max(barWidth - 1, 0.5);
        return (
          <g key={bucket.start}>
            <rect
              x={x + 0.5}
              y={height - failedHeight}
              width={w}
              height={failedHeight}
              fill="#fb7185"
            />
            <rect
              x={x + 0.5}
              y={height - failedHeight - completedHeight}
              width={w}
              height={completedHeight}
              fill="#34d399"
            />
          </g>
        );
      })}
    </svg>
  );
}
