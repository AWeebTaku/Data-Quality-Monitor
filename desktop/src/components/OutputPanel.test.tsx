import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { OutputPanel } from "./OutputPanel";
import { useApp } from "../store";

beforeEach(() => useApp.setState({ logs: { ...useApp.getState().logs, database: [] } }));

describe("OutputPanel", () => {
  it("explains the empty state", () => {
    render(<OutputPanel channel="database" />);
    expect(screen.getByText(/Nothing yet/)).toBeTruthy();
  });
  it("shows the messages of its own page and clears them", () => {
    useApp.getState().log("database", "Connected to PostgreSQL 16.");
    useApp.getState().log("settings", "not for this page");
    render(<OutputPanel channel="database" />);
    expect(screen.getByText(/Connected to PostgreSQL 16/)).toBeTruthy();
    expect(screen.queryByText(/not for this page/)).toBeNull();
    fireEvent.click(screen.getByText("Clear"));
    expect(screen.getByText(/Nothing yet/)).toBeTruthy();
  });
});
