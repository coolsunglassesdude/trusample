import type { ReactNode } from "react";
import { AuthNotice } from "@/components/auth/auth-notice";
import { EndDemo } from "@/components/demo/end-demo";
import { Logo } from "@/components/shared/logo";

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <main className="flex min-h-dvh flex-col items-center px-4 py-10 sm:justify-center">
      <EndDemo />
      <Logo className="mb-8 h-12" />
      <div className="w-full max-w-md">
        <AuthNotice />
        {children}
      </div>
    </main>
  );
}
