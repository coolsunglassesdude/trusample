import { ArrowRight } from "lucide-react";
import { ButtonLink } from "@/components/shared/button";
import { routes } from "@/navigation/routes";
import { DashboardMockup } from "./dashboard-mockup";
import { Orbits } from "./orbits";

export function Hero() {
  return (
    // Starts beneath the navigation bar, which is transparent until the page scrolls.
    <section aria-labelledby="hero-title" className="relative -mt-16 overflow-x-clip pt-16">
      <div className="mx-auto grid max-w-7xl items-center gap-14 px-5 pt-14 pb-20 sm:px-8 sm:pt-20 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)] lg:gap-12 lg:pb-28">
        <div className="max-w-xl">
          <h1
            id="hero-title"
            className="text-4xl leading-[1.08] font-extrabold tracking-tight text-balance sm:text-5xl xl:text-6xl"
          >
            Reliable Research Begins with <span className="text-brand">Reliable Data.</span>
          </h1>
          <p className="mt-6 text-base text-pretty text-muted sm:text-lg">
            Bring your research data and experimental methodology together in one intelligent
            workspace, with automated validation and AI-powered explanations that help you
            understand data quality issues.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <ButtonLink href={routes.signUp} variant="primary" size="lg" className="group">
              Get Started
              <ArrowRight
                aria-hidden
                className="size-4 transition-transform group-hover:translate-x-0.5 motion-reduce:transition-none"
              />
            </ButtonLink>
            <ButtonLink href="#features" size="lg">
              Explore Features
            </ButtonLink>
          </div>
          {/* Remove when accounts and the validation backend are connected. */}
          <p className="mt-6 max-w-md text-[13px] text-pretty text-muted">
            TruSample is a preview that runs on sample projects. Accounts and checks on your own
            data are not available yet.
          </p>
        </div>
        <div className="relative">
          <div
            aria-hidden
            className="absolute -inset-x-24 -inset-y-28 bg-[radial-gradient(closest-side,var(--color-brand-soft),transparent)]"
          />
          <Orbits className="absolute top-1/2 left-1/2 w-full max-w-none -translate-x-1/2 -translate-y-1/2 text-mint/60 lg:w-[128%]" />
          <DashboardMockup />
        </div>
      </div>
    </section>
  );
}
