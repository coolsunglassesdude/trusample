"use client";

import { Eye, EyeOff } from "lucide-react";
import { useState } from "react";
import { IconButton } from "@/components/shared/button";
import { Field, TextInput } from "@/components/shared/form";

/** Working minimum until the backend sets its own rule. */
const MIN_PASSWORD_LENGTH = 8;

/** Catches slips only. Whether an address exists is for the verification email to show. */
export function findEmailError(email: string): string | undefined {
  if (!email.trim()) return "Enter your email address.";
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
    return "Enter a full email address, such as name@example.org.";
  }
}

export function findNewPasswordError(password: string): string | undefined {
  if (!password) return "Choose a password.";
  if (password.length < MIN_PASSWORD_LENGTH) {
    return `Use at least ${MIN_PASSWORD_LENGTH} characters.`;
  }
}

interface AuthFieldProps {
  value: string;
  onChange: (value: string) => void;
  error?: string;
}

export function EmailField({ value, onChange, error }: AuthFieldProps) {
  return (
    <Field label="Email address" error={error}>
      {(control) => (
        <TextInput
          {...control}
          type="email"
          autoComplete="email"
          value={value}
          onChange={(event) => onChange(event.target.value)}
        />
      )}
    </Field>
  );
}

export function PasswordField({
  value,
  onChange,
  error,
  label = "Password",
  isNew = false,
}: AuthFieldProps & { label?: string; isNew?: boolean }) {
  const [visible, setVisible] = useState(false);
  const Icon = visible ? EyeOff : Eye;
  return (
    <Field
      label={label}
      error={error}
      hint={isNew ? `At least ${MIN_PASSWORD_LENGTH} characters.` : undefined}
    >
      {(control) => (
        <div className="relative">
          <TextInput
            {...control}
            type={visible ? "text" : "password"}
            autoComplete={isNew ? "new-password" : "current-password"}
            autoCapitalize="none"
            spellCheck={false}
            value={value}
            onChange={(event) => onChange(event.target.value)}
            className="pr-11"
          />
          <IconButton
            label={visible ? "Hide password" : "Show password"}
            onClick={() => setVisible(!visible)}
            className="absolute top-0.5 right-0.5"
          >
            <Icon aria-hidden className="size-4" />
          </IconButton>
        </div>
      )}
    </Field>
  );
}
