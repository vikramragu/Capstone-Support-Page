/** Staff sign-in: one shared password (architecture.md 3). Built in the design's style. */
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Button, Card, Icon, cx } from "../components/ui";
import { api, ApiError, CLOUDFLARE_STAFF, session } from "../lib/api";

export function PasswordForm({ onDone }: { onDone: () => void }) {
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!password) return setError("Enter the staff password");
    setBusy(true);
    setError(null);
    try {
      const out = await api<{ token: string }>("/staff/login", { method: "POST", json: { password } });
      session.set(out.token);
      onDone();
    } catch (err) {
      setError(
        err instanceof ApiError && err.status === 429
          ? "Too many attempts – try again in a few minutes"
          : err instanceof ApiError && err.status === 401
            ? "Wrong password"
            : err instanceof ApiError
              ? err.message
              : "Something went wrong. Please try again.",
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="w-full flex flex-col gap-gutter-md text-left">
      <div className="flex flex-col gap-gutter-xs">
        <label htmlFor="staff-password" className="font-label text-label-md text-on-surface">
          Team password
        </label>
        <div className="relative">
          <input
            id="staff-password"
            type={show ? "text" : "password"}
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className={cx(
              "w-full rounded border bg-surface px-gutter-md py-gutter-sm pr-10 font-body text-body-md text-on-surface focus:border-primary focus:ring-1 focus:ring-primary",
              error ? "border-error" : "border-outline-variant",
            )}
            aria-invalid={!!error}
            aria-describedby={error ? "login-error" : undefined}
          />
          <button
            type="button"
            onClick={() => setShow((v) => !v)}
            aria-label={show ? "Hide password" : "Show password"}
            className="absolute right-2 top-1/2 -translate-y-1/2 text-on-surface-variant hover:text-on-surface"
          >
            <Icon name={show ? "visibility_off" : "visibility"} className="text-title-md" />
          </button>
        </div>
        {error && (
          <span id="login-error" role="alert" className="font-body text-body-sm text-error">
            {error}
          </span>
        )}
      </div>
      <Button type="submit" variant="primary" icon="login" busy={busy} className="w-full">
        Sign in
      </Button>
    </form>
  );
}

export default function Login() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const next = params.get("next") || "/staff";
  if (CLOUDFLARE_STAFF) {
    // Sign-in is Cloudflare Access's email PIN page, which guards /staff itself.
    window.location.replace(next.startsWith("/staff") ? next : "/staff");
    return null;
  }
  return (
    <div className="min-h-screen flex items-center justify-center p-gutter-md">
      <div className="w-full max-w-sm flex flex-col gap-gutter-md">
        <Card className="p-gutter-xl flex flex-col items-center gap-gutter-md text-center">
          <div className="flex flex-col">
            <span className="font-headline text-headline-sm text-on-surface">Investment Support Desk</span>
            <span className="font-body text-body-sm text-on-surface-variant">Staff area</span>
          </div>
          <PasswordForm onDone={() => navigate(next.startsWith("/") ? next : "/staff", { replace: true })} />
        </Card>
        <p className="font-body text-body-sm text-on-surface-variant text-center">
          For Groww support and product staff. Investors can use the chat without signing in.{" "}
          <Link to="/" className="text-primary hover:underline">
            Go to Ask the Agent
          </Link>
        </p>
      </div>
    </div>
  );
}
