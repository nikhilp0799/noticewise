import { earlyAccessSchema } from "@/lib/forms";
import { intake } from "@/lib/intake";
import { EARLY_ACCESS_DAILY_CAP, EARLY_ACCESS_LIMITER } from "@/lib/limits";

/** The early-access box under "Remind me" and a planned price: stores the email alone. */
export async function POST(request: Request): Promise<Response> {
  return intake(request, {
    kind: "early_access",
    schema: earlyAccessSchema,
    limiter: EARLY_ACCESS_LIMITER,
    cap: EARLY_ACCESS_DAILY_CAP,
    save: (store, { email }) => store.saveEarlyAccess(email),
  });
}
