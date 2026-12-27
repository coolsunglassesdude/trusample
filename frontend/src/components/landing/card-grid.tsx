import type { LucideIcon } from "lucide-react";
import { FramedIcon } from "./framed-icon";
import { Reveal } from "./reveal";

export interface GridCard {
  icon: LucideIcon;
  title: string;
  description: string;
}

/** Cards of equal size, two to a row where there is room. */
export function CardGrid({ cards }: { cards: GridCard[] }) {
  return (
    <ul className="grid gap-5 sm:auto-rows-fr sm:grid-cols-2 sm:gap-6">
      {cards.map((card, index) => (
        <Reveal as="li" key={card.title} index={index % 2}>
          <article className="group h-full rounded-2xl border border-line bg-white p-7 shadow-xs transition-[translate,box-shadow,border-color] duration-300 hover:-translate-y-1 hover:border-mint hover:shadow-lg hover:shadow-brand/10 motion-reduce:transition-none motion-reduce:hover:translate-y-0 sm:p-8">
            <FramedIcon icon={card.icon} />
            <h3 className="mt-6 text-lg font-bold">{card.title}</h3>
            <p className="mt-2 text-base text-pretty text-muted">{card.description}</p>
          </article>
        </Reveal>
      ))}
    </ul>
  );
}
