// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import App from "./App";

afterEach(cleanup);

test("renders the connection form with every Knowledge Base menu item", () => {
  render(<App />);
  expect(screen.getByLabelText("API key")).toBeDefined();
  const navigation = screen.getByRole("navigation", { name: "Main navigation" });
  const labels = within(navigation).getAllByRole("button").map((button) => button.textContent?.trim());
  expect(labels.slice(3)).toEqual([
    "About this Project", "From the Book", "Code Explained", "Tools & Frameworks", "Term Glossary", "API Explorer",
  ]);
});
