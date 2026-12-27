import { Faq } from "./faq";
import { Features } from "./features";
import { FinalCta } from "./final-cta";
import { Hero } from "./hero";
import { HowItWorks } from "./how-it-works";
import "./landing.css";
import { LandingFooter } from "./landing-footer";
import { LandingNav } from "./landing-nav";
import { WhyTruSample } from "./why-trusample";

export function LandingPage() {
  return (
    <div className="landing">
      <a
        href="#main"
        className="sr-only z-50 rounded-lg bg-brand font-semibold text-white focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:px-4 focus:py-2"
      >
        Skip to content
      </a>
      <LandingNav />
      <main id="main" tabIndex={-1}>
        <Hero />
        <Features />
        <HowItWorks />
        <WhyTruSample />
        <Faq />
        <FinalCta />
      </main>
      <LandingFooter />
    </div>
  );
}
