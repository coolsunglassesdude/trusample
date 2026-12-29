import Link from "next/link";
import { Logo } from "@/components/shared/logo";
import { routes } from "@/navigation/routes";
import { sectionLinks } from "./landing-links";

interface FooterItem {
  label: string;
  /** Left out while the page does not exist. The item then shows as text, not as a dead link. */
  href?: string;
}

const [features, howItWorks, whyTruSample, faq] = sectionLinks.map(({ id, label }) => ({
  label,
  href: `#${id}`,
}));

const columns: { title: string; items: FooterItem[] }[] = [
  { title: "Product", items: [features, howItWorks, whyTruSample] },
  { title: "Resources", items: [faq, { label: "Documentation" }, { label: "Support" }] },
  {
    title: "Account",
    items: [
      { label: "Sign In", href: routes.signIn },
      { label: "Get Started", href: routes.signUp },
    ],
  },
  {
    title: "Legal",
    items: [
      { label: "Privacy Policy", href: routes.privacy },
      { label: "Terms of Service", href: routes.terms },
    ],
  },
];

export function LandingFooter() {
  return (
    <footer className="border-t border-line">
      <div className="mx-auto max-w-7xl px-5 pt-14 pb-10 sm:px-8">
        <Logo className="h-10" />
        <p className="mt-4 max-w-sm text-base text-pretty text-muted">
          Making scientific research data more reliable through validation and AI-powered insights.
        </p>
        <nav
          aria-label="Footer"
          className="mt-12 grid grid-cols-2 gap-x-6 gap-y-10 md:grid-cols-4"
        >
          {columns.map(({ title, items }) => (
            <div key={title}>
              <h2 className="font-bold">{title}</h2>
              <ul className="mt-4 space-y-3 text-muted">
                {items.map((item) => (
                  <li key={item.label}>
                    <FooterLink {...item} />
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </nav>
        <p className="mt-14 border-t border-line pt-6 text-[13px] text-muted">
          © 2026 TruSample. All rights reserved.
        </p>
      </div>
    </footer>
  );
}

function FooterLink({ label, href }: FooterItem) {
  if (!href) {
    return (
      <span>
        {label} <span className="block text-xs">Coming soon</span>
      </span>
    );
  }
  const className = "transition-colors hover:text-brand";
  // A plain link lets the browser scroll smoothly to a section of this page.
  return href.startsWith("#") ? (
    <a href={href} className={className}>
      {label}
    </a>
  ) : (
    <Link href={href} className={className}>
      {label}
    </Link>
  );
}
