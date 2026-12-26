import type { Offer } from "@/content/questions";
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

/** The whole page in one palette, showing one planned price. */
export function Landing({ palette, offer }: { palette: Palette; offer: Offer }) {
  return (
    <div data-palette={palette} data-offer={offer} className="min-h-dvh bg-bg text-text">
      <SurveyBridge palette={palette} offer={offer}>
        <Header />
        <main id="main" tabIndex={-1} className="focus:outline-none">
          <Hero />
          <LetterXray />
          <HowItWorks />
          <Catches />
          <Privacy />
          <Pricing offer={offer} />
          <Survey />
          <Faq />
          <TalkToUs />
        </main>
        <Footer />
      </SurveyBridge>
    </div>
  );
}
