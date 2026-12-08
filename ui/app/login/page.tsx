import { configured } from "@/lib/session";
import { LoginForm } from "./form";

export const metadata = { title: "Sign in · Scriba" };
export const dynamic = "force-dynamic";

export default function LoginPage() {
  return (
    <main className="login">
      <h1>Scriba</h1>
      <p className="muted">Invoice extraction with human review.</p>
      {configured() ? (
        <LoginForm />
      ) : (
        <p className="error">Sign-in is not configured. Set ADMIN_PASSWORD and API_TOKEN, then restart.</p>
      )}
    </main>
  );
}
