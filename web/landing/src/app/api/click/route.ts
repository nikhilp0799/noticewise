import { counted } from "@/lib/clicks";

/** Counts a click on "Remind me" or a planned price: one more for that button today. */
export async function POST(request: Request): Promise<Response> {
  return counted(request);
}
