import type { Palette } from "@/theme/palettes";
import { Catches } from "./Catches";
import { Faq } from "./Faq";
import { Footer } from "./Footer";
import { Header } from "./Header";
import { Hero } from "./Hero";
import { HowItWorks } from "./HowItWorks";
import { LetterXray } from "./LetterXray";
import { Pricing } from "./Pricing";
import { Privacy } from "./Privacy";
import { Survey } from "./Survey";
import { SurveyBridge } from "./SurveyBridge";
import { TalkToUs } from "./TalkToUs";

/** The whole page in one palette. */
export function Landing({ palette }: { palette: Palette }) {
  return (
    <div data-palette={palette} className="min-h-dvh bg-bg text-text">
      <SurveyBridge palette={palette}>
        <Header />
        <main id="main" tabIndex={-1} className="focus:outline-none">
          <Hero />
          <LetterXray />
          <HowItWorks />
          <Catches />
          <Privacy />
          <Pricing />
          <Survey />
          <Faq />
          <TalkToUs />
        </main>
        <Footer />
      </SurveyBridge>
    </div>
  );
}
