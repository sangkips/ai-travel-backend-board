import { useMutation } from "@apollo/client/react";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { errorMessage } from "@/errors";
import { graphql } from "@/gql";
import { useAuth } from "./AuthProvider";

const SignUpDocument = graphql(`
  mutation SignUp($data: SignUpInput!) {
    signUp(data: $data) {
      accessToken
    }
  }
`);

// The API's rule (api/src/schemas/auth.py); checked here first so the form can say so without a round trip.
const MIN_PASSWORD_LENGTH = 8;

const ROLES = [
  { value: "TOURIST", label: "Tourist" },
  { value: "TOUR_GUIDE", label: "Tour Guide" },
  { value: "DRIVER", label: "Driver" },
] as const;

export function SignUpPage() {
  const { signIn } = useAuth();
  const navigate = useNavigate();
  const [signUp, { loading }] = useMutation(SignUpDocument);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState({
    name: "",
    email: "",
    role: "TOURIST" as (typeof ROLES)[number]["value"],
    password: "",
  });

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    if ([...form.password].length < MIN_PASSWORD_LENGTH) {
      // Characters, not UTF-16 units, as the API (Python len) counts them.
      setError(`Password must be at least ${MIN_PASSWORD_LENGTH} characters`);
      return;
    }
    try {
      const { data } = await signUp({ variables: { data: form } });
      if (data) {
        signIn(data.signUp.accessToken);
        void navigate("/");
      }
    } catch (failure) {
      setError(errorMessage(failure));
    }
  }

  return (
    <form onSubmit={submit} className="mx-auto flex max-w-sm flex-col gap-3">
      <h1 className="text-xl font-semibold">Sign up</h1>
      {error && (
        <p role="alert" className="rounded bg-avoid-50 px-3 py-2 text-avoid">
          {error}
        </p>
      )}
      <label className="flex flex-col gap-1">
        Name
        <input
          required
          value={form.name}
          onChange={(e) => setForm({ ...form, name: e.target.value })}
          className="rounded-md border border-line bg-card px-2 py-1"
        />
      </label>
      <label className="flex flex-col gap-1">
        Email
        <input
          type="email"
          required
          value={form.email}
          onChange={(e) => setForm({ ...form, email: e.target.value })}
          className="rounded-md border border-line bg-card px-2 py-1"
        />
      </label>
      <label className="flex flex-col gap-1">
        I am a
        <select
          value={form.role}
          onChange={(e) => setForm({ ...form, role: e.target.value as typeof form.role })}
          className="rounded-md border border-line bg-card px-2 py-1"
        >
          {ROLES.map((r) => (
            <option key={r.value} value={r.value}>
              {r.label}
            </option>
          ))}
        </select>
      </label>
      <label className="flex flex-col gap-1">
        Password
        <input
          type="password"
          required
          value={form.password}
          onChange={(e) => setForm({ ...form, password: e.target.value })}
          aria-describedby="password-hint"
          className="rounded-md border border-line bg-card px-2 py-1"
        />
      </label>
      <p id="password-hint" className="-mt-2 text-xs text-muted">
        At least {MIN_PASSWORD_LENGTH} characters
      </p>
      <button type="submit" disabled={loading} className="rounded bg-forest-900 px-3 py-2 text-white">
        Sign up
      </button>
    </form>
  );
}
