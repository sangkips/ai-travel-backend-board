import { useMutation } from "@apollo/client/react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { errorMessage } from "@/errors";
import { graphql } from "@/gql";
import { useAuth } from "./AuthProvider";

const LoginDocument = graphql(`
  mutation Login($data: LoginInput!) {
    login(data: $data) {
      accessToken
    }
  }
`);

export function SignInPage() {
  const { signIn } = useAuth();
  const navigate = useNavigate();
  const [login, { loading }] = useMutation(LoginDocument);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState({ email: "", password: "" });

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    try {
      const { data } = await login({ variables: { data: form } });
      if (data) {
        signIn(data.login.accessToken);
        void navigate("/");
      }
    } catch (failure) {
      setError(errorMessage(failure));
    }
  }

  return (
    <form onSubmit={submit} className="mx-auto flex max-w-sm flex-col gap-3">
      <h1 className="text-xl font-semibold">Sign in</h1>
      {error && (
        <p role="alert" className="rounded bg-avoid-50 px-3 py-2 text-avoid">
          {error}
        </p>
      )}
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
        Password
        <input
          type="password"
          required
          value={form.password}
          onChange={(e) => setForm({ ...form, password: e.target.value })}
          className="rounded-md border border-line bg-card px-2 py-1"
        />
      </label>
      <button type="submit" disabled={loading} className="rounded bg-forest-900 px-3 py-2 text-white">
        Sign in
      </button>
      <p className="text-sm">
        New here?{" "}
        <Link to="/sign-up" className="underline">
          Sign up
        </Link>
      </p>
    </form>
  );
}
