import { contactSchema } from "@/lib/forms";
import { intake } from "@/lib/intake";
import { CONTACT_HOURLY_CAP, CONTACT_LIMITER } from "@/lib/limits";

export async function POST(request: Request): Promise<Response> {
  return intake(request, {
    kind: "contact",
    schema: contactSchema,
    limiter: CONTACT_LIMITER,
    hourlyCap: CONTACT_HOURLY_CAP,
    save: (store, { kind, message, name, email, organization }) =>
      store.saveContact({ kind, message, name, email, organization }),
  });
}
