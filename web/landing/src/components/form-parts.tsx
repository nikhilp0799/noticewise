"use client";

export const inputClass =
  "block w-full rounded-2xl border-2 border-border bg-surface px-4 py-3 text-base text-text placeholder:text-muted focus-visible:border-focus aria-invalid:border-error";

export type SendState =
  | { status: "idle" }
  | { status: "sending" }
  | { status: "done"; withEmail?: boolean }
  | { status: "error"; message: string };

export type PostResult =
  { ok: true } | { ok: false; message: string; fields?: Record<string, string> };

const NETWORK = "We couldn't reach the server. Please check your connection and try again.";

/** Posts JSON and always resolves to a result the form can show. */
export async function postJson(url: string, body: unknown): Promise<PostResult> {
  try {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = (await res.json().catch(() => null)) as PostResult | null;
    if (data && typeof data === "object" && "ok" in data) return data;
    return { ok: false, message: NETWORK };
  } catch {
    return { ok: false, message: NETWORK };
  }
}

/** A field people never see or reach; bots that fill it are dropped by the server. */
export function Honeypot({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <div aria-hidden="true" className="absolute -left-[9999px] h-px w-px overflow-hidden">
      <label>
        Website
        <input
          type="text"
          name="website"
          tabIndex={-1}
          autoComplete="off"
          value={value}
          onChange={(e) => onChange(e.target.value)}
        />
      </label>
    </div>
  );
}

/** The form's live status: errors are announced at once, progress politely. */
export function Status({ state }: { state: SendState }) {
  return (
    <div aria-live="polite" className="min-h-6">
      {state.status === "error" ? (
        <p role="alert" className="font-semibold text-error">
          {state.message}
        </p>
      ) : null}
    </div>
  );
}
