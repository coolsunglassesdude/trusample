import { routes } from "@/navigation/routes";
import { ContactEmail, LegalLink, LegalList, LegalPage, LegalSection } from "./legal-page";
import { operator, operatorIdentity } from "./operator";

/** Increase it whenever the meaning of the text below changes. */
const PRIVACY_VERSION = 3;

/**
 * Describes what the code does. Whoever changes what is stored, sent or deleted, or for how long,
 * must change this text too.
 */
export function PrivacyPolicy() {
  return (
    <LegalPage
      title="Privacy Policy"
      version={PRIVACY_VERSION}
      intro={
        <p>
          This policy explains what TruSample collects, who receives it, how long it is kept and
          what you can do about it. The demo is different: it runs in your browser and sends us
          nothing that you enter or upload.
        </p>
      }
    >
      <LegalSection title="Who is responsible">
        <p>
          TruSample is operated from {operator.country}.{" "}
          {operatorIdentity && `The operator is ${operatorIdentity}. `}
          For privacy questions, write to <ContactEmail />.
        </p>
      </LegalSection>

      <LegalSection title="What we collect and why">
        <LegalList>
          <li>
            <strong>Account:</strong> your name, email address, password, sign-in times and the
            terms you accepted. We use them to create your account, sign you in and email you about
            it. Your password is stored only as a hash, so we cannot read it.
          </li>
          <li>
            <strong>Datasets and research documents:</strong> the original files and their names,
            the text read from documents, and a prepared copy of each dataset&apos;s rows. We use
            them to show and check your data.
          </li>
          <li>
            <strong>Projects and experiments:</strong> names, descriptions, methodology
            requirements, matched columns and your decisions. We use them to check your data against
            your methodology.
          </li>
          <li>
            <strong>Results:</strong> validation findings with values from your data, reviews,
            notes, AI explanations, your feedback on them, and reports. We use them to show you what
            was found.
          </li>
          <li>
            <strong>Activity and usage:</strong> who did what in a project and when, and how much
            you recently uploaded, checked or had explained. We use them for the project history and
            the usage limits.
          </li>
          <li>
            <strong>Technical information:</strong> the server log holds the IP address, time and
            address of each request. Sign-in attempts and requested emails are counted with hashes
            of your email and IP address, which are not anonymous. We use this to find errors and
            protect accounts.
          </li>
          <li>
            <strong>AI consent:</strong> which text you agreed to, when, and when you withdrew it.
            We use it to respect your choice.
          </li>
        </LegalList>
        {operator.legalBasis && <p>The legal basis for these uses is: {operator.legalBasis}</p>}
      </LegalSection>

      <LegalSection title="Please leave out personal information">
        <p>
          Do not upload or enter names, contact details, patient identifiers or anything else that
          identifies patients or research participants. TruSample does not detect, remove or
          anonymize it.
        </p>
      </LegalSection>

      <LegalSection title="Cookies and browser storage">
        <LegalList>
          <li>
            <strong>trusample_session</strong> keeps you signed in, for up to 14 days or until you
            sign out.
          </li>
          <li>
            <strong>trusample_device</strong> recognizes your browser for 180 days, so that failed
            attempts of strangers do not lock you out.
          </li>
          <li>Your browser also remembers whether you collapsed the sidebar.</li>
          <li>
            The demo keeps its data in your browser and deletes it when you exit. If you only close
            the tab, files you added stay until the demo is used again at least a day later.
          </li>
        </LegalList>
        <p>
          On a secure address, both cookie names start with <strong>__Host-</strong>. TruSample
          contains no advertising, tracking or analytics.
        </p>
      </LegalSection>

      <LegalSection title="Who receives information">
        <LegalList>
          <li>
            <strong>Members of a project</strong> can see everything in it.
          </li>
          <li>
            <strong>Hosting provider:</strong> it runs the server and stores the website, database
            and files.
            {operator.hosting && ` It is ${operator.hosting}.`}
          </li>
          <li>
            <strong>Email provider:</strong> emails about your account are delivered by{" "}
            {operator.emailProvider}. It receives your email address and the message, but not
            your name or anything from your projects.
          </li>
          <li>
            <strong>Anthropic</strong>, a company in the United States, receives parts of your
            research data if you use AI explanations.
          </li>
        </LegalList>
      </LegalSection>

      <LegalSection title="AI explanations and Anthropic">
        <p>
          Validation runs on the TruSample server. AI explanations are written by Claude, an AI
          model of Anthropic. TruSample asks for your consent first and sends nothing without it.
        </p>
        <p>For the findings you choose, TruSample sends:</p>
        <LegalList>
          <li>the names of the project and the experiment</li>
          <li>confirmed methodology requirements, with their page or section</li>
          <li>the findings, including row numbers and values quoted from your dataset</li>
          <li>related passages from your research documents, with their page or section</li>
        </LegalList>
        <p>
          It does not add whole files, file names, your name, your email address or your account ID.
          Personal details written in the texts or values above are sent with them.
        </p>
        <p>
          You can withdraw your consent on the{" "}
          <LegalLink href={routes.account}>Account page</LegalLink>. Nothing more is then sent, but
          what Anthropic has received cannot be called back, and existing explanations stay in the
          project. In a shared project, another member who has agreed can request explanations that
          include data you added.
        </p>
      </LegalSection>

      <LegalSection title="Other countries">
        <p>
          TruSample is operated from {operator.country}. Resend and Anthropic store data in
          the United States, and Anthropic can process it in other countries too. Where the database
          and files are stored depends on the hosting provider.
        </p>
        {operator.transferSafeguards && <p>{operator.transferSafeguards}</p>}
      </LegalSection>

      <LegalSection title="How long information is kept">
        <LegalList>
          <li>
            <strong>Account and projects:</strong> until you delete them.
          </li>
          <li>
            <strong>Sign-ups that are not confirmed:</strong> 7 days.
          </li>
          <li>
            <strong>Links in emails:</strong> 24 hours, or 1 hour for a new password.
          </li>
          <li>
            <strong>Counted sign-in attempts and emails:</strong> 1 hour.
          </li>
          <li>
            <strong>Usage counts:</strong> 1 day.
          </li>
          <li>
            <strong>Records of finished background work, with random IDs:</strong> 30 days.
          </li>
          {operator.logRetention && (
            <li>
              <strong>Server logs:</strong> {operator.logRetention}.
            </li>
          )}
          {operator.backupRetention && (
            <li>
              <strong>Backups:</strong> {operator.backupRetention}.
            </li>
          )}
          <li>
            <strong>Emails at Resend:</strong> 30 days.
          </li>
          <li>
            <strong>Data at Anthropic:</strong> normally up to 30 days. Content flagged as misuse
            can be kept for up to 2 years, and its safety scores for up to 7 years. Anthropic does
            not train its models with it.
          </li>
        </LegalList>
        <p>
          A daily cleanup removes expired records from the database. It does not cover server logs
          or backups, so data can stay in them for longer.
        </p>
        <p>
          The information about Resend and Anthropic comes from their own pages, checked in December
          2026:{" "}
          <LegalLink href="https://resend.com/docs/knowledge-base/account-quotas-and-limits">
            how long Resend keeps emails
          </LegalLink>
          ,{" "}
          <LegalLink href="https://privacy.claude.com/en/articles/7996866">
            how long Anthropic keeps data
          </LegalLink>{" "}
          and{" "}
          <LegalLink href="https://www.anthropic.com/legal/commercial-terms">
            Anthropic&apos;s commercial terms
          </LegalLink>
          .
        </p>
      </LegalSection>

      <LegalSection title="Deleting your data">
        <p>
          You can delete documents that no validation run uses, whole projects, and your account on
          the{" "}
          <LegalLink href={routes.account}>Account page</LegalLink>. Deleting your account also
          deletes every project that only you can open. This cannot be undone.
        </p>
        <p>
          Records are deleted from the database immediately and files shortly afterwards. These
          remain:
        </p>
        <LegalList>
          <li>
            shared projects, including what you added, marked with a random ID instead of your name
          </li>
          <li>
            counted attempts, usage counts and records of background work, until they expire
          </li>
          <li>copies in server logs and backups, which TruSample itself does not remove</li>
          <li>what Resend and Anthropic have already received, for the periods above</li>
        </LegalList>
      </LegalSection>

      <LegalSection title="How data is protected">
        <LegalList>
          <li>Only members of a project can open it.</li>
          <li>Passwords, cookie keys and email links are stored as hashes.</li>
          <li>Repeated sign-in attempts are limited.</li>
          <li>
            Every upload is read in a separate process with a time limit. TruSample then works with
            the saved text or prepared copy, and the original file stays unchanged.
          </li>
          <li>A public TruSample server only starts with HTTPS addresses.</li>
        </LegalList>
        <p>
          TruSample itself does not encrypt stored files or the database. Whether the storage is
          encrypted depends on the hosting provider. No service can promise complete security.
        </p>
      </LegalSection>

      <LegalSection title="Your rights">
        <p>In TruSample you can:</p>
        <LegalList>
          <li>see your name and email address</li>
          <li>download your original files and reports</li>
          <li>delete your projects and your account</li>
          <li>withdraw your AI consent</li>
        </LegalList>
        <p>
          For anything else, such as correcting your name, getting a copy of your information or
          making a complaint, write to <ContactEmail />. Please use the email address
          of your account. We may have to check that the account is yours.
        </p>
        <p>
          The law may give you further rights.
        </p>
      </LegalSection>

      <LegalSection title="Age and availability">
        <p>
          You must be at least {operator.minimumAge} years old to use TruSample. Anyone
          younger may not create or use an account. You confirm your age when you sign up, but
          TruSample does not check it. If you believe that someone younger has an account, write
          to <ContactEmail />.
        </p>
        <p>
          At first, TruSample is only offered in {operator.servedCountries}.
        </p>
      </LegalSection>

      <LegalSection title="Changes">
        <p>
          The current policy is always on this page, with its version and date. If we change what is
          sent to Anthropic, TruSample asks for your consent again.
        </p>
      </LegalSection>
    </LegalPage>
  );
}
