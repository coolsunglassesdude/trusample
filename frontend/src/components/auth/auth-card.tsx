import type { ReactNode } from "react";
import { Card } from "@/components/shared/card";

interface AuthCardProps {
  title: string;
  description: string;
  /** Links to the other account screens. */
  footer: ReactNode;
  children: ReactNode;
}

export function AuthCard({ title, description, footer, children }: AuthCardProps) {
  return (
    <>
      <Card className="p-6 sm:p-8">
        <h1 className="text-2xl font-extrabold tracking-tight">{title}</h1>
        <p className="mt-1.5 mb-6 text-pretty text-muted">{description}</p>
        {children}
      </Card>
      <p className="mt-5 text-center text-muted">{footer}</p>
    </>
  );
}
