// The whole page with the map stubbed: choose places from the list, plan the
// trip, see routes, the recommendation and the weather state.
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ThemeProvider } from "@mui/material/styles";

import { App } from "./App";
import { ApiFailure } from "./api/client";
import { fakeApi } from "./test/fakeApi";
import { fx } from "./test/fixtures";
import { theme } from "./theme";

vi.mock("./map/MapView", () => ({ MapView: () => <div data-testid="map" /> }));

async function choose(user: ReturnType<typeof userEvent.setup>, label: string, text: string, option: string) {
  await user.type(screen.getByLabelText(label), text);
  await user.click(await screen.findByRole("option", { name: new RegExp(option) }));
}

describe("planning a trip", () => {
  it("choose places from suggestions, plan, and see the scored routes", async () => {
    const user = userEvent.setup();
    const api = fakeApi({
      places: [
        { label: "Des Moines, IA", lat: 41.5868, lon: -93.625, kind: "Municipality" },
        { label: "Omaha, NE", lat: 41.2565, lon: -95.9345, kind: "Municipality" },
      ],
      routes: [fx.routes()],
      risk: [fx.riskScored()],
      heatmap: [fx.heatComplete()],
    });
    render(<ThemeProvider theme={theme}><App api={api} /></ThemeProvider>);
    await choose(user, "Origin", "Des", "Des Moines, IA");
    await choose(user, "Destination", "Oma", "Omaha, NE");
    await user.click(screen.getByRole("button", { name: "Plan trip" }));

    await screen.findByText("Recommended for 10-mile checkpoints");
    expect(api.routes).toHaveBeenCalledWith(expect.objectContaining({
      origin: expect.objectContaining({ label: "Des Moines, IA" }), loadLb: 40000,
    }));
    const routes = screen.getByLabelText("Routes");
    expect(within(routes).getAllByText(/^Route [ABC]$/)).toHaveLength(3);
    await waitFor(() => expect(api.heatmap).toHaveBeenCalledTimes(1));
  });

  it("a refused departure shows its message beside the field and a pointer in the alert", async () => {
    const user = userEvent.setup();
    const api = fakeApi({
      places: [
        { label: "Des Moines, IA", lat: 41.5868, lon: -93.625, kind: "Municipality" },
        { label: "Omaha, NE", lat: 41.2565, lon: -95.9345, kind: "Municipality" },
      ],
      routes: [new ApiFailure("invalid_input", "departure: The departure time is in the past.",
        { departure: ["The departure time is in the past."] })],
    });
    render(<ThemeProvider theme={theme}><App api={api} /></ThemeProvider>);
    await choose(user, "Origin", "Des", "Des Moines, IA");
    await choose(user, "Destination", "Oma", "Omaha, NE");
    await user.click(screen.getByRole("button", { name: "Plan trip" }));
    const alert = (await screen.findByText("The trip could not be planned")).closest("[role=alert]") as HTMLElement;
    expect(within(alert).getByText("Check the highlighted field.")).toBeInTheDocument();
    expect(within(alert).queryByText(/departure:/)).not.toBeInTheDocument();
    const departure = screen.getByLabelText("Departure (local time at the origin)");
    expect(departure).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByText("The departure time is in the past.")).toBeInTheDocument();
  });

  it("after a failed plan, the driver can change the inputs and plan again", async () => {
    const user = userEvent.setup();
    const api = fakeApi({
      places: [
        { label: "Des Moines, IA", lat: 41.5868, lon: -93.625, kind: "Municipality" },
        { label: "Omaha, NE", lat: 41.2565, lon: -95.9345, kind: "Municipality" },
      ],
      routes: [new ApiFailure("no_route", "No truck route was found between these places."), fx.routes()],
      risk: [fx.riskScored()],
      heatmap: [fx.heatComplete()],
    });
    render(<ThemeProvider theme={theme}><App api={api} /></ThemeProvider>);
    await choose(user, "Origin", "Des", "Des Moines, IA");
    await choose(user, "Destination", "Oma", "Omaha, NE");
    await user.click(screen.getByRole("button", { name: "Plan trip" }));
    await screen.findByText("The trip could not be planned");
    const plan = screen.getByRole("button", { name: "Plan trip" });
    expect(plan).toBeEnabled();
    await user.clear(screen.getByLabelText("Load weight"));
    await user.type(screen.getByLabelText("Load weight"), "30000");
    await user.click(plan);
    await screen.findByText("Recommended for 10-mile checkpoints");
    expect(api.routes).toHaveBeenCalledTimes(2);
    expect(api.routes.mock.calls[1][0]).toMatchObject({ loadLb: 30000 });
  });

  it("refuses to plan without places chosen from the list", async () => {
    const user = userEvent.setup();
    const api = fakeApi({});
    render(<ThemeProvider theme={theme}><App api={api} /></ThemeProvider>);
    await user.click(screen.getByRole("button", { name: "Plan trip" }));
    expect(screen.getByText("Choose the origin from the list.")).toBeInTheDocument();
    expect(api.routes).not.toHaveBeenCalled();
  });
});
