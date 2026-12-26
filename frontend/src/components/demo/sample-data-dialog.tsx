"use client";

import { FlaskConical } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/shared/button";
import { ConfirmDialog, Modal } from "@/components/shared/dialog";
import { routes } from "@/navigation/routes";
import { mockControls } from "@/services/mock";

type Reset = "restore" | "clear";

const resets: Record<Reset, { title: string; description: string; confirm: string }> = {
  restore: {
    title: "Restore sample data?",
    description:
      "Projects and changes you made in this browser will be replaced by the original samples. This cannot be undone.",
    confirm: "Restore samples",
  },
  clear: {
    title: "Clear all data?",
    description:
      "Every project in this browser will be removed so you can see the first-time experience. You can restore the samples afterwards.",
    confirm: "Clear all data",
  },
};

/** Tells viewers the data is simulated. Remove with the mock adapter once FastAPI is connected. */
export function SampleDataButton() {
  const [open, setOpen] = useState(false);
  const [pending, setPending] = useState<Reset | null>(null);
  const [resetting, setResetting] = useState(false);

  async function runReset() {
    setResetting(true);
    if (pending === "restore") await mockControls.restoreSampleData();
    else await mockControls.clearAllData();
    // A full load drops every screen's cached copy of the old data.
    window.location.assign(routes.dashboard);
  }

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="flex h-8 shrink-0 items-center gap-1.5 rounded-full border border-warning-line bg-warning-soft px-3 text-xs font-semibold text-warning hover:border-warning"
      >
        <FlaskConical aria-hidden className="size-3.5" />
        Sample data
      </button>

      <Modal
        open={open && !pending}
        onClose={() => setOpen(false)}
        title="You are viewing sample data"
        description="The TruSample backend is not connected. Projects, files and findings here are invented for demonstration, are not scientific results, and are stored only in this browser. Files you upload stay here too. CSV files are read so you can inspect them, other files are not, and none of your files can be validated yet."
      >
        <FailRequestsToggle />
        <div className="mt-5 flex flex-wrap gap-2">
          <Button onClick={() => setPending("restore")}>Restore sample data</Button>
          <Button onClick={() => setPending("clear")}>Clear all data</Button>
        </div>
      </Modal>

      <ConfirmDialog
        open={pending !== null}
        title={pending ? resets[pending].title : ""}
        description={pending ? resets[pending].description : ""}
        confirmLabel={pending ? resets[pending].confirm : ""}
        busy={resetting}
        onConfirm={runReset}
        onCancel={() => setPending(null)}
      />
    </>
  );
}

/** Rendered only while the dialog is open, so it reads storage in the browser. */
function FailRequestsToggle() {
  const [fail, setFail] = useState(() => mockControls.getFailRequests());
  return (
    <label className="flex cursor-pointer items-start gap-3 rounded-lg border border-line p-3">
      <input
        type="checkbox"
        checked={fail}
        onChange={(event) => {
          mockControls.setFailRequests(event.target.checked);
          setFail(event.target.checked);
        }}
        className="mt-0.5 size-4 accent-brand"
      />
      <span>
        <span className="block font-semibold">Make requests fail</span>
        <span className="block text-muted">
          Use this to check error messages and retry. It affects the next request.
        </span>
      </span>
    </label>
  );
}
