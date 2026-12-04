import { screen } from "@testing-library/react";
import { HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { api, server } from "@/test/server";
import { renderApp } from "@/test/renderApp";

const amina = { id: "u1", name: "Amina Otieno", role: "TOURIST", isModerator: false };

describe("signing up", () => {
  it("signs you in and shows your name", async () => {
    server.use(
      api.mutation("SignUp", ({ variables }) =>
        HttpResponse.json(
          variables.data.email === "amina@example.com"
            ? { data: { signUp: { accessToken: "token-1" } } }
            : { errors: [{ message: "unexpected sign-up" }] },
        ),
      ),
      api.query("Me", ({ request }) =>
        HttpResponse.json({
          data: { me: request.headers.get("authorization") === "Bearer token-1" ? amina : null },
        }),
      ),
    );
    const { user } = renderApp("/sign-up");

    await user.type(screen.getByLabelText("Name"), "Amina Otieno");
    await user.type(screen.getByLabelText("Email"), "amina@example.com");
    await user.selectOptions(screen.getByLabelText("I am a"), "Tourist");
    await user.type(screen.getByLabelText("Password"), "supersecret");
    await user.click(screen.getByRole("button", { name: "Sign up" }));

    expect(await screen.findByText("Amina Otieno")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign out" })).toBeInTheDocument();
  });

  it("shows why the API refused, and leaves you signed out", async () => {
    server.use(
      api.mutation("SignUp", () =>
        HttpResponse.json({ data: null, errors: [{ message: "An account with this email already exists" }] }),
      ),
    );
    const { user } = renderApp("/sign-up");

    await user.type(screen.getByLabelText("Name"), "Amina Otieno");
    await user.type(screen.getByLabelText("Email"), "taken@example.com");
    await user.type(screen.getByLabelText("Password"), "supersecret");
    await user.click(screen.getByRole("button", { name: "Sign up" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("An account with this email already exists");
    expect(screen.queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();
  });
});

describe("the sign-up form", () => {
  it("asks for a longer password before contacting the API", async () => {
    // No SignUp handler: a request would fail the test (unhandled requests are errors).
    const { user } = renderApp("/sign-up");

    await user.type(screen.getByLabelText("Name"), "John Doe");
    await user.type(screen.getByLabelText("Email"), "john.doe@example.com");
    await user.type(screen.getByLabelText("Password"), "zx0011");
    await user.click(screen.getByRole("button", { name: "Sign up" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Password must be at least 8 characters");
  });
});

describe("the sign-up form's password length", () => {
  it("counts characters as the API does (an emoji is one)", async () => {
    // Four emoji: 8 in JavaScript's .length, 4 characters to the API. No SignUp handler: a request fails the test.
    const { user } = renderApp("/sign-up");

    await user.type(screen.getByLabelText("Name"), "John Doe");
    await user.type(screen.getByLabelText("Email"), "john.doe@example.com");
    await user.type(screen.getByLabelText("Password"), "😀😀😀😀");
    await user.click(screen.getByRole("button", { name: "Sign up" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Password must be at least 8 characters");
  });
});

describe("signing in", () => {
  it("with your email and password shows your name", async () => {
    server.use(
      api.mutation("Login", ({ variables }) =>
        HttpResponse.json(
          variables.data.email === "amina@example.com" && variables.data.password === "supersecret"
            ? { data: { login: { accessToken: "token-1" } } }
            : { data: null, errors: [{ message: "Invalid email or password" }] },
        ),
      ),
      api.query("Me", ({ request }) =>
        HttpResponse.json({
          data: { me: request.headers.get("authorization") === "Bearer token-1" ? amina : null },
        }),
      ),
    );
    const { user } = renderApp("/sign-in");

    await user.type(screen.getByLabelText("Email"), "amina@example.com");
    await user.type(screen.getByLabelText("Password"), "supersecret");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByText("Amina Otieno")).toBeInTheDocument();
  });
});

describe("signing out", () => {
  it("returns you to signed out", async () => {
    // Regression guard (mutation-verified): wired up with the header in the first cycle.
    localStorage.setItem("safetrail.token", "token-1");
    server.use(api.query("Me", () => HttpResponse.json({ data: { me: amina } })));
    const { user } = renderApp("/");

    await user.click(await screen.findByRole("button", { name: "Sign out" }));

    expect(screen.getByRole("link", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.queryByText("Amina Otieno")).not.toBeInTheDocument();
  });
});

describe("a token the API no longer accepts", () => {
  it("signs you out and says why", async () => {
    // The API treats an expired or invalid token as anonymous: `me` is null, nothing errors.
    localStorage.setItem("safetrail.token", "expired-token");
    server.use(api.query("Me", () => HttpResponse.json({ data: { me: null } })));
    renderApp("/");

    expect(await screen.findByRole("status")).toHaveTextContent("Your session has ended. Sign in again.");
    expect(screen.getByRole("link", { name: "Sign in" })).toBeInTheDocument();
  });
});

describe("signing in as someone else", () => {
  it("shows the new user, not the previous one", async () => {
    localStorage.setItem("safetrail.token", "token-amina");
    const baraka = { id: "u2", name: "Baraka Mwangi", role: "DRIVER", isModerator: false };
    server.use(
      api.query("Me", ({ request }) => {
        const auth = request.headers.get("authorization");
        return HttpResponse.json({
          data: { me: auth === "Bearer token-amina" ? amina : auth === "Bearer token-baraka" ? baraka : null },
        });
      }),
      api.mutation("Login", () => HttpResponse.json({ data: { login: { accessToken: "token-baraka" } } })),
    );
    const { user } = renderApp("/sign-in");
    expect(await screen.findByText("Amina Otieno")).toBeInTheDocument();

    await user.type(screen.getByLabelText("Email"), "baraka@example.com");
    await user.type(screen.getByLabelText("Password"), "supersecret");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByText("Baraka Mwangi")).toBeInTheDocument();
    expect(screen.queryByText("Amina Otieno")).not.toBeInTheDocument();
  });
});

describe("the header", () => {
  it("marks a Moderator", async () => {
    localStorage.setItem("safetrail.token", "token-1");
    server.use(api.query("Me", () => HttpResponse.json({ data: { me: { ...amina, isModerator: true } } })));
    renderApp("/");

    expect(await screen.findByText("Moderator")).toBeInTheDocument();
  });
});

describe("when your sign-in can't be checked", () => {
  it("says so instead of showing you signed out", async () => {
    localStorage.setItem("safetrail.token", "token-1");
    server.use(api.query("Me", () => HttpResponse.error())); // the API is unreachable
    renderApp("/");

    expect(await screen.findByRole("status")).toHaveTextContent("Couldn't check your sign-in.");
    expect(screen.queryByRole("link", { name: "Sign in" })).not.toBeInTheDocument();
  });
});
