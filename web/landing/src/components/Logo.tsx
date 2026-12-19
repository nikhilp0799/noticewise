export function Logo() {
  return (
    <span className="inline-flex items-center gap-2 text-lg font-bold tracking-tight">
      <svg viewBox="0 0 32 32" className="h-8 w-8" aria-hidden="true" focusable="false">
        <rect x="3" y="3" width="26" height="26" rx="8" className="fill-brand" />
        <path
          d="M10 11h12M10 16h8M10 21h5"
          className="stroke-on-brand"
          strokeWidth="2.4"
          strokeLinecap="round"
        />
        <circle cx="22" cy="21" r="4" className="fill-accent" />
      </svg>
      noticewise
    </span>
  );
}
