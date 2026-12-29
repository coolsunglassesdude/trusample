import type { AuthService } from "../contracts";
import { ServiceError } from "../errors";

/**
 * NOT SIMULATED. Pretending to sign someone in would be misleading, so every call is refused.
 * Nothing that was typed is read, stored or sent.
 */
const refuse = (message: string) => async () => {
  throw new ServiceError("unavailable", message);
};

export const mockAuth: AuthService = {
  available: false,
  signIn: refuse("Sign-in is not available yet. You are not signed in."),
  signUp: refuse("Sign-up is not available yet. No account was created."),
  signOut: refuse("Sign-out is not available here. You are not signed in."),
  requestPasswordReset: refuse("Password reset is not available yet. No email was sent."),
  resendVerification: refuse("Email delivery is not available yet. No email was sent."),
  confirmEmail: refuse("Accounts are not available here. Nothing was confirmed."),
  resetPassword: refuse("Accounts are not available here. No password was changed."),
  getAccount: refuse("Accounts are not available here. You are not signed in."),
  deleteAccount: refuse("Accounts are not available here. Nothing was deleted."),
};
