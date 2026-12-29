import { routes } from "@/navigation/routes";
import { Detail, LegalLink, LegalList, LegalPage, LegalSection } from "./legal-page";

/**
 * Version of the text below. Whenever its meaning changes, increase it together with
 * `TERMS_VERSION` in `backend/app/accounts/service.py`, which records who accepted which one.
 */
export const TERMS_VERSION = 1;

export function TermsOfService() {
  return (
    <LegalPage
      title="Terms of Service"
      version={TERMS_VERSION}
      intro={
        <p>
          These terms apply when you use TruSample. You accept them when you create an account. How
          personal information is handled is described in the{" "}
          <LegalLink href={routes.privacy}>Privacy Policy</LegalLink>.
        </p>
      }
    >
      <LegalSection title="Who provides TruSample">
        <p>
          TruSample is provided by <Detail name="legalName" missing="legal name" />,{" "}
          <Detail name="postalAddress" missing="postal address" />,{" "}
          <Detail name="country" missing="country" />. Contact and support:{" "}
          <Detail name="contactEmail" missing="contact email" />.
        </p>
      </LegalSection>

      <LegalSection title="Your account">
        <LegalList>
          <li>
            You must be at least <Detail name="minimumAge" missing="minimum age" /> years old.
          </li>
          <li>Use an email address that belongs to you, and keep your password secret.</li>
          <li>
            You are responsible for what happens with your account. Tell us if someone else has used
            it.
          </li>
        </LegalList>
      </LegalSection>

      <LegalSection title="Acceptable use">
        <p>You may not:</p>
        <LegalList>
          <li>break the law or violate the rights of others with TruSample</li>
          <li>upload data that you are not allowed to use or share</li>
          <li>
            upload information that identifies patients or research participants, such as names,
            contact details or record numbers
          </li>
          <li>upload malware, or try to open accounts or projects of others</li>
          <li>get around the usage limits, or disturb or overload the service</li>
          <li>
            use AI explanations against the{" "}
            <LegalLink href="https://www.anthropic.com/legal/aup">
              usage policy of Anthropic
            </LegalLink>
          </li>
        </LegalList>
      </LegalSection>

      <LegalSection title="Your data stays yours">
        <p>
          You keep all rights to the files and other content you add. You allow us to store, read and
          process them only as needed to provide TruSample to you and the members of your projects.
          This includes sending parts to Anthropic for AI explanations, only after consent.
        </p>
        <p>
          You are responsible for having the permissions, ethics approvals and agreements that your
          data needs, also for AI explanations and for sharing a project.
        </p>
      </LegalSection>

      <LegalSection title="Keep your own originals">
        <p>
          TruSample is not a backup or an archive. Always keep your own copy of every original file
          and of reports you need. What you delete cannot be restored in TruSample.
        </p>
      </LegalSection>

      <LegalSection title="Validation results">
        <p>
          TruSample checks data against general rules and the requirements that you confirmed. It can
          miss problems and report things that are correct. A run without findings does not prove that
          data is correct. You decide what a finding means and what to change.
        </p>
      </LegalSection>

      <LegalSection title="AI explanations">
        <LegalList>
          <li>
            They are written by Claude, an AI model of Anthropic, and can be wrong or incomplete, even
            when they sound certain.
          </li>
          <li>
            Do not rely on facts in them without checking them independently, and do not use them as
            the only reason for a decision.
          </li>
          <li>They are not medical, legal or other professional advice.</li>
          <li>
            They need your consent, which you can withdraw on the{" "}
            <LegalLink href={routes.account}>Account page</LegalLink>.
          </li>
        </LegalList>
      </LegalSection>

      <LegalSection title="Availability">
        <p>
          We do not promise that TruSample is always available or free of errors. There are limits on
          file sizes, storage, validation runs and explanations. We may change, limit or end the
          service or parts of it. AI explanations also depend on Anthropic.
        </p>
      </LegalSection>

      <LegalSection title="Suspension and termination">
        <p>
          We may restrict or end your access if you seriously or repeatedly violate these terms, if
          the law requires it, or if it is necessary to protect the service or other people. You can
          contact us if you think this was a mistake.
        </p>
      </LegalSection>

      <LegalSection title="Deleting your account">
        <p>
          You can stop using TruSample at any time and delete your account on the{" "}
          <LegalLink href={routes.account}>Account page</LegalLink>. Projects that only you can open
          are deleted with it. Shared projects stay for the other members, including what you added.
          This cannot be undone, so download what you need first. The{" "}
          <LegalLink href={routes.privacy}>Privacy Policy</LegalLink> lists what remains and for how
          long.
        </p>
      </LegalSection>

      <LegalSection title="Disclaimers and liability">
        <p>
          As far as the law allows, TruSample is provided as it is, without warranties, and we are not
          liable for lost data, for research or business decisions based on its results, or for
          indirect damage. Nothing in these terms limits rights or liability that the law does not
          allow to be limited.
        </p>
      </LegalSection>

      <LegalSection title="Changes and applicable law">
        <p>
          The current terms are always on this page, with their version and date. The applicable law
          is: <Detail name="governingLaw" missing="governing law" />. Mandatory rights of the country
          where you live stay in force.
        </p>
      </LegalSection>
    </LegalPage>
  );
}
