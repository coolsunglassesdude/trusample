import { ArrowRight } from "lucide-react";
import { ButtonLink } from "@/components/shared/button";
import { routes } from "@/navigation/routes";
import { Orbits } from "./orbits";
import { Reveal } from "./reveal";

export function FinalCta() {
  return (
    <section aria-labelledby="final-cta-title" className="px-5 pb-20 sm:px-8 sm:pb-28">
      <Reveal className="mx-auto max-w-7xl">
        <div className="relative isolate overflow-hidden rounded-3xl bg-brand px-7 py-16 text-white sm:px-14 sm:py-20">
          <Orbits className="absolute top-1/2 -right-40 -z-10 w-[34rem] -translate-y-1/2 text-mint/35 sm:-right-16" />
          <h2
            id="final-cta-title"
            className="max-w-xl text-3xl font-extrabold tracking-tight text-balance sm:text-5xl"
          >
            Your Research Deserves Reliable Data.
          </h2>
          <p className="mt-4 max-w-md text-base text-pretty text-brand-soft sm:text-lg">
            Bring greater confidence to your research workflow with TruSample.
          </p>
          <ButtonLink href={routes.signUp} size="lg" className="group mt-8">
            Get Started
            <ArrowRight
              aria-hidden
              className="size-4 transition-transform group-hover:translate-x-0.5 motion-reduce:transition-none"
            />
          </ButtonLink>
        </div>
      </Reveal>
    </section>
  );
}
