import { notFound } from "next/navigation";

import { Landing } from "@/components/Landing";
import { OFFERS, isOffer } from "@/content/questions";
import { PALETTES, isPalette } from "@/theme/palettes";

// One static page per palette and planned price; the proxy picks which one a visitor gets.
export const dynamicParams = false;

export function generateStaticParams() {
  return PALETTES.flatMap((palette) => OFFERS.values.map((offer) => ({ palette, offer })));
}

export default async function VariantPage({
  params,
}: {
  params: Promise<{ palette: string; offer: string }>;
}) {
  const { palette, offer } = await params;
  if (!isPalette(palette) || !isOffer(offer)) notFound();
  return <Landing palette={palette} offer={offer} />;
}
