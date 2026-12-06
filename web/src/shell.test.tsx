import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderApp } from "@/test/renderApp";

describe("the main navigation", () => {
  it("offers Explore and Add a Place from any page", async () => {
    renderApp("/sign-in");

    const nav = await screen.findByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: "Explore" })).toHaveAttribute("href", "/");
    expect(within(nav).getByRole("link", { name: "Add a Place" })).toHaveAttribute("href", "/places/new");
  });
});
