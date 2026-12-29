import Link from "next/link";
import { routes } from "@/navigation/routes";

/**
 * Version of the text below. Whenever its meaning changes, increase it together with
 * `CONSENT_VERSION` in `backend/app/explanation/consent.py`. Everyone is then asked again.
 */
export const AI_DISCLOSURE_VERSION = 1;

/** What people agree to before anything is sent to Anthropic. */
export function AiDisclosure() {
  return (
    <div className="space-y-4 text-pretty">
      <p>
        Explanations are written by Claude, an AI model of <strong>Anthropic</strong>. Anthropic is
        an external company in the United States, not part of TruSample. To write an explanation,
        TruSample has to send parts of your research data to it.
      </p>
      <div>
        <h3 className="font-semibold">What is sent for the findings you choose</h3>
        <ul className="mt-1.5 list-disc space-y-1 pl-5">
          <li>the names of the project and the experiment</li>
          <li>the confirmed requirements of your methodology</li>
          <li>
            the findings with their rule, column, row numbers and evidence, which{" "}
            <strong>quotes values from your dataset</strong>
          </li>
          <li>related passages from your research documents</li>
        </ul>
      </div>
      <p>
        Whole files, file names, your name and your email address are not added. If such details, or
        details about other people, are written in the data or text above, they are sent with it.
      </p>
      <p className="rounded-lg border border-warning-line bg-warning-soft px-3 py-2.5">
        Do not continue if this project contains patient identifiers or other information that
        identifies people. TruSample cannot detect or remove it.
      </p>
      <p>
        Anthropic normally deletes what it receives within 30 days, and keeps it longer in some
        cases, such as suspected misuse. It may process it outside your country.
      </p>
      <p>
        Your consent is saved with the date and applies to all explanations you request, in shared
        projects too. You can withdraw it at any time on the Account page. Nothing more is sent then,
        but what was sent before cannot be called back. See the{" "}
        <Link
          href={routes.privacy}
          target="_blank"
          className="font-semibold text-brand underline underline-offset-2"
        >
          Privacy Policy
        </Link>
        .
      </p>
    </div>
  );
}
