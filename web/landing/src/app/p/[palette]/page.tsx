import { notFound } from "next/navigation";

import { Landing } from "@/components/Landing";
import { PALETTES, isPalette } from "@/theme/palettes";

// One static page per palette; the proxy picks which one a visitor gets.
export const dynamicParams = false;

export function generateStaticParams() {
  return PALETTES.map((palette) => ({ palette }));
}

export default async function PalettePage({ params }: { params: Promise<{ palette: string }> }) {
  const { palette } = await params;
  if (!isPalette(palette)) notFound();
  return <Landing palette={palette} />;
}
