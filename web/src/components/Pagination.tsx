export function Pagination({
  page,
  pages,
  total,
  onPage,
}: {
  page: number;
  pages: number;
  total: number;
  onPage: (page: number) => void;
}) {
  const buttonClass =
    "rounded-lg border border-slate-700 bg-slate-900 px-3 py-1 text-sm text-slate-300 " +
    "hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-40";
  return (
    <div className="flex items-center justify-between text-sm text-slate-400">
      <span>
        {total} job{total === 1 ? "" : "s"}
      </span>
      <div className="flex items-center gap-2">
        <button
          type="button"
          className={buttonClass}
          onClick={() => onPage(page - 1)}
          disabled={page <= 1}
        >
          ← Prev
        </button>
        <span className="tabular-nums">
          Page {page} of {Math.max(pages, 1)}
        </span>
        <button
          type="button"
          className={buttonClass}
          onClick={() => onPage(page + 1)}
          disabled={page >= pages}
        >
          Next →
        </button>
      </div>
    </div>
  );
}
