import { routes } from "@/navigation/routes";
import { ContactEmail, LegalLink, LegalList, LegalPage, LegalSection } from "./legal-page";
import { operator, operatorIdentity } from "./operator";

/**
 * Version of the text below. Whenever its meaning changes, increase it together with
 * `TERMS_VERSION` in `backend/app/accounts/service.py`, which records who accepted which one.
 */
export const TERMS_VERSION = 2;

export function TermsOfService() {
  return (
    <LegalPage
      title="Terms of Service"
      version={TERMS_VERSION}
      intro={
        <p>
          These terms apply when you use TruSample. You accept them when you create an account.
          The{" "}
          <LegalLink href={routes.privacy}>Privacy Policy</LegalLink> explains how personal
          information is handled.
        </p>
      }
    >
      <LegalSection title="Who provides TruSample">
        <p>
          TruSample is operated from {operator.country}.{" "}
          {operatorIdentity && `The operator is ${operatorIdentity}. `}
          It was developed by its founder. The operator is responsible for the service.
        </p>
      </LegalSection>

      <LegalSection title="What TruSample does">
        <p>TruSample helps researchers assess how reliable their data is. It:</p>
        <LegalList>
          <li>checks datasets automatically, against general rules and your confirmed
          methodology</li>
          <li>explains findings with AI, if you agree to it</li>
          <li>creates reports of the results</li>
        </LegalList>
      </LegalSection>

      <LegalSection title="Who can use it">
        <LegalList>
          <li>
            You must be at least {operator.minimumAge} years old. Anyone younger may not
            create or use an account.
          </li>
          <li>
            At first, TruSample is only offered in {operator.servedCountries}.
          </li>
        </LegalList>
      </LegalSection>

      <LegalSection title="Your account">
        <LegalList>
          <li>Use an email address that belongs to you, and confirm it.</li>
          <li>Keep your password secret.</li>
          <li>
            You are responsible for what happens with your account. Tell us if someone else has used
            it.
          </li>
        </LegalList>
      </LegalSection>

      <LegalSection title="Your research data">
        <LegalList>
          <li>
            Your data stays yours. We may store and process it only as needed to provide TruSample
            to you and the members of your projects.
          </li>
          <li>
            You must have the right to upload it, including any permissions, ethics approvals and
            agreements it needs.
          </li>
          <li>
            Do not upload information that identifies patients or research participants, such as
            names, contact details or record numbers.
          </li>
          <li>
            Always keep your own copy of your files and reports. TruSample is not a backup, and what
            you delete cannot be restored.
          </li>
        </LegalList>
      </LegalSection>

      <LegalSection title="Acceptable use">
        <p>You may not:</p>
        <LegalList>
          <li>break the law or violate the rights of others</li>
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

      <LegalSection title="Limits of the results">
        <LegalList>
          <li>
            Findings and AI explanations can be wrong or incomplete. A check without findings does
            not prove that data is correct.
          </li>
          <li>AI explanations are not guaranteed to be scientifically accurate.</li>
          <li>
            Review every finding and recommendation yourself before you rely on it. You decide what
            to change.
          </li>
          <li>
            TruSample does not replace professional scientific judgement. It gives no medical, legal
            or other professional advice.
          </li>
        </LegalList>
      </LegalSection>

      <LegalSection title="AI consent">
        <p>
          AI explanations need your consent, because parts of your data are sent to Anthropic. You
          can withdraw it at any time on the <LegalLink href={routes.account}>Account
          page</LegalLink>. Everything else works without it.
        </p>
      </LegalSection>

      <LegalSection title="Availability and changes">
        <p>
          We do not promise that TruSample is always available or free of errors. There are limits
          on file sizes, storage, validation runs and explanations. We may change, limit or end the
          service or parts of it. The current terms are always on this page, with their version and
          date.
        </p>
      </LegalSection>

      <LegalSection title="Ending your account">
        <p>
          You can delete your account at any time on the{" "}
          <LegalLink href={routes.account}>Account page</LegalLink>. Projects that only you can open
          are deleted with it. Shared projects stay for the other members. The{" "}
          <LegalLink href={routes.privacy}>Privacy Policy</LegalLink> lists what remains.
        </p>
        <p>
          We may restrict or end your access if you seriously or repeatedly violate these terms, if
          you are younger than {operator.minimumAge}, if the law requires it, or to protect
          the service or other people.
        </p>
      </LegalSection>

      <LegalSection title="Liability">
        <p>
          As far as the law allows, TruSample is provided as it is, without warranties, and we are
          not liable for lost data, for decisions based on its results, or for indirect damage.
          Rights that the law does not allow to be limited stay in force.
        </p>
      </LegalSection>

      <LegalSection title="Governing law">
        <p>
          {operator.governingLaw} applies to these terms.
        </p>
      </LegalSection>

      <LegalSection title="Contact and support">
        <p>
          For help, for privacy questions, or if you think we ended your access by mistake, write
          to{" "}
          <ContactEmail />.
        </p>
      </LegalSection>
    </LegalPage>
  );
}
