import { screen, within } from "@testing-library/react";
import { HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { renderApp } from "@/test/renderApp";
import { api, server } from "@/test/server";

const me = { id: "u1", name: "Amina Otieno", role: "TOURIST", isModerator: false };
const CAMP = "00000000-0000-4000-8000-0000000000a1";
const MARKET = "00000000-0000-4000-8000-0000000000a2";
const reviewOf = (id: string, placeId: string, placeName: string, more: object) => ({
  id,
  placeId,
  placeName,
  safetyScore: 4,
  text: null,
  visitedOn: "2026-11-20",
  moderationStatus: "APPROVED",
  moderationReason: null,
  upvoteCount: 0,
  photos: [],
  downvoteCount: 0,
  ...more,
});

describe("My Reviews", () => {
  it("lists your Reviews with their Places and where each stands in moderation", async () => {
    localStorage.setItem("safetrail.token", "token-1");
    server.use(
      api.query("Me", () => HttpResponse.json({ data: { me } })),
      api.query("MyReviews", () =>
        HttpResponse.json({
          data: {
            myReviews: [
              reviewOf("r1", CAMP, "Buffalo Camp", { text: "Quiet at night", upvoteCount: 3 }),
              reviewOf("r2", MARKET, "City Market", {
                text: "Call 0712 345 678",
                moderationStatus: "REJECTED",
                moderationReason: "Contains a phone number",
              }),
            ],
          },
        }),
      ),
    );
    const { user } = renderApp("/");

    await user.click(await screen.findByRole("link", { name: "My Reviews" }));

    const list = await screen.findByRole("list", { name: "My Reviews" });
    const [camp, market] = within(list).getAllByRole("listitem");
    expect(within(camp!).getByRole("link", { name: "Buffalo Camp" })).toHaveAttribute("href", `/places/${CAMP}`);
    expect(camp).toHaveTextContent("Quiet at night");
    expect(camp).toHaveTextContent("Helpful 3");
    expect(within(market!).getByRole("link", { name: "City Market" })).toHaveAttribute("href", `/places/${MARKET}`);
    expect(market).toHaveTextContent("Rejected: Contains a phone number");
  });

  it("asks a signed-out visitor to sign in first", async () => {
    renderApp("/my-reviews");

    expect(await screen.findByRole("link", { name: "Sign in to see your Reviews" })).toHaveAttribute(
      "href",
      "/sign-in",
    );
  });

  it("doesn't ask a visitor with a stored token to sign in while their sign-in can't be checked", async () => {
    localStorage.setItem("safetrail.token", "token-1");
    server.use(api.query("Me", () => HttpResponse.error()));
    renderApp("/my-reviews");

    await screen.findByRole("status"); // the problem checking sign-in
    expect(screen.queryByRole("link", { name: "Sign in to see your Reviews" })).not.toBeInTheDocument();
  });

  it("shows where each Review stands now when you open it again", async () => {
    localStorage.setItem("safetrail.token", "token-1");
    let status = "PENDING";
    server.use(
      api.query("Me", () => HttpResponse.json({ data: { me } })),
      api.query("MyReviews", () =>
        HttpResponse.json({
          data: {
            myReviews: [
              reviewOf("r1", CAMP, "Buffalo Camp", {
                moderationStatus: status,
                moderationReason: status === "REJECTED" ? "Contains a phone number" : null,
              }),
            ],
          },
        }),
      ),
    );
    const { user } = renderApp("/my-reviews");
    expect(await screen.findByText("Pending: only you can see it")).toBeInTheDocument();
    await user.click(screen.getByRole("link", { name: "SafeTrail" }));

    status = "REJECTED"; // meanwhile, the Automated Check decided
    await user.click(await screen.findByRole("link", { name: "My Reviews" }));

    expect(await screen.findByText("Rejected: Contains a phone number")).toBeInTheDocument();
  });
});
