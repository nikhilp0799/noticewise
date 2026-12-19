import { surveySchema } from "@/lib/forms";
import { intake } from "@/lib/intake";
import { SURVEY_HOURLY_CAP, SURVEY_LIMITER } from "@/lib/limits";

export async function POST(request: Request): Promise<Response> {
  return intake(request, {
    kind: "survey",
    schema: surveySchema,
    limiter: SURVEY_LIMITER,
    hourlyCap: SURVEY_HOURLY_CAP,
    save: (store, survey) => store.saveSurvey(survey),
  });
}
