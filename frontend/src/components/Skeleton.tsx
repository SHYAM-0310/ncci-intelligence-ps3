export interface SkeletonLineProps {
  width?: string;
  height?: number;
}

export function SkeletonLine({ width = "100%", height = 14 }: SkeletonLineProps) {
  return <div className="skeleton" style={{ width, height }} />;
}

export function SkeletonKpiGrid({ count = 3 }: { count?: number }) {
  return (
    <div className="grid-3-editorial">
      {Array.from({ length: count }).map((_, i) => (
        <div key={i} className="editorial-kpi-cell" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <SkeletonLine width="55%" height={11} />
          <SkeletonLine width="40%" height={26} />
          <SkeletonLine width="65%" height={11} />
        </div>
      ))}
    </div>
  );
}
