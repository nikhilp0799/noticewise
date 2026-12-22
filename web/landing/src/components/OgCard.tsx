/**
 * The link preview (Open Graph and Twitter, 1200 x 630): the headline beside a glimpse of
 * the Letter X-ray. Rendered by next/og (Satori), so it uses inline styles and flexbox
 * only, and colours come from the palette tokens. Crawlers get no palette assignment, so
 * the preview uses the default palette.
 */
import { HERO } from "@/content/copy";
import { CARDS, LETTER, marksInOrder, type CardId, type MarkTone } from "@/content/sample-letter";
import { DEFAULT_PALETTE, PALETTE_TOKENS, type Token } from "@/theme/palettes";

/** Marks the letter as made up, as the page does. */
export const OG_SAMPLE = "Sample letter";
export const OG_SIZE = { width: 1200, height: 630 };
export const OG_FONT = "Atkinson Hyperlegible Next";
export const OG_ALT = `noticewise: ${HERO.headline.join(" ")} A sample letter with its deadline and a hidden trap highlighted.`;

/** The highlights shown in the letter, and the two of them that get a note beside it. */
export const OG_MARKS: CardId[] = ["act", "deadline", "trap"];
export const OG_NOTES: CardId[] = ["deadline", "trap"];

const MARK_TOKEN: Record<MarkTone, Token> = {
  act: "markAct",
  time: "markTime",
  risk: "markRisk",
  missing: "markMissing",
};

type Mark = { id: CardId; n: number; text: string; tone: MarkTone; label: string; title: string };

/** A highlight with its number on the page, its exact text and its note. */
export function ogMark(id: CardId): Mark {
  const marks = marksInOrder();
  const index = marks.findIndex((m) => m.card === id);
  const card = CARDS.find((c) => c.id === id);
  if (index < 0 || !card) throw new Error(`no highlight for ${id}`);
  return { ...card, n: index + 1, text: marks[index]!.text };
}

export function OgCard() {
  const t = PALETTE_TOKENS[DEFAULT_PALETTE];
  const badge = (n: number, size: number) => (
    <div
      style={{
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        width: size,
        height: size,
        borderRadius: size,
        background: t.brandStrong,
        color: t.onBrand,
        fontSize: size * 0.58,
        fontWeight: 800,
        flexShrink: 0,
      }}
    >
      {n}
    </div>
  );

  return (
    <div
      style={{
        display: "flex",
        width: OG_SIZE.width,
        height: OG_SIZE.height,
        background: t.bg,
        color: t.text,
        fontFamily: OG_FONT,
        position: "relative",
        overflow: "hidden",
      }}
    >
      {/* Left: name, status and headline. */}
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          width: 560,
          padding: "60px 0 56px 64px",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
          <svg width="48" height="48" viewBox="0 0 32 32">
            <rect x="3" y="3" width="26" height="26" rx="8" fill={t.brand} />
            <path
              d="M10 11h12M10 16h8M10 21h5"
              stroke={t.onBrand}
              strokeWidth="2.4"
              strokeLinecap="round"
            />
            <circle cx="22" cy="21" r="4" fill={t.accent} />
          </svg>
          <div style={{ fontSize: 36, fontWeight: 800 }}>noticewise</div>
          <div
            style={{
              marginLeft: 8,
              padding: "6px 16px",
              borderRadius: 999,
              background: t.accent,
              color: t.text,
              fontSize: 22,
              fontWeight: 700,
            }}
          >
            {HERO.badge}
          </div>
        </div>
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            marginTop: "auto",
            fontSize: 60,
            fontWeight: 800,
            lineHeight: 1.08,
            letterSpacing: -1,
          }}
        >
          {HERO.headline.map((line, i) => (
            <div key={line} style={{ marginTop: i === 0 ? 0 : 18 }}>
              {line}
            </div>
          ))}
        </div>
      </div>

      {/* Right: a glimpse of the sample letter, cut off by the edge. */}
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          position: "absolute",
          left: 660,
          top: 48,
          width: 500,
          height: 640,
          padding: "30px 34px",
          borderRadius: 24,
          background: t.surface,
          border: `2px solid ${t.accent}`,
          boxShadow: `0 18px 40px -12px ${t.text}40`,
        }}
      >
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            gap: 12,
          }}
        >
          <div style={{ fontSize: 16, color: t.muted }}>{LETTER.agency}</div>
          <div
            style={{
              padding: "3px 12px",
              flexShrink: 0,
              borderRadius: 999,
              background: t.accent,
              color: t.text,
              fontSize: 16,
              fontWeight: 700,
            }}
          >
            {OG_SAMPLE}
          </div>
        </div>
        <div style={{ marginTop: 14, fontSize: 25, fontWeight: 800, lineHeight: 1.2 }}>
          {LETTER.banner}
        </div>
        {OG_MARKS.map(ogMark).map((m) => (
          <div
            key={m.id}
            style={{ display: "flex", alignItems: "flex-start", gap: 12, marginTop: 20 }}
          >
            {badge(m.n, 30)}
            <div
              style={{
                padding: "6px 12px",
                borderRadius: 10,
                background: t[MARK_TOKEN[m.tone]],
                fontSize: 22,
                lineHeight: 1.35,
              }}
            >
              {m.text}
            </div>
          </div>
        ))}
      </div>

      {/* Two of its notes, side by side below the highlights they explain. */}
      <div
        style={{
          display: "flex",
          gap: 14,
          position: "absolute",
          left: 580,
          top: 528,
        }}
      >
        {OG_NOTES.map(ogMark).map((m) => (
          <div
            key={m.id}
            style={{
              display: "flex",
              alignItems: "center",
              gap: 14,
              padding: "12px 18px",
              borderRadius: 16,
              background: t.surface,
              border: `2px solid ${t.border}`,
              boxShadow: `0 12px 28px -10px ${t.text}4D`,
            }}
          >
            {badge(m.n, 34)}
            <div style={{ display: "flex", flexDirection: "column" }}>
              <div style={{ fontSize: 17, fontWeight: 700, color: t.muted }}>{m.label}</div>
              <div style={{ fontSize: 23, fontWeight: 800 }}>{m.title}</div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
