import { routes } from "@/navigation/routes";
import { Detail, LegalLink, LegalList, LegalPage, LegalSection } from "./legal-page";

/** Increase it whenever the meaning of the text below changes. */
const PRIVACY_VERSION = 2;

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
          This policy explains what TruSample stores, what it sends to other companies, how long it
          is kept and what you can do about it. The demo on this website is different: it runs in
          your browser and sends nothing that you enter or upload.
        </p>
      }
    >
      <LegalSection title="Who is responsible">
        <p>
          TruSample is operated by <Detail name="legalName" missing="legal name" />,{" "}
          <Detail name="postalAddress" missing="postal address" />,{" "}
          <Detail name="country" missing="country" />. You can reach us about privacy at{" "}
          <Detail name="contactEmail" missing="contact email" />.
        </p>
      </LegalSection>

      <LegalSection title="What TruSample stores">
        <LegalList>
          <li>
            <strong>Registration:</strong> your name, your email address, when the account was
            created, when you last signed in, and which version of the Terms of Service you accepted
            and when.
          </li>
          <li>
            <strong>Password:</strong> only a hash made with scrypt. The password itself is not stored,
            so we cannot tell it to you.
          </li>
          <li>
            <strong>Sign-in:</strong> hashes of the keys in your cookies and in the links we email,
            and when they expire. To stop someone from guessing passwords, sign-in attempts and
            requested emails are counted with a hash of the email address and of the IP address.
            Such a hash is not anonymous, because someone who knows an address can calculate it.
          </li>
          <li>
            <strong>Research files:</strong> the original datasets and documents you upload, with
            their file names, the text read from documents, and a prepared copy of the rows of each
            dataset, which is used to show and check them.
          </li>
          <li>
            <strong>Project information:</strong> names and descriptions of projects and experiments,
            methodology requirements, how columns were matched to them, and your decisions about
            them.
          </li>
          <li>
            <strong>Validation and reports:</strong> validation runs, findings with their evidence
            from your data, reviews, notes, explanations, feedback on them and reports.
          </li>
          <li>
            <strong>Activity and usage:</strong> what was done in a project, when and by which
            account, and how much you uploaded, validated and had explained recently, to apply the
            usage limits.
          </li>
          <li>
            <strong>AI consent:</strong> which version of the information you agreed to, when, and
            when you withdrew it.
          </li>
          <li>
            <strong>Server log:</strong> the IP address, time and address of each request, and
            technical events with random IDs instead of names.
          </li>
        </LegalList>
        <p>
          We use this to provide TruSample, to protect accounts and to keep the service working. The
          legal basis is: <Detail name="legalBasis" missing="legal basis for each use" />.
        </p>
      </LegalSection>

      <LegalSection title="Please leave out personal information">
        <p>
          TruSample checks research data. It does not need to know who the people in it are. Do not
          upload names, contact details, patient identifiers or other information that identifies
          patients or research participants, and do not put it into names, descriptions or notes.
          TruSample does not detect, remove or anonymize it.
        </p>
      </LegalSection>

      <LegalSection title="Cookies and storage in your browser">
        <LegalList>
          <li>
            <strong>trusample_session</strong> keeps you signed in, for up to 14 days or until you
            sign out.
          </li>
          <li>
            <strong>trusample_device</strong> recognizes a browser you signed in with before, for 180
            days, so that failed attempts of strangers do not lock you out.
          </li>
          <li>Your browser remembers whether you collapsed the sidebar.</li>
          <li>
            The demo keeps its data, including files you add to it, in your browser. It is deleted
            when you exit the demo. If you only close the tab, files you added stay in your browser
            until the demo is used again at least a day later.
          </li>
        </LegalList>
        <p>
          On a secure address, the names of both cookies start with <strong>__Host-</strong>. The
          application contains no advertising, tracking or analytics.
        </p>
      </LegalSection>

      <LegalSection title="AI explanations and Anthropic">
        <p>
          Validation runs on the TruSample server. Only AI explanations use an external provider: Claude, an
          AI model of Anthropic, a company in the United States. TruSample asks for your consent
          before your first request, and sends nothing without it.
        </p>
        <p>
          <strong>These are sent</strong> for the findings you choose:
        </p>
        <LegalList>
          <li>the names of the project and the experiment</li>
          <li>
            the confirmed requirements of the methodology, with the page or section they come from
          </li>
          <li>
            each finding with its title, description, rule, column, variable, row numbers and
            evidence, which quotes values from the dataset
          </li>
          <li>related passages from your research documents, with the page or section</li>
        </LegalList>
        <p>
          <strong>These are not added:</strong> whole files, file names, your name, your email
          address and your account ID. However, if names or other personal details are written in the
          values or texts above, they are sent with them.
        </p>
        <p>
          <strong>At Anthropic:</strong> according to its published information, which we checked in
          December 2026, Anthropic normally deletes requests and answers within 30 days. It can keep
          content that was flagged as a violation of its usage policy for up to 2 years, and the
          related safety scores for up to 7 years. It does not train its models with content sent
          under its commercial terms. The data can be processed in different countries and is stored
          in the United States. Read more in{" "}
          <LegalLink href="https://privacy.claude.com/en/articles/7996866">
            how long Anthropic keeps data
          </LegalLink>{" "}
          and in its{" "}
          <LegalLink href="https://www.anthropic.com/legal/commercial-terms">
            commercial terms
          </LegalLink>
          .
        </p>
        <p>
          <strong>Your consent</strong> is saved with your account, the date and the version of the
          information you saw. If that information changes, you are asked again. You can withdraw your
          consent on the <LegalLink href={routes.account}>Account page</LegalLink>. Findings that have
          not been sent yet are then not sent. What Anthropic has already received cannot be called
          back, and explanations that exist already stay in the project.
        </p>
        <p>
          The consent is personal. In a shared project, another member who has agreed can request
          explanations for the data of that project, including data that you added.
        </p>
      </LegalSection>

      <LegalSection title="Who else receives data">
        <LegalList>
          <li>
            <strong>Members of a project</strong> can see everything in it.
          </li>
          <li>
            <strong>Hosting:</strong> the server with the database and files is run by{" "}
            <Detail name="hosting" missing="hosting provider and country" />.
          </li>
          <li>
            <strong>Email:</strong> messages about your account, with your address and a link or
            notice, are delivered by{" "}
            <Detail name="emailProvider" missing="email provider and country" />.
          </li>
          <li>
            <strong>Anthropic</strong> receives what is described above, only for AI explanations.
          </li>
        </LegalList>
      </LegalSection>

      <LegalSection title="How long data is kept">
        <LegalList>
          <li>Your account and projects are kept until you delete them.</li>
          <li>A sign-up that is never confirmed expires after 7 days.</li>
          <li>
            Links in emails expire after 24 hours, and links for a new password after 1 hour.
          </li>
          <li>
            Sign-in attempts count for up to 1 hour, and usage for up to 1 day. Records of finished
            background work, which contain random IDs, are kept for 30 days.
          </li>
          <li>
            Expired records are removed by a cleanup that runs once a day while the server is
            running.
          </li>
          <li>
            Server logs are kept for <Detail name="logRetention" missing="period" />.
          </li>
          <li>
            Backups are kept for <Detail name="backupRetention" missing="period" />. Deleted data
            stays in them until they expire.
          </li>
        </LegalList>
      </LegalSection>

      <LegalSection title="Deleting data">
        <p>
          You can delete a document that no validation run refers to, and a whole project with
          everything in it. On the <LegalLink href={routes.account}>Account page</LegalLink> you can
          delete your account. This cannot be undone. It deletes:
        </p>
        <LegalList>
          <li>your registration, sign-in and consent records</li>
          <li>
            every project that only you can open, with its files, results, explanations and reports
          </li>
        </LegalList>
        <p>
          Records are deleted immediately and files shortly afterwards. If a file cannot be deleted
          then, TruSample tries again every day.
        </p>
        <p>These remain after you delete your account:</p>
        <LegalList>
          <li>
            Projects with other members stay for them, including what you added. Your work there is
            marked with a random ID, and TruSample no longer stores whose it was.
          </li>
          <li>
            Usage counts and records of finished background work, with random IDs, until they
            expire.
          </li>
          <li>Copies in server logs and backups, until they expire.</li>
          <li>
            What was sent to Anthropic, for the periods above, and emails that were already sent.
          </li>
        </LegalList>
      </LegalSection>

      <LegalSection title="How data is protected">
        <LegalList>
          <li>Every request for a project checks that you are a member of it.</li>
          <li>
            Passwords, cookie keys and email links are stored as hashes, and scripts cannot read the
            cookies.
          </li>
          <li>Repeated sign-in attempts are limited.</li>
          <li>
            The server first checks an uploaded file&apos;s type and size, and whether it is damaged.
            A separate process with a time limit then reads its contents. After that, TruSample works
            with what this process saved: the text of a document, or a prepared copy of a
            dataset&apos;s rows. Both are stored with the project and deleted with it.
          </li>
          <li>
            A public TruSample server does not start with addresses that lack HTTPS, which protects
            data on its way.
          </li>
        </LegalList>
        <p>
          TruSample itself does not encrypt stored files or the database. Whether the storage is
          encrypted depends on the hosting provider. No service can promise complete security.
        </p>
      </LegalSection>

      <LegalSection title="Your rights">
        <p>
          In TruSample you can see your name and email address, download your original files and
          reports, delete your data as described above, and withdraw your AI consent.
        </p>
        <p>
          Depending on where you live, you may also have the right to receive a copy of your
          information, to have it corrected, deleted or limited, to object to its use, and to complain
          to a data protection authority. TruSample has no button for changing your name or email
          address or for a complete copy, so please write to{" "}
          <Detail name="contactEmail" missing="contact email" />.
        </p>
      </LegalSection>

      <LegalSection title="Age and countries">
        <p>
          TruSample is meant for people aged <Detail name="minimumAge" missing="minimum age" /> or
          older in: <Detail name="servedCountries" missing="countries" />.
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
