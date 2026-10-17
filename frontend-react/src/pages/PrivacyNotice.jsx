import { Link } from "react-router-dom";
import { ShieldCheck } from "lucide-react";
import { CONSENT_VERSION } from "../lib/api";

// Plain-language privacy notice shown before intake (DPDP Act 2023: notice before consent).
// Replace the bracketed clinic details before real use, and have it reviewed by a lawyer.
export default function PrivacyNotice() {
  return (
    <div className="min-h-screen bg-slate-100 flex justify-center py-10 px-4">
      <div className="w-full max-w-2xl bg-white rounded-2xl shadow-lg p-8 text-sm text-slate-700 space-y-4">
        <div className="flex items-center gap-2">
          <ShieldCheck className="text-blue-800" size={26} />
          <h1 className="text-2xl font-bold text-blue-900">Privacy notice</h1>
        </div>
        <p className="text-xs text-slate-500">Version {CONSENT_VERSION}</p>

        <Section title="Who we are">
          This service is run by [clinic name, address, contact email]. We are responsible for your data
          (the &ldquo;data fiduciary&rdquo; under India&rsquo;s Digital Personal Data Protection Act, 2023).
        </Section>

        <Section title="What we collect">
          Your name, age, gender and phone number; the symptoms, medical history and medicines you enter; and any lab
          reports you upload (the file and the text read from it).
        </Section>

        <Section title="Why we use it">
          Only to prepare your consultation: the system reads your reports and prepares a <strong>draft</strong> of
          notes, medicines and diet advice for a doctor. <strong>A registered doctor reviews and approves everything</strong>{" "}
          before you see it. We do not sell your data or use it for advertising.
        </Section>

        <Section title="AI processing">
          The draft is written with the help of an AI service (Google Gemini). Before anything is sent, your name, phone
          number, email and ID numbers are removed; only medical details, age and sex are sent. The AI never talks to
          you directly and cannot prescribe.
        </Section>

        <Section title="Who can see it">
          Only the clinic&rsquo;s doctors and administrators, after logging in. Every access is recorded in an audit log.
          Uploaded files are stored encrypted.
        </Section>

        <Section title="How long we keep it">
          [For example: for as long as needed for your care and as required by medical record-keeping rules.] You can
          ask us to delete your data at any time (see below).
        </Section>

        <Section title="Your rights">
          You can ask what data we hold, ask us to correct or delete it, withdraw your consent, and complain to us or to
          the Data Protection Board of India. Contact [grievance officer name and email] with your reference number.
        </Section>

        <div className="pt-2">
          <Link to="/" className="text-blue-800 text-xs font-semibold hover:underline">
            &larr; Back to Patient Intake
          </Link>
        </div>
      </div>
    </div>
  );
}

function Section({ title, children }) {
  return (
    <div>
      <h2 className="font-semibold text-blue-900 mb-0.5">{title}</h2>
      <p>{children}</p>
    </div>
  );
}
