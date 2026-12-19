import { act, fireEvent, screen, waitFor, within } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { delay, http, HttpResponse } from "msw";
import { afterEach, describe as group, expect, it, vi, type Mock } from "vitest";
import { SAVE_EVERY_MS } from "./lib/deck.svelte";
import type {
  DeckState,
  MixOptions,
  MixSummary,
  Playlist,
  Run,
  Settings,
  StepName,
  UsbFormat,
  UsbStatus,
  Zoom,
} from "./lib/types";
import type { ZoomStep } from "./lib/zoom";
import {
  idleJob,
  library,
  libraryStatus,
  mixDocument,
  mixSummaries,
  pipelineStatus,
  pipelineStep,
  settings,
  setupStatus,
  stickVolume,
  suggestions,
  usbJob,
  usbPlan,
  usbStatus,
} from "./test/fixtures";
import { server } from "./test/server";

type Saved = { vibes: Playlist[] };
type SavedRuns = { runs: Run[]; deleted: string[] };

function capture<T>(method: "post", path: string, reply: (body: T) => object): T[] {
  const bodies: T[] = [];
  server.use(
    http[method](path, async ({ request }) => {
      const body = (await request.json()) as T;
      bodies.push(body);
      return HttpResponse.json(reply(body));
    }),
  );
  return bodies;
}

function savedSettings(initial: Partial<Settings> = {}): Settings {
  const saved = settings(initial);
  server.use(
    http.get("/api/settings", () => HttpResponse.json(saved)),
    http.post("/api/settings", async ({ request }) =>
      HttpResponse.json(Object.assign(saved, (await request.json()) as Partial<Settings>)),
    ),
  );
  return saved;
}

function signal(): { promise: Promise<void>; fire: () => void } {
  const resolvers: (() => void)[] = [];
  const promise = new Promise<void>((resolve) => resolvers.push(resolve));
  return { promise, fire: () => resolvers.forEach((resolve) => resolve()) };
}

const cleanups: (() => void)[] = [];
const clearRealTimeout = globalThis.clearTimeout;

async function mountApp() {
  vi.resetModules();
  const [{ render, cleanup }, { default: App }] = await Promise.all([
    import("@testing-library/svelte"),
    import("./App.svelte"),
  ]);
  const timers = vi.spyOn(globalThis, "setTimeout");
  cleanups.push(cleanup, () =>
    timers.mock.results.forEach((result) => {
      if (result.type === "return") {
        clearRealTimeout(result.value);
      }
    }),
  );
  const user = userEvent.setup();
  render(App);
  return user;
}

async function renderApp() {
  const user = await mountApp();
  await screen.findByRole("option", { name: "Moodymann — Shades of Jae" });
  return user;
}

function list(): HTMLElement {
  return screen.getByRole("listbox", { name: "Crates" });
}

const TRACK_LIST = /^Tracks(, |$)/;
const HOMEBREW = "Crate needs ffmpeg. Install it with Homebrew: brew install ffmpeg";
const REINSTALL = "Crate can't find the ffmpeg it comes with. Reinstall Crate from the latest release";

function tracks(): string[] {
  return within(screen.getByRole("listbox", { name: TRACK_LIST }))
    .getAllByRole("option")
    .map((row) => row.getAttribute("aria-label") ?? "");
}

type User = Awaited<ReturnType<typeof mountApp>>;

function deck(): HTMLElement {
  return screen.getByRole("region", { name: "Deck" });
}

function sized(element: HTMLElement, width: number): HTMLElement {
  vi.spyOn(element, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, width, 16));
  return element;
}

function highlighted(): string | null {
  return (
    within(screen.getByRole("listbox", { name: TRACK_LIST }))
      .getAllByRole("option")
      .find((row) => row.getAttribute("aria-selected") === "true")
      ?.getAttribute("aria-label") ?? null
  );
}

afterEach(() => {
  cleanups.splice(0).forEach((cleanup) => cleanup());
  vi.restoreAllMocks();
  vi.useRealTimers();
  localStorage.clear();
  Reflect.deleteProperty(window, "__TAURI__");
});

group("menu bar", () => {
  it.each([
    ["Runs", "Chains of tracks you build with What goes next (Alt+U)"],
    ["Mixes", "DJ mixes made here or with crate mix (Alt+M)"],
  ])("says what the %s tab holds on hover", async (name, title) => {
    await renderApp();
    expect(
      within(screen.getByRole("navigation", { name: "Sections" })).getByRole("button", { name }),
    ).toHaveAttribute("title", title);
  });

  it("gives every tab's Alt shortcut in capitals", async () => {
    await renderApp();
    expect(
      within(screen.getByRole("navigation", { name: "Sections" }))
        .getAllByRole("button")
        .map((item) => item.getAttribute("aria-keyshortcuts")),
    ).toEqual(["Alt+C", "Alt+T", "Alt+R", "Alt+U", "Alt+M", "Alt+L", "Alt+S"]);
  });
});

group("crates", () => {
  it("lists crates by folder with their live size and tempo range", async () => {
    await renderApp();
    expect(within(list()).getByRole("option", { name: /Soulful, Jazzy/ })).toHaveTextContent(/118–124.*3$/);
    expect(within(list()).getByRole("option", { name: /Minimal/ })).toHaveTextContent(/Minimal.*2$/);
    expect(screen.getByText("Deep House ›")).toBeInTheDocument();
    expect(tracks()).toEqual([
      "Moodymann — Shades of Jae",
      "Theo Parrish — Falling Up",
      "Kerri Chandler — Rain",
    ]);
  });

  it("shows a crate whose styles repeat a name", async () => {
    const base = library();
    const vibes = base.vibes.map((crate) =>
      crate.id === "vibe-1"
        ? { ...crate, description: "3 tracks, mid energy. Styles: Deep House 100%, Soul 40%, Deep House 30%" }
        : crate,
    );
    server.use(http.get("/api/library", () => HttpResponse.json({ ...base, vibes })));
    await renderApp();
    const styles = await screen.findByLabelText("Styles");
    expect(within(styles).getAllByText("Deep House")).toHaveLength(1);
    expect(within(styles).getByText("Soul")).toBeInTheDocument();
  });

  it("tags crates the last update proposed as new", async () => {
    const fresh = library();
    fresh.vibes = fresh.vibes.map((crate) => (crate.id === "vibe-2" ? { ...crate, new: true } : crate));
    server.use(http.get("/api/library", () => HttpResponse.json(fresh)));
    const user = await renderApp();
    expect(within(list()).getByRole("option", { name: /Minimal/ })).toHaveTextContent(/Minimal\s*new/);
    expect(within(list()).getByRole("option", { name: /Soulful/ })).not.toHaveTextContent("new");
    await user.keyboard("{F6}");
    const dialog = screen.getByRole("dialog", { name: "Move track to" });
    expect(within(dialog).getByRole("option", { name: /Minimal/ })).toHaveTextContent("new");
    await user.keyboard("{Escape}{Tab}{ArrowDown}");
    expect(screen.getByTitle("Techno › Minimal")).toHaveTextContent("new");
  });

  it("shows each track's Discogs styles before the ones only heard", async () => {
    await renderApp();
    const row = within(screen.getByRole("listbox", { name: "Tracks" })).getByRole("option", {
      name: "Moodymann — Shades of Jae",
    });
    expect(
      within(row)
        .getAllByTitle("From Discogs")
        .map((tag) => tag.textContent),
    ).toEqual(["Deep House"]);
    expect(
      within(row)
        .getAllByTitle("Heard in the audio")
        .map((tag) => tag.textContent),
    ).toEqual(["Soul"]);
  });

  it("shows full names and the track's folder on hover", async () => {
    const user = await renderApp();
    const row = within(screen.getByRole("listbox", { name: "Tracks" })).getByRole("option", {
      name: "Moodymann — Shades of Jae",
    });
    expect(row).toHaveAttribute("title", "Moodymann — Shades of Jae\nFolder: Tunes");
    expect(within(list()).getByTitle("Soulful, Jazzy")).toBeInTheDocument();
    expect(screen.getByTitle("Deep House › Soulful, Jazzy")).toBeInTheDocument();
    await user.keyboard("{F6}");
    expect(
      within(screen.getByRole("dialog", { name: "Move track to" })).getByTitle("Minimal"),
    ).toBeInTheDocument();
  });

  it("gives the energy as a number on hover", async () => {
    await renderApp();
    const row = within(screen.getByRole("listbox", { name: "Tracks" })).getByRole("option", {
      name: "Kerri Chandler — Rain",
    });
    expect(within(row).getByRole("meter", { name: "Energy" })).toHaveAttribute("title", "Energy 0.72");
  });

  it("plays the highlighted track at the saved clip length", async () => {
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await renderApp();
    await user.keyboard("{ArrowDown}{Enter}");
    expect(highlighted()).toBe("Theo Parrish — Falling Up");
    expect(play).toHaveBeenCalledTimes(1);
    expect((play.mock.contexts[0] as HTMLAudioElement).src).toMatch(
      /\/snippet\?path=%2Fmusic%2Fb\.mp3&length=30$/,
    );
    expect(
      within(screen.getByRole("region", { name: "Deck" })).getByRole("button", { name: "Pause" }),
    ).toBeInTheDocument();
  });

  it("auditions the crate from the top wherever the highlight is", async () => {
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await renderApp();
    await user.keyboard("{ArrowDown}{ArrowDown}a");
    expect((play.mock.contexts[0] as HTMLAudioElement).src).toMatch(/path=%2Fmusic%2Fa\.mp3/);
    expect(highlighted()).toBe("Moodymann — Shades of Jae");
  });

  it("auditions from the first track that can play when the top one has left the library", async () => {
    const gone = library();
    gone.vibes = gone.vibes.map((crate) =>
      crate.id === "vibe-1" ? { ...crate, tracks: ["/music/Gone.flac", ...crate.tracks] } : crate,
    );
    server.use(http.get("/api/library", () => HttpResponse.json(gone)));
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await renderApp();
    await user.keyboard("{End}a");
    expect((play.mock.contexts[0] as HTMLAudioElement).src).toMatch(/path=%2Fmusic%2Fa\.mp3/);
    expect(highlighted()).toBe("Moodymann — Shades of Jae");
  });

  it.each<[string, (user: User) => Promise<void>]>([
    ["Space", (user) => user.keyboard(" ")],
    ["n", (user) => user.keyboard("n")],
    ["p", (user) => user.keyboard("p")],
    ["The Deck's play button", (user) => user.click(within(deck()).getByRole("button", { name: "Play" }))],
    ["The Deck's next button", (user) => user.click(within(deck()).getByRole("button", { name: "Next" }))],
  ])("%s starts the crate from the top when nothing is loaded", async (_label, press) => {
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await renderApp();
    await user.keyboard("{ArrowDown}");
    await press(user);
    expect(play).toHaveBeenCalledTimes(1);
    expect((play.mock.contexts[0] as HTMLAudioElement).src).toMatch(/path=%2Fmusic%2Fa\.mp3/);
  });

  it("moves marked tracks to another crate and saves them", async () => {
    const saved = capture<Saved>("post", "/api/save", (body) => ({ saved: body.vibes.length }));
    const user = await renderApp();
    await user.keyboard("xx{F6}");
    const dialog = screen.getByRole("dialog", { name: "Move 2 tracks to" });
    await user.type(within(dialog).getByRole("combobox"), "minimal");
    await user.keyboard("{ArrowDown}{Enter}");
    expect(screen.getByRole("status")).toHaveTextContent("Moved 2 tracks to Minimal");
    expect(tracks()).toEqual(["Kerri Chandler — Rain"]);
    await user.keyboard("{F9}");
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Saved 2 crates"));
    expect(saved[0]?.vibes.map((crate) => [crate.id, crate.tracks])).toEqual([
      ["vibe-1", ["/music/c.mp3"]],
      ["vibe-2", ["/music/a.mp3", "/music/b.mp3", "/music/e.mp3", "/music/d.mp3"]],
    ]);
  });

  it("saves crate changes from another tab", async () => {
    const saved = capture<Saved>("post", "/api/save", (body) => ({ saved: body.vibes.length }));
    const user = await renderApp();
    await user.keyboard("{F7}");
    await user.type(screen.getByLabelText("Name"), "Keep{Enter}");
    await user.keyboard("{Alt>}t{/Alt}");
    expect(screen.getByRole("status")).toHaveTextContent("Made Keep");
    await user.click(screen.getByRole("button", { name: "9Save" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Saved 3 crates"));
    expect(saved[0]?.vibes.map((crate) => crate.name)).toContain("Keep");
    expect(screen.getByRole("button", { name: "9Save" })).toBeDisabled();
  });

  it.each([
    [
      "Tempo",
      "t",
      "Tempo playlists (Crate › Mix in rekordbox) are rebuilt from BPM, energy and key whenever a library update runs Cluster.",
    ],
    [
      "Roles",
      "r",
      "Rebuilt whenever a library update runs Cluster, within each dance family: peak time is the most driving fifth, warm-up the most relaxed quarter, closing the most emotional of the middle.",
    ],
  ])("says the %s playlists are rebuilt whenever a library update runs Cluster", async (_tab, key, hint) => {
    const user = await renderApp();
    await user.keyboard(`{Alt>}${key}{/Alt}`);
    expect(await screen.findByText(hint)).toBeInTheDocument();
  });

  it("marks and clears tracks with the mouse", async () => {
    const user = await renderApp();
    const row = (name: string) =>
      within(screen.getByRole("listbox", { name: "Tracks" })).getByRole("option", { name });
    await user.click(within(row("Theo Parrish — Falling Up")).getByRole("button", { name: "Mark" }));
    expect(row("Theo Parrish — Falling Up")).toHaveTextContent("√");
    expect(highlighted()).toBe("Theo Parrish — Falling Up");
    await user.click(screen.getByRole("button", { name: "Clear the marks" }));
    expect(row("Theo Parrish — Falling Up")).not.toHaveTextContent("√");
    await user.click(screen.getByRole("button", { name: "Mark every track" }));
    expect(screen.getByRole("region", { name: "Crate" })).toHaveTextContent("3 marked");
  });

  it("lists tracks that have left the library so they can still be moved", async () => {
    const gone = library();
    gone.vibes = gone.vibes.map((crate) =>
      crate.id === "vibe-1" ? { ...crate, tracks: [...crate.tracks, "/music/Gone.flac"] } : crate,
    );
    server.use(http.get("/api/library", () => HttpResponse.json(gone)));
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await renderApp();
    expect(tracks()).toEqual([
      "Moodymann — Shades of Jae",
      "Theo Parrish — Falling Up",
      "Kerri Chandler — Rain",
      "Gone.flac (not in your library)",
    ]);
    expect(screen.getByRole("region", { name: "Crate" })).toHaveTextContent("4 tracks, mid energy");
    await user.keyboard("{End}{Enter}");
    expect(play).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "3Next" })).toBeDisabled();
    await user.keyboard("{ArrowUp}{Enter}n");
    expect(play).toHaveBeenCalledTimes(1);
    await user.keyboard("{End}a");
    expect(play).toHaveBeenCalledTimes(2);
    expect((play.mock.contexts[1] as HTMLAudioElement).src).toContain("%2Fmusic%2Fa.mp3");
    await user.keyboard("{End}{F6}");
    const dialog = screen.getByRole("dialog", { name: "Move track to" });
    await user.type(within(dialog).getByRole("combobox"), "minimal");
    await user.keyboard("{ArrowDown}{Enter}");
    expect(within(list()).getByRole("option", { name: /Minimal/ })).toHaveTextContent(/3$/);
  });

  it("makes a new crate from the highlighted track", async () => {
    const user = await renderApp();
    await user.keyboard("{ArrowDown}{F7}");
    const dialog = screen.getByRole("dialog", { name: "New crate" });
    expect(within(dialog).getByText("1 track goes into it.")).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText("Name"), "Late night");
    await user.keyboard("{Enter}");
    expect(within(list()).getByRole("option", { name: /Late night/, selected: true })).toHaveTextContent(
      /1$/,
    );
    expect(tracks()).toEqual(["Theo Parrish — Falling Up"]);
    expect(screen.getByRole("status")).toHaveTextContent("Made Late night");
    expect(screen.getByRole("button", { name: "9Save" })).toBeEnabled();
  });

  it("dissolves a crate into Unsorted once you confirm", async () => {
    const user = await renderApp();
    await user.keyboard("{Tab}{F8}");
    const dialog = screen.getByRole("dialog", { name: "Dissolve" });
    expect(dialog).toHaveTextContent("Its 3 tracks move to Unsorted.");
    await user.click(within(dialog).getByRole("button", { name: "Dissolve" }));
    expect(within(list()).queryByRole("option", { name: /Soulful/ })).not.toBeInTheDocument();
    expect(within(list()).getByRole("option", { name: /Unsorted/ })).toHaveTextContent(/3$/);
  });

  it("merges a crate into another from the list", async () => {
    const user = await renderApp();
    await user.keyboard("{Tab}m");
    await user.keyboard("{Enter}");
    expect(within(list()).getAllByRole("option")).toHaveLength(1);
    expect(tracks()).toHaveLength(5);
  });

  it("renames a crate and moves it to another folder", async () => {
    const user = await renderApp();
    await user.keyboard("e");
    const dialog = screen.getByRole("dialog", { name: "Edit crate" });
    const name = within(dialog).getByLabelText("Name");
    expect(name).toHaveValue("Soulful, Jazzy");
    await user.clear(name);
    await user.type(name, "Sunday");
    await user.click(within(dialog).getByRole("button", { name: "Techno" }));
    await user.keyboard("{Enter}");
    expect(within(list()).getByRole("option", { name: /Sunday/ })).toBeInTheDocument();
    expect(screen.getByText("Techno ›")).toBeInTheDocument();
  });

  it("keeps a crate's full name unless you rename it", async () => {
    const saved = capture<Saved>("post", "/api/save", (body) => ({ saved: body.vibes.length }));
    const user = await renderApp();
    await user.keyboard("e");
    expect(screen.getByRole("dialog", { name: "Edit crate" })).toHaveTextContent(
      "In rekordbox: Deep House · Soulful, Jazzy · 118–124",
    );
    await user.keyboard("{Enter}");
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    await user.keyboard("e");
    await user.click(
      within(screen.getByRole("dialog", { name: "Edit crate" })).getByRole("button", { name: "Techno" }),
    );
    await user.keyboard("{Enter}{F9}");
    await waitFor(() => expect(saved).toHaveLength(1));
    expect(saved[0]?.vibes[0]).toMatchObject({
      name: "Deep House · Soulful, Jazzy · 118–124",
      folder: "Techno",
    });
  });

  it("shows the highlighted track in Finder", async () => {
    const revealed = capture<{ path: string }>("post", "/api/reveal", (body) => ({ revealed: body.path }));
    const user = await renderApp();
    await user.keyboard("f");
    await waitFor(() => expect(revealed).toEqual([{ path: "/music/a.mp3" }]));
    await user.click(screen.getByRole("button", { name: "Show Shades of Jae in Finder" }));
    await waitFor(() => expect(revealed).toHaveLength(2));
  });

  it("says when a track has gone before it can be shown in Finder", async () => {
    server.use(http.post("/api/reveal", () => HttpResponse.json({ error: "unknown path" }, { status: 404 })));
    const user = await renderApp();
    await user.keyboard("f");
    expect(await screen.findByText("That file isn't in your library any more.")).toBeInTheDocument();
  });

  it("filters the list as you type", async () => {
    const user = await renderApp();
    await user.keyboard("/");
    await user.keyboard("techno");
    expect(
      within(list())
        .getAllByRole("option")
        .map((item) => item.textContent),
    ).toEqual([expect.stringContaining("Minimal")]);
  });
});

group("ordering tracks", () => {
  function headings(): string[] {
    return screen.getAllByRole("button", { name: /^Order by / }).map((button) => button.textContent ?? "");
  }

  it("cycles a heading through A to Z, Z to A and the crate's own order", async () => {
    const user = await renderApp();
    const artist = screen.getByRole("button", { name: "Order by Artist" });
    await user.click(artist);
    expect(tracks()).toEqual([
      "Kerri Chandler — Rain",
      "Moodymann — Shades of Jae",
      "Theo Parrish — Falling Up",
    ]);
    expect(headings()).toEqual(["Artist▲", "Title", "BPM", "Key", "Energy"]);
    expect(screen.getByRole("listbox", { name: "Tracks, by artist, A to Z" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Ordered by artist, A to Z");
    await user.click(artist);
    expect(tracks()).toEqual([
      "Theo Parrish — Falling Up",
      "Moodymann — Shades of Jae",
      "Kerri Chandler — Rain",
    ]);
    expect(headings()).toEqual(["Artist▼", "Title", "BPM", "Key", "Energy"]);
    await user.click(artist);
    expect(tracks()).toEqual([
      "Moodymann — Shades of Jae",
      "Theo Parrish — Falling Up",
      "Kerri Chandler — Rain",
    ]);
    expect(headings()).toEqual(["Artist", "Title", "BPM", "Key", "Energy"]);
    expect(screen.getByRole("status")).toHaveTextContent("Back to the list's own order");
  });

  it("starts a different heading A to Z and numbers the rows in the new order", async () => {
    const user = await renderApp();
    await user.click(screen.getByRole("button", { name: "Order by Energy" }));
    await user.click(screen.getByRole("button", { name: "Order by Energy" }));
    await user.click(screen.getByRole("button", { name: "Order by Title" }));
    expect(headings()).toEqual(["Artist", "Title▲", "BPM", "Key", "Energy"]);
    const rows = within(screen.getByRole("listbox", { name: "Tracks, by title, A to Z" })).getAllByRole(
      "option",
    );
    expect(rows.map((row) => [row.getAttribute("aria-label"), row.textContent?.slice(0, 3)])).toEqual([
      ["Theo Parrish — Falling Up", "001"],
      ["Kerri Chandler — Rain", "002"],
      ["Moodymann — Shades of Jae", "003"],
    ]);
  });

  it("keeps each tab's order separately", async () => {
    const user = await renderApp();
    await user.click(screen.getByRole("button", { name: "Order by BPM" }));
    await user.click(screen.getByRole("button", { name: "Order by BPM" }));
    await user.keyboard("{Alt>}t{/Alt}");
    expect(headings()).toEqual(["Artist", "Title", "BPM", "Key", "Energy"]);
    expect(tracks()).toEqual(["Moodymann — Shades of Jae", "Theo Parrish — Falling Up"]);
    await user.keyboard("{Alt>}c{/Alt}");
    expect(headings()).toEqual(["Artist", "Title", "BPM▼", "Key", "Energy"]);
    expect(tracks()).toEqual([
      "Kerri Chandler — Rain",
      "Theo Parrish — Falling Up",
      "Moodymann — Shades of Jae",
    ]);
  });

  it("keeps the highlight and marks on the same tracks and scrolls the highlight into view", async () => {
    const scrolled = vi.spyOn(Element.prototype, "scrollIntoView");
    const user = await renderApp();
    await user.keyboard("{ArrowDown}x");
    scrolled.mockClear();
    await user.click(screen.getByRole("button", { name: "Order by Artist" }));
    expect(highlighted()).toBe("Kerri Chandler — Rain");
    await user.click(screen.getByRole("button", { name: "Order by Artist" }));
    expect(highlighted()).toBe("Kerri Chandler — Rain");
    expect(tracks().at(-1)).toBe("Kerri Chandler — Rain");
    expect(scrolled.mock.contexts.at(-1)).toHaveAttribute("aria-label", "Kerri Chandler — Rain");
    expect(screen.getByRole("option", { name: "Theo Parrish — Falling Up" })).toHaveTextContent("√");
  });

  it("plays on through the playing crate in its new order without stopping", async () => {
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const pause = vi.spyOn(HTMLMediaElement.prototype, "pause");
    const user = await renderApp();
    await user.keyboard("{Enter}");
    await user.click(screen.getByRole("button", { name: "Order by Artist" }));
    await user.click(screen.getByRole("button", { name: "Order by Artist" }));
    expect([play, pause].map((spy) => spy.mock.calls.length)).toEqual([1, 0]);
    expect(within(deck()).getByRole("button", { name: "Pause" })).toBeInTheDocument();
    await user.keyboard("n");
    expect((play.mock.contexts.at(-1) as HTMLAudioElement).src).toMatch(/path=%2Fmusic%2Fc\.mp3/);
  });

  it("leaves the playing queue alone when ordering a different list", async () => {
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await renderApp();
    await user.keyboard("{Enter}{Alt>}t{/Alt}");
    await user.click(screen.getByRole("button", { name: "Order by Artist" }));
    await user.click(screen.getByRole("button", { name: "Order by Artist" }));
    await user.keyboard("n");
    expect((play.mock.contexts.at(-1) as HTMLAudioElement).src).toMatch(/path=%2Fmusic%2Fb\.mp3/);
  });

  it("plays on in the new order after ordering the tab from a different crate", async () => {
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await renderApp();
    await user.keyboard("{Enter}{Tab}{ArrowDown}{Tab}");
    await user.click(screen.getByRole("button", { name: "Order by Artist" }));
    await user.click(screen.getByRole("button", { name: "Order by Artist" }));
    await user.keyboard("{Tab}{ArrowUp}{Tab}");
    expect(tracks()).toEqual([
      "Theo Parrish — Falling Up",
      "Moodymann — Shades of Jae",
      "Kerri Chandler — Rain",
    ]);
    await user.keyboard("n");
    expect((play.mock.contexts.at(-1) as HTMLAudioElement).src).toMatch(/path=%2Fmusic%2Fc\.mp3/);
  });

  it("plays on through what's left of the crate after a track moves out of it", async () => {
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await renderApp();
    await user.keyboard("{Enter}{ArrowDown}x{F6}");
    await user.type(
      within(screen.getByRole("dialog", { name: "Move track to" })).getByRole("combobox"),
      "minimal",
    );
    await user.keyboard("{ArrowDown}{Enter}");
    await user.click(screen.getByRole("button", { name: "Order by Artist" }));
    await user.click(screen.getByRole("button", { name: "Order by Artist" }));
    expect(tracks()).toEqual(["Moodymann — Shades of Jae", "Kerri Chandler — Rain"]);
    await user.keyboard("n");
    expect((play.mock.contexts.at(-1) as HTMLAudioElement).src).toMatch(/path=%2Fmusic%2Fc\.mp3/);
  });

  it("steps through the columns with O and reverses the order with Shift+O", async () => {
    const user = await renderApp();
    await user.keyboard("O");
    expect(headings()).toEqual(["Artist", "Title", "BPM", "Key", "Energy"]);
    await user.keyboard("oo");
    expect(headings()).toEqual(["Artist", "Title▲", "BPM", "Key", "Energy"]);
    await user.keyboard("O");
    expect(headings()).toEqual(["Artist", "Title▼", "BPM", "Key", "Energy"]);
    expect(tracks()).toEqual([
      "Moodymann — Shades of Jae",
      "Kerri Chandler — Rain",
      "Theo Parrish — Falling Up",
    ]);
    await user.keyboard("{Tab}ooo");
    expect(headings()).toEqual(["Artist", "Title", "BPM", "Key", "Energy▲"]);
    await user.keyboard("o");
    expect(headings()).toEqual(["Artist", "Title", "BPM", "Key", "Energy"]);
    expect(tracks()).toEqual([
      "Moodymann — Shades of Jae",
      "Theo Parrish — Falling Up",
      "Kerri Chandler — Rain",
    ]);
  });

  it("links Help to the manual in a new window", async () => {
    const user = await renderApp();
    await user.keyboard("?");
    const manual = within(screen.getByRole("dialog", { name: "Help" })).getByRole("link", {
      name: "m7kvqbe1.github.io/crate/docs",
    });
    expect(manual).toHaveAttribute("href", "https://m7kvqbe1.github.io/crate/docs/");
    expect(manual).toHaveAttribute("target", "_blank");
  });

  it("follows the manual link on Enter and keeps Help open", async () => {
    const user = await renderApp();
    await user.keyboard("?");
    const manual = within(screen.getByRole("dialog", { name: "Help" })).getByRole("link");
    const followed = vi.fn((event: Event) => event.preventDefault());
    manual.addEventListener("click", followed);
    manual.focus();
    await user.keyboard("{Enter}");
    expect(followed).toHaveBeenCalledOnce();
    expect(screen.getByRole("dialog", { name: "Help" })).toBeInTheDocument();
  });

  it("lists the order keys in Help", async () => {
    const user = await renderApp();
    await user.keyboard("?");
    const help = within(screen.getByRole("dialog", { name: "Help" }));
    const rows = [...(help.getByText("Moving around").nextElementSibling?.children ?? [])].map(
      (cell) => cell.textContent,
    );
    expect(rows.slice(-4)).toEqual([
      "O",
      "Order by artist, title, BPM, key or energy",
      "Shift+O",
      "Reverse the order",
    ]);
  });

  it("ignores O on a tab with no list to order", async () => {
    server.use(http.get("/api/library", () => HttpResponse.json({ ...library(), roles: [] })));
    const user = await renderApp();
    await user.keyboard("{Alt>}r{/Alt}o");
    expect(screen.queryByText("Ordered by artist, A to Z")).not.toBeInTheDocument();
  });

  it("leaves a run in the order you built it", async () => {
    const user = await renderApp();
    await user.keyboard("{Alt>}u{/Alt}");
    await screen.findByRole("option", { name: /Run from Shades of Jae/ });
    await user.keyboard("o");
    expect(screen.queryByRole("button", { name: /^Order by / })).not.toBeInTheDocument();
    expect(tracks()).toEqual(["Moodymann — Shades of Jae", "Kerri Chandler — Rain"]);
  });
});

group("what goes next", () => {
  it("follows a suggestion and saves the trail as a run under the name you type", async () => {
    const posted = capture<SavedRuns>("post", "/api/runs", (body) => ({
      saved: body.runs.length,
      runs: body.runs,
    }));
    const user = await renderApp();
    await user.keyboard("{F3}");
    const panel = await screen.findByRole("listbox", { name: "Suggestions" });
    await within(panel).findByRole("option", { name: "Kerri Chandler — Rain" });
    await user.keyboard("f");
    await waitFor(() =>
      expect(
        within(screen.getByLabelText("Your run so far"))
          .getAllByRole("button")
          .map((step) => step.textContent),
      ).toEqual(["1 Shades of Jae", "2 Rain"]),
    );
    await user.keyboard("s");
    const dialog = screen.getByRole("dialog", { name: "Save run" });
    expect(dialog).toHaveTextContent("2 tracks go into it, in the order you built them.");
    expect(within(dialog).getByLabelText("Name")).toHaveValue("Run from Shades of Jae");
    await user.keyboard("Sunrise{Enter}");
    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0]?.runs.at(-1)).toMatchObject({
      name: "Sunrise",
      tracks: ["/music/a.mp3", "/music/c.mp3"],
    });
    expect(screen.getByRole("button", { name: "Runs" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("status")).toHaveTextContent("Saved Sunrise");
  });

  it("keeps building the run when you cancel saving it", async () => {
    const posted = capture<SavedRuns>("post", "/api/runs", (body) => ({
      saved: body.runs.length,
      runs: body.runs,
    }));
    const user = await renderApp();
    await user.keyboard("{F3}");
    await within(await screen.findByRole("listbox", { name: "Suggestions" })).findByRole("option", {
      name: "Kerri Chandler — Rain",
    });
    await user.keyboard("f");
    const steps = () => within(screen.getByLabelText("Your run so far")).getAllByRole("button");
    await waitFor(() => expect(steps()).toHaveLength(2));
    await user.click(screen.getByRole("button", { name: "Save run…" }));
    await user.click(
      within(screen.getByRole("dialog", { name: "Save run" })).getByRole("button", { name: "Cancel" }),
    );
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(steps()).toHaveLength(2);
    await user.keyboard("b");
    expect(steps()).toHaveLength(1);
    expect(posted).toEqual([]);
  });

  it("opens the saved run at its first track with nothing marked", async () => {
    const user = await renderApp();
    await user.keyboard("{Alt>}u{/Alt}{Shift>}{ArrowDown}{/Shift}{F3}");
    const panel = await screen.findByRole("listbox", { name: "Suggestions" });
    await within(panel).findByRole("option", { name: "Theo Parrish — Falling Up" });
    await user.keyboard("{ArrowDown}f");
    await waitFor(() =>
      expect(within(screen.getByLabelText("Your run so far")).getAllByRole("button")).toHaveLength(2),
    );
    await user.keyboard("s{Enter}");
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Saved Run from Rain"));
    expect(tracks()).toEqual(["Kerri Chandler — Rain", "Theo Parrish — Falling Up"]);
    expect(highlighted()).toBe("Kerri Chandler — Rain");
    expect(screen.getByRole("region", { name: "Run" })).not.toHaveTextContent("marked");
  });

  it("keeps keys away from the run underneath", async () => {
    const user = await renderApp();
    await user.keyboard("{Alt>}u{/Alt}{F3}");
    await within(await screen.findByRole("listbox", { name: "Suggestions" })).findByRole("option", {
      name: "Kerri Chandler — Rain",
    });
    await user.keyboard("f");
    const steps = () => within(screen.getByLabelText("Your run so far")).getAllByRole("button");
    await waitFor(() => expect(steps()).toHaveLength(2));
    expect(screen.queryByRole("button", { name: "8Remove" })).not.toBeInTheDocument();
    await user.keyboard("{Delete}{Shift>}{ArrowDown}{/Shift}{F8}{F3}kr");
    expect(screen.getByRole("button", { name: "Runs" })).toHaveAttribute("aria-current", "page");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(steps()).toHaveLength(2);
    await user.keyboard("{Escape}");
    expect(tracks()).toEqual(["Moodymann — Shades of Jae", "Kerri Chandler — Rain"]);
    expect(screen.getByRole("region", { name: "Run" })).not.toHaveTextContent("marked");
  });

  it.each<[string, (user: User) => Promise<void>]>([
    ["Space", (user) => user.keyboard(" ")],
    ["n", (user) => user.keyboard("n")],
    ["p", (user) => user.keyboard("p")],
    ["The Deck's play button", (user) => user.click(within(deck()).getByRole("button", { name: "Play" }))],
    ["The Deck's next button", (user) => user.click(within(deck()).getByRole("button", { name: "Next" }))],
  ])("%s starts the suggestions, not the crate underneath, when nothing is loaded", async (_label, press) => {
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await renderApp();
    await user.keyboard("{ArrowDown}{F3}");
    const panel = await screen.findByRole("listbox", { name: "Suggestions" });
    await within(panel).findByRole("option", { name: "Kerri Chandler — Rain" });
    await user.keyboard("{ArrowDown}");
    await press(user);
    expect(play).toHaveBeenCalledTimes(1);
    expect((play.mock.contexts[0] as HTMLAudioElement).src).toMatch(/path=%2Fmusic%2Fc\.mp3/);
    expect(within(panel).getByRole("option", { selected: true })).toHaveAccessibleName(
      "Kerri Chandler — Rain",
    );
    await user.keyboard("{Escape}");
    expect(highlighted()).toBe("Theo Parrish — Falling Up");
  });

  it("explains how suggestions are picked, labels your run and names each step on hover", async () => {
    const user = await renderApp();
    await user.keyboard("{F3}");
    expect(screen.getByRole("region", { name: "What goes next" })).toHaveTextContent(
      "Mixable within ±6% pitch and a Camelot-compatible key, ranked mostly by how alike they sound. → adds the highlighted track to your run, ← takes the last one off and S saves the run to the Runs tab.",
    );
    expect(screen.getByLabelText("Your run so far")).toHaveTextContent(/^Your run: ?1 Shades of Jae$/);
    await within(await screen.findByRole("listbox", { name: "Suggestions" })).findByRole("option", {
      name: "Kerri Chandler — Rain",
    });
    await user.keyboard("f");
    const steps = () => within(screen.getByLabelText("Your run so far")).getAllByRole("button");
    await waitFor(() => expect(steps()).toHaveLength(2));
    expect(steps().map((step) => step.title)).toEqual([
      "Back to Moodymann — Shades of Jae",
      "Kerri Chandler — Rain",
    ]);
  });

  it("leaves the run so far out of what goes next", async () => {
    const asked: string[][] = [];
    server.use(
      http.get("/api/next", ({ request }) => {
        const query = new URL(request.url).searchParams;
        asked.push(query.getAll("run"));
        return HttpResponse.json({ path: query.get("path"), suggestions: suggestions() });
      }),
    );
    const user = await renderApp();
    await user.keyboard("{F3}");
    await within(await screen.findByRole("listbox", { name: "Suggestions" })).findByRole("option", {
      name: "Kerri Chandler — Rain",
    });
    await user.keyboard("f");
    await waitFor(() => expect(asked).toHaveLength(2));
    expect(asked).toEqual([["/music/a.mp3"], ["/music/a.mp3", "/music/c.mp3"]]);
  });

  it("shows each suggestion's tempo, key, styles and folder", async () => {
    server.use(
      http.get("/api/next", () =>
        HttpResponse.json({
          path: "/music/c.mp3",
          suggestions: [
            { path: "/music/a.mp3", score: 0.8, sound: 0.76, key: "−1 key", tempo: "−4.7%", energy: "drops" },
          ],
        }),
      ),
    );
    const user = await renderApp();
    await user.keyboard("{End}{F3}");
    const panel = within(screen.getByRole("region", { name: "What goes next" }));
    const row = await panel.findByRole("option", { name: "Moodymann — Shades of Jae" });
    expect(row).toHaveTextContent(/Shades of Jae\s*118\.2\s*8A\s*76%\s*−1 key\s*−4\.7%\s*drops/);
    expect(row).toHaveAttribute("title", "Moodymann — Shades of Jae\nFolder: Tunes");
    expect(panel.getByText("Styles").parentElement).toHaveTextContent(
      /Folder Tunes Styles Deep House\s*Soul Family House/,
    );
    expect(panel.getByTitle("From Discogs")).toHaveTextContent("Deep House");
    expect(panel.getByTitle("Heard in the audio")).toHaveTextContent("Soul");
  });

  it("keeps the run you're building while you look at another tab", async () => {
    const user = await renderApp();
    await user.keyboard("{F3}");
    await within(await screen.findByRole("listbox", { name: "Suggestions" })).findByRole("option", {
      name: "Kerri Chandler — Rain",
    });
    await user.keyboard("f");
    const steps = () => within(screen.getByLabelText("Your run so far")).getAllByRole("button");
    await waitFor(() => expect(steps()).toHaveLength(2));
    await user.keyboard("{Alt>}m{/Alt}");
    await screen.findByRole("listbox", { name: "Tracks in this mix" });
    expect(screen.getByRole("button", { name: "5Mix" })).toBeEnabled();
    await user.keyboard("{Alt>}l{/Alt}");
    expect(await screen.findByRole("button", { name: "5Update" })).toBeEnabled();
    await user.keyboard("{Alt>}c{/Alt}");
    expect(steps().map((step) => step.textContent)).toEqual(["1 Shades of Jae", "2 Rain"]);
    expect(screen.getByRole("button", { name: "5" })).toBeDisabled();
  });
});

group("runs", () => {
  it("says where tempo playlists and runs live in rekordbox", async () => {
    const user = await renderApp();
    await user.keyboard("{Alt>}t{/Alt}");
    expect(screen.getByTitle("By tempo › 120–123 BPM")).toBeInTheDocument();
    expect(screen.getByText(/\(Crate › Mix in rekordbox\)/)).toBeInTheDocument();
    await user.keyboard("{Alt>}u{/Alt}");
    expect(screen.getByText(/\(Crate › Runs in rekordbox\)/)).toHaveTextContent(
      "Runs (Crate › Runs in rekordbox) keep the order you built them in. They reach rekordbox at the next library update and your USB stick at the next write. Changes save straight away.",
    );
  });

  it("says what a run is and how to build one when there are none", async () => {
    server.use(http.get("/api/library", () => HttpResponse.json({ ...library(), runs: [] })));
    const user = await renderApp();
    await user.keyboard("{Alt>}u{/Alt}");
    expect(
      within(screen.getByRole("region", { name: "Run" }))
        .getAllByRole("paragraph")
        .map((line) => line.textContent),
    ).toEqual([
      "No runs yet. A run is a chain of tracks that mix one into the next, in the order you'll play them.",
      "To build one, open Crates (Alt+C), highlight a track and press F3 to see what goes next. → adds the highlighted track, ← takes the last one off and S saves the run.",
    ]);
  });

  it("builds and saves a run with the keys the empty Runs tab gives", async () => {
    server.use(http.get("/api/library", () => HttpResponse.json({ ...library(), runs: [] })));
    const posted = capture<SavedRuns>("post", "/api/runs", (body) => ({
      saved: body.runs.length,
      runs: body.runs,
    }));
    const user = await renderApp();
    await user.keyboard("{Alt>}u{/Alt}{Alt>}c{/Alt}{F3}");
    const panel = within(await screen.findByRole("listbox", { name: "Suggestions" }));
    await panel.findByRole("option", { name: "Kerri Chandler — Rain" });
    const steps = () => within(screen.getByLabelText("Your run so far")).getAllByRole("button");
    await user.keyboard("{ArrowRight}");
    await waitFor(() => expect(steps()).toHaveLength(2));
    await user.keyboard("{ArrowLeft}");
    await waitFor(() => expect(steps()).toHaveLength(1));
    await panel.findByRole("option", { name: "Kerri Chandler — Rain" });
    await user.keyboard("{ArrowRight}");
    await waitFor(() => expect(steps()).toHaveLength(2));
    await user.keyboard("s{Enter}");
    await waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0]?.runs).toEqual([expect.objectContaining({ tracks: ["/music/a.mp3", "/music/c.mp3"] })]);
    expect(screen.getByRole("button", { name: "Runs" })).toHaveAttribute("aria-current", "page");
  });

  it("lists the keys for building a run in Help", async () => {
    const user = await renderApp();
    await user.keyboard("?");
    const help = within(screen.getByRole("dialog", { name: "Help" }));
    const rows = (heading: string) =>
      [...(help.getByText(heading).nextElementSibling?.children ?? [])].map((cell) => cell.textContent);
    expect(rows("Building runs")).toEqual([
      "F3  →",
      "What goes next after this track",
      "→  F",
      "Add the highlighted track to your run",
      "←  B",
      "Take the last track off your run",
      "S",
      "Save the run to the Runs tab",
      "Esc",
      "Close without saving the run",
    ]);
    expect(rows("Listening")).not.toContain("What goes next after this track");
  });

  it("marks tracks in runs but not in tempo playlists", async () => {
    const user = await renderApp();
    await user.keyboard("{Alt>}t{/Alt}");
    const row = (name: string) =>
      within(screen.getByRole("listbox", { name: "Tracks" })).getByRole("option", { name });
    await user.keyboard("[ControlLeft>]");
    await user.click(row("Moodymann — Shades of Jae"));
    await user.keyboard("[/ControlLeft][ShiftLeft>]");
    await user.click(row("Theo Parrish — Falling Up"));
    await user.keyboard("[/ShiftLeft]");
    expect(highlighted()).toBe("Theo Parrish — Falling Up");
    expect(row("Moodymann — Shades of Jae")).not.toHaveTextContent("√");
    expect(row("Theo Parrish — Falling Up")).not.toHaveTextContent("√");
    await user.keyboard("{Alt>}u{/Alt}x");
    expect(row("Moodymann — Shades of Jae")).toHaveTextContent("√");
    await user.keyboard("{Control>}a{/Control}");
    expect(screen.getByRole("region", { name: "Run" })).toHaveTextContent("2 marked");
  });

  it("renames a run and saves it straight away", async () => {
    const posted = capture<SavedRuns>("post", "/api/runs", (body) => ({
      saved: body.runs.length,
      runs: body.runs,
    }));
    const user = await renderApp();
    await user.keyboard("{Alt>}u{/Alt}{F4}");
    const name = within(screen.getByRole("dialog", { name: "Rename run" })).getByLabelText("Name");
    expect(name).toHaveValue("Run from Shades of Jae");
    await user.keyboard("Sunrise{Enter}");
    await waitFor(() =>
      expect(posted[0]?.runs).toEqual([expect.objectContaining({ id: "run-1", name: "Sunrise" })]),
    );
  });

  it("takes a track out of a run and deletes runs that end up empty", async () => {
    const posted = capture<SavedRuns>("post", "/api/runs", (body) => ({
      saved: body.runs.length,
      runs: body.runs,
    }));
    const user = await renderApp();
    await user.keyboard("{Alt>}u{/Alt}{Delete}");
    await waitFor(() => expect(posted[0]?.runs[0]?.tracks).toEqual(["/music/c.mp3"]));
    await user.keyboard("{Delete}");
    await waitFor(() => expect(posted[1]).toEqual({ runs: [], deleted: ["run-1"] }));
    expect(screen.getByText(/No runs yet/)).toBeInTheDocument();
  });

  it("lists run tracks that have left the library so they can be taken out", async () => {
    const run: Playlist = {
      id: "run-1",
      name: "Run from Shades of Jae",
      folder: "Runs",
      description: "",
      tracks: ["/music/a.mp3", "/music/Gone.flac", "/music/c.mp3"],
    };
    server.use(http.get("/api/library", () => HttpResponse.json({ ...library(), runs: [run] })));
    const posted = capture<SavedRuns>("post", "/api/runs", (body) => ({
      saved: body.runs.length,
      runs: body.runs,
    }));
    const user = await renderApp();
    await user.keyboard("{Alt>}u{/Alt}{ArrowDown}");
    expect(highlighted()).toBe("Gone.flac (not in your library)");
    expect(screen.getByRole("region", { name: "Run" })).toHaveTextContent(
      "3 tracks, in the order you built them",
    );
    await user.keyboard("{Delete}");
    await waitFor(() => expect(posted[0]?.runs[0]?.tracks).toEqual(["/music/a.mp3", "/music/c.mp3"]));
  });

  it("can't audition a run whose tracks have all left the library", async () => {
    const run: Playlist = {
      id: "run-1",
      name: "Run from Gone",
      folder: "Runs",
      description: "",
      tracks: ["/music/Gone.flac"],
    };
    server.use(http.get("/api/library", () => HttpResponse.json({ ...library(), runs: [run] })));
    const user = await renderApp();
    await user.keyboard("{Alt>}u{/Alt}");
    expect(highlighted()).toBe("Gone.flac (not in your library)");
    expect(screen.getByRole("button", { name: "Audition" })).toBeDisabled();
    for (const name of ["Previous", "Play", "Next"]) {
      expect(within(deck()).getByRole("button", { name })).toBeDisabled();
    }
  });

  it("takes out only the track whose ✕ you click", async () => {
    const posted = capture<SavedRuns>("post", "/api/runs", (body) => ({
      saved: body.runs.length,
      runs: body.runs,
    }));
    const user = await renderApp();
    await user.keyboard("{Alt>}u{/Alt}");
    const row = (name: string) =>
      within(screen.getByRole("listbox", { name: "Tracks" })).getByRole("option", { name });
    await user.click(within(row("Moodymann — Shades of Jae")).getByRole("button", { name: "Mark" }));
    await user.click(
      within(row("Kerri Chandler — Rain")).getByRole("button", { name: "Take out of this run" }),
    );
    await waitFor(() => expect(posted[0]?.runs[0]?.tracks).toEqual(["/music/a.mp3"]));
    expect(row("Moodymann — Shades of Jae")).toHaveTextContent("√");
  });

  it("says what the run buttons do on hover", async () => {
    const user = await renderApp();
    await user.keyboard("{Alt>}u{/Alt}");
    expect(screen.getByRole("button", { name: "Make a mix from this run" })).toHaveAttribute(
      "title",
      "Render this run as one DJ mix, in this order (K)",
    );
    expect(
      within(screen.getByRole("listbox", { name: "Tracks" })).getAllByRole("button", {
        name: "Take out of this run",
      })[0],
    ).toHaveAttribute("title", "Take out of this run");
  });

  it("keeps saying runs aren't saved until F9 gets them through", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const posted = capture<SavedRuns>("post", "/api/runs", (body) => ({
      saved: body.runs.length,
      runs: body.runs,
    }));
    server.use(
      http.post("/api/runs", () => HttpResponse.json({ error: "disk full" }, { status: 500 }), {
        once: true,
      }),
    );
    const user = await renderApp();
    await user.keyboard("{Alt>}u{/Alt}{Delete}");
    await waitFor(() =>
      expect(screen.getByRole("status")).toHaveTextContent("Couldn't save your runs: disk full"),
    );
    vi.advanceTimersByTime(6000);
    await waitFor(() =>
      expect(screen.getByRole("status")).toHaveTextContent("Runs not saved · F9 tries again"),
    );
    await user.keyboard("{Alt>}c{/Alt}{F9}");
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Saved your runs"));
    expect(posted).toEqual([{ runs: [expect.objectContaining({ tracks: ["/music/c.mp3"] })], deleted: [] }]);
    vi.advanceTimersByTime(6000);
    await waitFor(() => expect(screen.queryByRole("status")).not.toBeInTheDocument());
  });

  it("keeps a run that didn't save through a library update, so F9 saves your copy", async () => {
    const posted = capture<SavedRuns>("post", "/api/runs", (body) => ({
      saved: body.runs.length,
      runs: body.runs,
    }));
    server.use(
      http.post("/api/runs", () => HttpResponse.json({ error: "disk full" }, { status: 500 }), {
        once: true,
      }),
    );
    const user = await renderApp();
    await user.keyboard("{Alt>}u{/Alt}{Delete}");
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Couldn't save your runs"));
    await user.keyboard("{Alt>}l{/Alt}");
    await screen.findByText("3,412");
    server.use(
      http.get("/api/pipeline", () =>
        HttpResponse.json(
          pipelineStatus({
            state: "done",
            steps: [pipelineStep("cluster", { state: "done", summary: "Built 38 crates" })],
          }),
        ),
      ),
    );
    await user.keyboard("{F5}");
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Library updated"));
    await user.keyboard("{Alt>}u{/Alt}");
    expect(tracks()).toEqual(["Kerri Chandler — Rain"]);
    await user.keyboard("{F9}");
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Saved your runs"));
    expect(posted).toEqual([{ runs: [expect.objectContaining({ tracks: ["/music/c.mp3"] })], deleted: [] }]);
  });
});

async function openMixes() {
  const user = await renderApp();
  await user.keyboard("{Alt>}m{/Alt}");
  await screen.findByRole("listbox", { name: "Tracks in this mix" });
  return user;
}

function mixList(): HTMLElement {
  return screen.getByRole("listbox", { name: "Mixes" });
}

const SUNDAY: MixSummary = {
  id: "20261215-2000-sunday",
  name: "Sunday",
  created: "2026-12-15T20:00:00",
  seconds: 4200,
  tracks: 2,
  verdict: "good",
  file: "mix.mp3",
};

group("mixes", () => {
  it("lists mixes by month and opens the newest", async () => {
    await openMixes();
    expect(screen.getByText("■ December 2026")).toBeInTheDocument();
    expect(screen.getByText("■ November 2026")).toBeInTheDocument();
    expect(within(mixList()).getByRole("option", { name: /House journey/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(
      within(screen.getByRole("listbox", { name: "Tracks in this mix" }))
        .getAllByRole("option")
        .map((row) => row.getAttribute("aria-label")),
    ).toEqual(["Moodymann — Shades of Jae", "Kerri Chandler — Rain"]);
    expect(
      screen.getByText(
        "15 Dec, 05:56 · 8 min · 2 tracks · House · journey arc · −14.2 LUFS · peak −0.9 dBTP",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText(/bass swap, 16 bars/)).toHaveTextContent(/good.*A's outro starts after the swap/);
  });

  it("says on each row when the mix was made, with its length and tracks on hover", async () => {
    await openMixes();
    const house = within(mixList()).getByRole("option", { name: /House journey/ });
    expect(house).toHaveTextContent(/House journey.*15 Dec, 05:56\s*61m/);
    expect(house).toHaveAttribute("title", "House journey\n15 Dec, 05:56 · 61 min · 2 tracks");
    expect(within(mixList()).getByRole("option", { name: /Techno peak/ })).toHaveTextContent(
      /Techno peak.*2 Nov, 21:00\s*30m/,
    );
  });

  it("rounds the mix's times to the second, as its tracklist does", async () => {
    const mix = mixDocument();
    server.use(
      http.get("/api/mixes/:id", () =>
        HttpResponse.json({
          ...mix,
          tracks: mix.tracks.map((track, index) => (index === 1 ? { ...track, start: 245.6 } : track)),
          transitions: mix.transitions.map((transition) => ({ ...transition, origin: 229.5 })),
        }),
      ),
    );
    await openMixes();
    expect(screen.getByRole("option", { name: "Kerri Chandler — Rain" })).toHaveTextContent("04:06");
    expect(screen.getByTitle("Jump to this transition")).toHaveTextContent("03:50");
  });

  it("names each track and transition on the timeline and shades the blends", async () => {
    await openMixes();
    const timeline = screen.getByRole("slider", { name: "Mix timeline" });
    const first = within(timeline).getByTitle(/^1\. Moodymann/);
    expect(first).toHaveAttribute("title", "1. Moodymann — Shades of Jae\n00:00 – 04:20");
    expect(first).toHaveTextContent(/^█+▒▒▒$/);
    const second = within(timeline).getByTitle(/^2\. Kerri Chandler/);
    expect(second).toHaveAttribute("title", "2. Kerri Chandler — Rain\n03:50 – 08:00");
    expect(second).toHaveTextContent(/^▒▒▒█+$/);
    expect(within(timeline).getByTitle(/^Shades of Jae → Rain/)).toHaveAttribute(
      "title",
      "Shades of Jae → Rain\nbass swap, 16 bars · good\n03:50 – 04:20\nA's outro starts after the swap",
    );
  });

  it("draws the timeline of a mix that was only planned, without offering to play it", async () => {
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    server.use(
      http.get("/api/mixes/20261102-2100-techno-peak", () =>
        HttpResponse.json({
          ...mixDocument(),
          id: "20261102-2100-techno-peak",
          name: "Techno peak",
          file: null,
          report: null,
        }),
      ),
    );
    const user = await openMixes();
    await user.click(within(mixList()).getByRole("option", { name: /Techno peak/ }));
    const plan = await screen.findByRole("img", { name: "Mix timeline" });
    expect(within(plan).getByTitle(/^2\. Kerri Chandler/)).toHaveTextContent(/^▒▒▒█+$/);
    expect(screen.queryByRole("slider", { name: "Mix timeline" })).not.toBeInTheDocument();
    expect(screen.queryAllByRole("button", { name: "Play from here" })).toHaveLength(0);
    expect(screen.queryAllByTitle("Jump to this transition")).toHaveLength(0);
    await user.click(plan);
    await user.keyboard("{ArrowRight}{Enter}");
    expect(play).not.toHaveBeenCalled();
  });

  it("swaps the phase column for why each track was picked, with W or its heading", async () => {
    const user = await openMixes();
    const rain = () => screen.getByRole("option", { name: "Kerri Chandler — Rain" });
    expect(rain()).toHaveTextContent(/build$/);
    await user.keyboard("w");
    expect(rain()).toHaveTextContent(/lifts the energy a notch$/);
    expect(screen.getByRole("option", { name: "Moodymann — Shades of Jae" })).toHaveTextContent(/start$/);
    await user.click(screen.getByTitle("Show each track's phase again (W)"));
    expect(rain()).toHaveTextContent(/build$/);
    await user.click(screen.getByTitle("Show why each track was picked (W)"));
    expect(rain()).toHaveTextContent(/lifts the energy a notch$/);
  });

  it("keeps a play button showing on the highlighted mix track", async () => {
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await openMixes();
    const playButton = (name: string) =>
      within(screen.getByRole("option", { name })).getByRole("button", { name: "Play from here" });
    expect(playButton("Moodymann — Shades of Jae")).toHaveTextContent("►");
    await user.click(screen.getByRole("option", { name: "Kerri Chandler — Rain" }));
    expect(play).not.toHaveBeenCalled();
    expect(playButton("Moodymann — Shades of Jae").textContent).toBe("");
    expect(playButton("Kerri Chandler — Rain")).toHaveTextContent("►");
    expect(playButton("Kerri Chandler — Rain")).toHaveAttribute("title", "Play from here (Enter)");
    await user.click(playButton("Kerri Chandler — Rain"));
    expect((play.mock.contexts[0] as HTMLAudioElement).currentTime).toBe(245);
    expect(playButton("Kerri Chandler — Rain")).toHaveTextContent("♫");
  });

  it("plays the mix from the highlighted track", async () => {
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await openMixes();
    await user.keyboard("{ArrowRight}{ArrowDown}{Enter}");
    expect(play).toHaveBeenCalledTimes(1);
    const audio = play.mock.contexts[0] as HTMLAudioElement;
    expect(audio.src).toMatch(/\/mixes\/20261215-0556-house-journey\/mix\.mp3$/);
    expect(audio.currentTime).toBe(245);
    expect(screen.getByRole("region", { name: "Deck" })).toHaveTextContent(
      /House journey ▸ Kerri Chandler — Rain/,
    );
    expect(screen.getByText("Pitch").nextElementSibling).toHaveTextContent("−1 semitone");
  });

  it("jumps to the next track of the mix on screen with n", async () => {
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await openMixes();
    await user.keyboard("n");
    const audio = play.mock.contexts.at(-1) as HTMLAudioElement;
    expect(audio.src).toMatch(/\/mixes\/20261215-0556-house-journey\/mix\.mp3$/);
    expect(audio.currentTime).toBe(245);
    expect(deck()).toHaveTextContent(/House journey ▸ Kerri Chandler — Rain/);
  });

  it("picks the mix on screen up where you left it with Space", async () => {
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await openMixes();
    await user.keyboard("{ArrowRight}{ArrowDown}{Enter}");
    const audio = play.mock.contexts[0] as HTMLAudioElement;
    audio.dispatchEvent(new Event("timeupdate"));
    await user.keyboard("{Alt>}c{/Alt}{Enter}");
    expect(audio.src).toMatch(/\/snippet\?path=%2Fmusic%2Fa\.mp3/);
    await user.keyboard("{Alt>}m{/Alt}");
    expect(await screen.findByRole("slider", { name: "Mix timeline" })).toHaveAttribute(
      "aria-valuenow",
      "245",
    );
    await user.keyboard(" ");
    expect(audio.src).toMatch(/mix\.mp3$/);
    expect(audio.currentTime).toBe(245);
    expect(screen.getByRole("button", { name: "║ Pause" })).toBeInTheDocument();
    await user.keyboard(" ");
    expect(screen.getByRole("button", { name: "► Play" })).toBeInTheDocument();
  });

  it("makes a mix with the chosen settings and opens it when it's done", async () => {
    const started = capture<Partial<MixOptions>>("post", "/api/mixes", () =>
      idleJob({ state: "running", stage: "planning" }),
    );
    const user = await openMixes();
    await user.keyboard("{F5}");
    const dialog = screen.getByRole("dialog", { name: "Make a mix" });
    await user.click(within(dialog).getByRole("radio", { name: "Techno" }));
    await user.click(within(dialog).getByRole("button", { name: "Longer" }));
    await user.keyboard("{Alt>}a{/Alt}");
    expect(within(dialog).getByRole("radio", { name: /^Journey/ })).toHaveFocus();
    await user.click(within(dialog).getByRole("radio", { name: /^Peak/ }));
    await user.keyboard("{Alt>}s{/Alt}rain{Enter}");
    expect(within(dialog).getByRole("button", { name: "Let the arc choose the opener" })).toHaveFocus();
    expect(within(dialog).getByRole("radio", { name: "House" })).toBeChecked();
    await user.type(within(dialog).getByLabelText("Name"), "Sunday");
    await user.click(within(dialog).getByRole("checkbox", { name: /Quick preview/ }));
    server.use(
      http.get("/api/mixes/job", () => HttpResponse.json(idleJob({ state: "done", mix: SUNDAY.id }))),
      http.get("/api/mixes", () => HttpResponse.json([SUNDAY, ...mixSummaries()])),
      http.get(`/api/mixes/${SUNDAY.id}`, () =>
        HttpResponse.json({ ...mixDocument(), id: SUNDAY.id, name: "Sunday" }),
      ),
    );
    await user.click(within(dialog).getByRole("button", { name: "Make the mix" }));
    expect(started).toEqual([
      {
        family: "House",
        minutes: 70,
        arc: "peak",
        start: "/music/c.mp3",
        seed: 0,
        preview: true,
        name: "Sunday",
      },
    ]);
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Made “Sunday”"));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await waitFor(() =>
      expect(within(mixList()).getByRole("option", { name: /Sunday/ })).toHaveAttribute(
        "aria-selected",
        "true",
      ),
    );
    expect(within(mixList()).getByRole("option", { name: /Sunday/ })).toHaveTextContent(/new/);
  });

  it("offers only the library's families and opens on its usual one", async () => {
    server.use(
      http.get("/api/library", () =>
        HttpResponse.json({ ...library(), families: ["Techno", "Trance"], default_family: "Trance" }),
      ),
    );
    const user = await openMixes();
    await user.keyboard("{F5}");
    const dialog = screen.getByRole("dialog", { name: "Make a mix" });
    const family = within(dialog).getByRole("radiogroup", { name: "Family" });
    expect(within(family).getAllByRole("radio")).toHaveLength(2);
    expect(within(family).getByRole("radio", { name: "Techno" })).not.toBeChecked();
    await user.keyboard("{Alt>}s{/Alt}rain{Enter}");
    expect(within(dialog).getByRole("radio", { name: "Trance" })).toBeChecked();
  });

  it("says when no family has enough tracks to mix", async () => {
    server.use(
      http.get("/api/library", () => HttpResponse.json({ ...library(), families: [], default_family: null })),
    );
    const user = await openMixes();
    await user.keyboard("{F5}");
    const dialog = screen.getByRole("dialog", { name: "Make a mix" });
    expect(
      within(dialog).getByText("None of your dance families has enough tracks to mix yet."),
    ).toBeInTheDocument();
    expect(within(dialog).queryByRole("radio", { name: "House" })).not.toBeInTheDocument();
  });

  it("follows a mix that's being made from the moment the app opens", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const answers = [idleJob({ state: "running", stage: "rendering" })];
    server.use(
      http.get("/api/mixes/job", () =>
        HttpResponse.json(answers.shift() ?? idleJob({ state: "done", mix: SUNDAY.id })),
      ),
      http.get("/api/mixes", () => HttpResponse.json([SUNDAY, ...mixSummaries()])),
      http.get(`/api/mixes/${SUNDAY.id}`, () =>
        HttpResponse.json({ ...mixDocument(), id: SUNDAY.id, name: "Sunday" }),
      ),
    );
    const user = await renderApp();
    await vi.waitFor(async () => {
      await vi.advanceTimersByTimeAsync(2000);
      expect(screen.getByRole("status")).toHaveTextContent("Made “Sunday”");
    });
    await user.keyboard("{Alt>}m{/Alt}");
    const sunday = await within(mixList()).findByRole("option", { name: /Sunday/ });
    expect(sunday).toHaveTextContent(/new/);
    expect(sunday).toHaveAttribute("aria-selected", "true");
  });

  it("keeps a mix's outcome on show until the Mixes tab is opened", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const answers = [idleJob({ state: "running", stage: "rendering" })];
    server.use(
      http.get("/api/mixes/job", () =>
        HttpResponse.json(
          answers.shift() ?? idleJob({ state: "failed", stage: "rendering", error: "disk full" }),
        ),
      ),
    );
    const user = await renderApp();
    await vi.waitFor(async () => {
      await vi.advanceTimersByTimeAsync(2000);
      expect(screen.getByRole("status")).toHaveTextContent("The mix failed: see Mixes");
    });
    await vi.advanceTimersByTimeAsync(10_000);
    expect(screen.getByRole("status")).toHaveTextContent("The mix failed: see Mixes");
    await user.keyboard("{Alt>}m{/Alt}");
    const make = await within(mixList()).findByRole("option", { name: /Make a mix/ });
    expect(make).toHaveTextContent("failed");
    expect(make).toHaveAttribute("title", "The last mix failed while rendering: disk full");
    expect(screen.getByRole("status")).toHaveTextContent("The mix failed: see Mixes");
    await vi.advanceTimersByTimeAsync(6000);
    await waitFor(() => expect(screen.queryByRole("status")).not.toBeInTheDocument());
  });

  it.each<[string, (user: User) => Promise<void>, string]>([
    [
      "unsaved crate changes",
      async (user) => {
        await user.keyboard("{F7}");
        await user.type(screen.getByLabelText("Name"), "Keep{Enter}");
      },
      "Unsaved changes · F9 saves",
    ],
    [
      "runs that didn't save",
      async (user) => {
        server.use(
          http.post("/api/runs", () => HttpResponse.json({ error: "disk full" }, { status: 500 }), {
            once: true,
          }),
        );
        await user.keyboard("{Alt>}u{/Alt}{Delete}");
        await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Couldn't save your runs"));
      },
      "Runs not saved · F9 tries again",
    ],
  ])("keeps flagging %s over a mix's outcome until F9 saves them", async (_label, leave, flag) => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const job = { now: idleJob({ state: "running", stage: "rendering" }) };
    server.use(
      http.get("/api/mixes/job", () => HttpResponse.json(job.now)),
      http.get("/api/mixes", () => HttpResponse.json([SUNDAY, ...mixSummaries()])),
    );
    const user = await renderApp();
    await leave(user);
    job.now = idleJob({ state: "done", mix: SUNDAY.id });
    await vi.waitFor(async () => {
      await vi.advanceTimersByTimeAsync(2000);
      expect(screen.getByRole("status")).toHaveTextContent("Made “Sunday”");
    });
    await vi.advanceTimersByTimeAsync(6000);
    expect(screen.getByRole("status")).toHaveTextContent(flag);
    await user.keyboard("{F9}");
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(/^Saved/));
    await vi.advanceTimersByTimeAsync(6000);
    expect(screen.getByRole("status")).toHaveTextContent("Made “Sunday”");
  });

  it("holds off making a mix from a run while another is being made", async () => {
    const started = capture<Partial<MixOptions>>("post", "/api/mixes", () =>
      idleJob({ state: "running", stage: "planning" }),
    );
    server.use(
      http.get("/api/mixes/job", () =>
        HttpResponse.json(idleJob({ state: "running", stage: "rendering", share: 0.5 })),
      ),
    );
    const user = await renderApp();
    await user.keyboard("{Alt>}u{/Alt}");
    await waitFor(() => expect(screen.getByRole("button", { name: "5Mix" })).toBeDisabled());
    expect(screen.getByRole("button", { name: "Make a mix from this run" })).toBeDisabled();
    await user.keyboard("k{F5}");
    await user.click(screen.getByRole("button", { name: "Make a mix from this run" }));
    expect(screen.getByRole("button", { name: "Runs", current: "page" })).toBeInTheDocument();
    expect(started).toEqual([]);
  });

  it("keeps the form open when another mix is still being made", async () => {
    const busy = idleJob({ state: "running", stage: "rendering", share: 0.5 });
    const user = await openMixes();
    server.use(
      http.post("/api/mixes", () => HttpResponse.json(busy, { status: 409 })),
      http.get("/api/mixes/job", () => HttpResponse.json(busy)),
    );
    await user.keyboard("{F5}");
    const dialog = screen.getByRole("dialog", { name: "Make a mix" });
    await user.click(within(dialog).getByRole("button", { name: "Make the mix" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "Another mix is still being made. Wait for it to finish first.",
    );
    await waitFor(() =>
      expect(within(mixList()).getByRole("option", { name: /Make a mix/ })).toHaveTextContent("50%"),
    );
  });

  it("gives the tempo and key of each opener it finds and of the one picked", async () => {
    const user = await openMixes();
    await user.keyboard("{F5}{Alt>}s{/Alt}phylyps");
    const dialog = screen.getByRole("dialog", { name: "Make a mix" });
    expect(within(dialog).getByRole("option", { name: /Phylyps/ })).toHaveTextContent(
      "Basic Channel — Phylyps 128.5 BPM · 4A · Techno · Tunes",
    );
    await user.keyboard("{Enter}");
    expect(within(dialog).getByText("Basic Channel — Phylyps · 128.5 BPM · 4A")).toBeInTheDocument();
  });

  it("doesn't make a mix when Enter is pressed on an opener search that found nothing", async () => {
    const started = capture<Partial<MixOptions>>("post", "/api/mixes", () =>
      idleJob({ state: "running", stage: "planning" }),
    );
    const user = await openMixes();
    await user.keyboard("{F5}{Alt>}s{/Alt}rainn{Enter}");
    const dialog = screen.getByRole("dialog", { name: "Make a mix" });
    expect(within(dialog).getByText("No tracks match. Esc clears the search.")).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(within(dialog).getByRole("searchbox", { name: "Search the library for an opener" })).toHaveValue(
      "",
    );
    expect(within(dialog).queryByText(/No tracks match/)).not.toBeInTheDocument();
    await user.keyboard("{Enter}");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(started).toEqual([expect.objectContaining({ start: null })]);
  });

  it("holds off making another mix until the one being made is done", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const started = capture<Partial<MixOptions>>("post", "/api/mixes", () =>
      idleJob({ state: "running", stage: "planning" }),
    );
    const job = { now: idleJob({ state: "running", stage: "rendering", share: 0.5 }) };
    const user = await openMixes();
    server.use(http.get("/api/mixes/job", () => HttpResponse.json(job.now)));
    await user.keyboard("{F5}{Enter}");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await user.keyboard("{F5}");
    const dialog = screen.getByRole("dialog", { name: "Make a mix" });
    const make = within(dialog).getByRole("button", { name: "Make the mix" });
    expect(make).toBeDisabled();
    expect(dialog).toHaveTextContent(
      "Making House journey · Rendering · 50%. You can make the next one once it's done.",
    );
    expect(within(dialog).getByText("Making House journey · Rendering")).toHaveAttribute("role", "status");
    await user.keyboard("{Enter}");
    job.now = idleJob({ state: "failed", stage: "rendering", error: "disk full" });
    await vi.waitFor(async () => {
      await vi.advanceTimersByTimeAsync(2000);
      expect(make).toBeEnabled();
    });
    expect(within(dialog).queryByText(/next one once it's done/)).not.toBeInTheDocument();
    expect(started).toHaveLength(1);
  });

  it("scrubs through the mix by dragging along the timeline", async () => {
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await openMixes();
    const timeline = sized(screen.getByRole("slider", { name: "Mix timeline" }), 480);
    await user.pointer({ keys: "[MouseLeft>]", target: timeline, coords: { clientX: 120 } });
    const audio = play.mock.contexts[0] as HTMLAudioElement;
    expect(audio.currentTime).toBe(120);
    await user.pointer({ target: timeline, coords: { clientX: 300 } });
    expect(audio.currentTime).toBe(300);
    await user.pointer({ keys: "[/MouseLeft]", target: timeline });
    expect(deck()).toHaveTextContent(/House journey ▸ Kerri Chandler — Rain/);
  });

  it("downloads the open mix's MP3, cue sheet and tracklist with 3, S and T", async () => {
    const clicked = vi.spyOn(HTMLElement.prototype, "click").mockImplementation(() => undefined);
    const user = await openMixes();
    expect(screen.getByRole("link", { name: "MP3" })).toHaveAttribute(
      "title",
      "Download the mix as an MP3 (3)",
    );
    expect(screen.getByRole("link", { name: "Cue sheet" })).toHaveAttribute(
      "href",
      expect.stringMatching(/\/mix\.cue$/),
    );
    await user.keyboard("3st");
    expect(clicked.mock.contexts.map((link) => (link as HTMLElement).getAttribute("download"))).toEqual([
      "House journey.mp3",
      "House journey.cue",
      "House journey.txt",
    ]);
  });

  it("shows the open mix in Finder", async () => {
    const revealed = capture<{ path: string }>("post", "/api/reveal", (body) => ({ revealed: body.path }));
    const user = await openMixes();
    await user.click(screen.getByRole("button", { name: "Show in Finder" }));
    await waitFor(() =>
      expect(revealed).toEqual([{ path: "/Users/dj/.crate/mixes/20261215-0556-house-journey/mix.mp3" }]),
    );
    await user.keyboard("f");
    await waitFor(() => expect(revealed).toHaveLength(2));
  });

  it("moves the open mix to the Bin once you confirm, then opens the next one down", async () => {
    const binned = capture<{ id: string }>("post", "/api/mixes/delete", (body) => ({
      deleted: body.id,
      mixes: mixSummaries().filter((mix) => mix.id !== body.id),
    }));
    const user = await openMixes();
    await user.keyboard("{ArrowRight}d");
    const dialog = screen.getByRole("dialog", { name: "Delete mix" });
    expect(dialog).toHaveTextContent(
      "Move House journey to the Bin? You can put it back from the Bin until you empty it.",
    );
    expect(within(dialog).getByRole("button", { name: "Move to Bin" })).toHaveFocus();
    await user.keyboard("{Enter}");
    await waitFor(() => expect(binned).toEqual([{ id: "20261215-0556-house-journey" }]));
    expect(await screen.findByRole("status")).toHaveTextContent("Moved House journey to the Bin");
    expect(within(mixList()).queryByRole("option", { name: /House journey/ })).not.toBeInTheDocument();
    expect(within(mixList()).getByRole("option", { name: /Techno peak/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(mixList()).toHaveFocus();
  });

  it.each([
    ["the mix above when the bottom one goes in the Bin", "{ArrowDown}d", /Techno peak/, /House journey/],
    ["Make a mix when the filter hides every other mix", "/house{F8}", /House journey/, /Make a mix/],
  ])("opens %s", async (_label, keys, binned, opened) => {
    const user = await openMixes();
    await user.keyboard(keys);
    await user.keyboard("{Enter}");
    await waitFor(() =>
      expect(within(mixList()).queryByRole("option", { name: binned })).not.toBeInTheDocument(),
    );
    expect(within(mixList()).getByRole("option", { name: opened })).toHaveAttribute("aria-selected", "true");
  });

  it("keeps the mix when you cancel", async () => {
    const binned = capture<{ id: string }>("post", "/api/mixes/delete", (body) => ({
      deleted: body.id,
      mixes: [],
    }));
    const user = await openMixes();
    const button = screen.getByRole("button", { name: "Delete" });
    expect(button).toHaveAttribute("title", "Move this mix to the Bin (D)");
    await user.click(button);
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Delete mix" })).not.toBeInTheDocument();
    expect(binned).toEqual([]);
    expect(within(mixList()).getByRole("option", { name: /House journey/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("stops the deck only when the mix playing goes in the Bin", async () => {
    const binned: { id: string }[] = capture<{ id: string }>("post", "/api/mixes/delete", (body) => ({
      deleted: body.id,
      mixes: mixSummaries().filter((mix) => !binned.some((each) => each.id === mix.id)),
    }));
    server.use(
      http.get("/api/mixes/20261102-2100-techno-peak", () =>
        HttpResponse.json({ ...mixDocument(), id: "20261102-2100-techno-peak", name: "Techno peak" }),
      ),
    );
    const user = await openMixes();
    await user.keyboard("{ArrowRight}{Enter}{ArrowLeft}{ArrowDown}d{Enter}");
    await waitFor(() =>
      expect(within(mixList()).getByRole("option", { name: /House journey/ })).toHaveAttribute(
        "aria-selected",
        "true",
      ),
    );
    expect(deck()).toHaveTextContent(/House journey ▸ Moodymann/);
    await user.keyboard("{F8}");
    await user.click(
      within(screen.getByRole("dialog", { name: "Delete mix" })).getByRole("button", { name: "Move to Bin" }),
    );
    expect(await within(deck()).findByText(/No track loaded/)).toBeInTheDocument();
    expect(binned).toEqual([{ id: "20261102-2100-techno-peak" }, { id: "20261215-0556-house-journey" }]);
  });

  it("offers to make a mix once the last one is in the Bin", async () => {
    server.use(
      http.get("/api/mixes", () => HttpResponse.json(mixSummaries().slice(0, 1))),
      http.post("/api/mixes/delete", () =>
        HttpResponse.json({ deleted: "20261215-0556-house-journey", mixes: [] }),
      ),
    );
    const user = await openMixes();
    expect(screen.getByRole("button", { name: "8Delete" })).toBeEnabled();
    await user.keyboard("d{Enter}");
    expect(await screen.findByRole("region", { name: "Make a mix" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "8Delete" })).toBeDisabled();
    await user.keyboard("d");
    expect(screen.queryByRole("dialog", { name: "Delete mix" })).not.toBeInTheDocument();
  });

  it.each([
    [
      500,
      "couldn't move it to the Bin: you don't have permission",
      "Couldn't move it to the Bin: you don't have permission",
    ],
    [409, "that mix is still being made", "That mix is still being made"],
  ])("keeps the mix and the deck playing when the Bin answers %s", async (status, error, said) => {
    server.use(http.post("/api/mixes/delete", () => HttpResponse.json({ error }, { status })));
    const user = await openMixes();
    await user.keyboard("{ArrowRight}{Enter}d{Enter}");
    expect(await screen.findByRole("status")).toHaveTextContent(said);
    expect(within(mixList()).getByRole("option", { name: /House journey/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(deck()).toHaveTextContent(/House journey ▸ Moodymann/);
  });

  it("drops a mix that had already gone from the mixes folder, and stops the deck playing it", async () => {
    server.use(
      http.post("/api/mixes/delete", () =>
        HttpResponse.json({ error: "that mix isn't there any more" }, { status: 404 }),
      ),
    );
    const user = await openMixes();
    server.use(http.get("/api/mixes", () => HttpResponse.json(mixSummaries().slice(1))));
    await user.keyboard("{ArrowRight}{Enter}");
    expect(deck()).toHaveTextContent(/House journey ▸ Moodymann/);
    await user.keyboard("d{Enter}");
    expect(await screen.findByRole("status")).toHaveTextContent("That mix isn't there any more");
    await waitFor(() =>
      expect(within(mixList()).getByRole("option", { name: /Techno peak/ })).toHaveAttribute(
        "aria-selected",
        "true",
      ),
    );
    expect(within(mixList()).queryByRole("option", { name: /House journey/ })).not.toBeInTheDocument();
    expect(await within(deck()).findByText(/No track loaded/)).toBeInTheDocument();
  });

  it("lists the delete keys in Help", async () => {
    const user = await openMixes();
    await user.keyboard("?");
    const help = screen.getByRole("dialog", { name: "Help" });
    expect(within(help).getByText("F8 D").nextElementSibling).toHaveTextContent(
      "Move the open mix to the Bin",
    );
  });

  it("makes a mix from a saved run", async () => {
    const started = capture<Partial<MixOptions>>("post", "/api/mixes", () =>
      idleJob({ state: "running", stage: "planning" }),
    );
    const user = await renderApp();
    server.use(
      http.get("/api/mixes/job", () => HttpResponse.json(idleJob({ state: "running", stage: "planning" }))),
    );
    await user.keyboard("{Alt>}u{/Alt}{F5}");
    await waitFor(() => expect(started).toEqual([{ run: "run-1", minutes: 600 }]));
    const said = await screen.findByText("Making a mix of “Run from Shades of Jae” · Planning");
    expect(said).toHaveAttribute("role", "status");
    expect(said.parentElement).toHaveTextContent("Making a mix of “Run from Shades of Jae” · Planning · 0%");
    expect(within(mixList()).getByRole("option", { name: /Make a mix/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });
});

async function openLibrary() {
  const user = await renderApp();
  await user.keyboard("{Alt>}l{/Alt}");
  await screen.findByText("3,412");
  return user;
}

function facts(): Record<string, string> {
  const terms = [...document.querySelectorAll(".facts dt")];
  return Object.fromEntries(
    terms.map((term) => [term.textContent ?? "", term.nextElementSibling?.textContent ?? ""]),
  );
}

group("library", () => {
  it("says when it can't read the library's numbers", async () => {
    server.use(http.get("/api/status", () => HttpResponse.json({ error: "boom" }, { status: 500 })));
    const user = await renderApp();
    await user.keyboard("{Alt>}l{/Alt}");
    expect(
      await screen.findByText("Couldn't read the library's numbers. Is Crate still running?"),
    ).toBeInTheDocument();
  });

  it("shows what's in the library", async () => {
    await openLibrary();
    expect(facts()).toEqual({
      Tracks: "3,412",
      Analysed: "3,390",
      "Couldn't analyse": "22",
      Releases: "1,850",
      "With Discogs styles": "1,620",
      Crates: "Built",
      "rekordbox library": "15 Dec, 19:00",
    });
  });

  it("says where rekordbox finds the library", async () => {
    await openLibrary();
    expect(screen.getByText("~/Music/crate/rekordbox.xml")).toHaveClass("path");
  });

  it("leaves out where rekordbox looks when an older crate doesn't say", async () => {
    const { rekordbox, ...older } = libraryStatus();
    server.use(http.get("/api/status", () => HttpResponse.json(older)));
    await openLibrary();
    expect(rekordbox).toBeTruthy();
    expect(screen.queryByText(/rekordbox reads the library from/)).not.toBeInTheDocument();
  });

  it("updates the chosen steps, shows their progress and reloads the crates", async () => {
    const started = capture<{ steps: StepName[] }>("post", "/api/pipeline", (body) =>
      pipelineStatus({ state: "running", steps: body.steps.map((name) => pipelineStep(name)) }),
    );
    const user = await openLibrary();
    server.use(
      http.get("/api/pipeline", () =>
        HttpResponse.json(
          pipelineStatus({
            state: "running",
            steps: [
              pipelineStep("scan", { state: "running", share: 0.5, message: "Reading tags 120/240" }),
              pipelineStep("analyse"),
            ],
            log: ["Scanning /music"],
          }),
        ),
      ),
    );
    expect(screen.getByRole("checkbox", { name: "Discogs" })).not.toBeChecked();
    await user.click(screen.getByRole("checkbox", { name: "Cluster" }));
    await user.click(screen.getByRole("checkbox", { name: "Export" }));
    await user.click(screen.getByRole("checkbox", { name: "Cluster" }));
    await user.click(screen.getByRole("button", { name: "Update the library" }));
    expect(started).toEqual([{ steps: ["scan", "analyse", "cluster"] }]);
    expect(await screen.findByText("Reading tags 120/240")).toBeInTheDocument();
    expect(screen.getByText("50%")).toBeInTheDocument();
    expect(screen.getByRole("log", { name: "Output" })).toHaveTextContent("Scanning /music");
    expect(screen.getByRole("checkbox", { name: "Scan" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "8Stop" })).toBeEnabled();
    const grown = library();
    grown.vibes = [
      ...grown.vibes,
      {
        id: "vibe-9",
        name: "Fresh · Disco · 120",
        folder: "Fresh",
        description: "1 tracks, mid energy",
        tracks: ["/music/b.mp3"],
      },
    ];
    server.use(
      http.get("/api/library", () => HttpResponse.json(grown)),
      http.get("/api/pipeline", () =>
        HttpResponse.json(
          pipelineStatus({
            state: "done",
            steps: [
              pipelineStep("scan", { state: "done", summary: "Found 3,412 tracks" }),
              pipelineStep("analyse", { state: "done", summary: "Analysed 12 tracks" }),
              pipelineStep("cluster", { state: "done", summary: "Built 38 crates" }),
            ],
          }),
        ),
      ),
    );
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Library updated"), {
      timeout: 3000,
    });
    expect(screen.getByText("Built 38 crates")).toBeInTheDocument();
    await user.keyboard("{Alt>}c{/Alt}");
    expect(await within(list()).findByRole("option", { name: /Disco/ })).toBeInTheDocument();
  });

  it("offers to save crate changes before rebuilding the crates", async () => {
    const saved = capture<Saved>("post", "/api/save", (body) => ({ saved: body.vibes.length }));
    const started = capture<{ steps: StepName[] }>("post", "/api/pipeline", (body) =>
      pipelineStatus({ state: "running", steps: body.steps.map((name) => pipelineStep(name)) }),
    );
    const user = await renderApp();
    await user.keyboard("{Tab}{F8}");
    await user.click(
      within(screen.getByRole("dialog", { name: "Dissolve" })).getByRole("button", { name: "Dissolve" }),
    );
    await user.keyboard("{Alt>}l{/Alt}");
    await screen.findByText("3,412");
    await user.keyboard("{F5}");
    const dialog = screen.getByRole("dialog", { name: "Update" });
    expect(dialog).toHaveTextContent("You have unsaved changes to your crates.");
    expect(started).toEqual([]);
    await user.click(within(dialog).getByRole("button", { name: "Save and update" }));
    await waitFor(() => expect(started).toHaveLength(1));
    expect(saved).toHaveLength(1);
  });

  it("stops an update", async () => {
    const stopped = capture<object>("post", "/api/pipeline/stop", () => pipelineStatus({ state: "stopped" }));
    const user = await openLibrary();
    server.use(
      http.get("/api/pipeline", () =>
        HttpResponse.json(
          pipelineStatus({
            state: "running",
            steps: [pipelineStep("analyse", { state: "running", share: 0.1 })],
          }),
        ),
      ),
    );
    await user.keyboard("{F5}");
    await screen.findByText("10%");
    server.use(
      http.get("/api/pipeline", () =>
        HttpResponse.json(
          pipelineStatus({
            state: "stopped",
            steps: [pipelineStep("analyse", { state: "stopped", share: 0.1 })],
          }),
        ),
      ),
    );
    await user.keyboard("{F8}");
    expect(stopped).toEqual([{}]);
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Update stopped"));
    expect(screen.getByRole("button", { name: "Update the library" })).toBeEnabled();
  });

  it("shows the Discogs lookup and the analysis running side by side", async () => {
    const user = await openLibrary();
    server.use(
      http.get("/api/pipeline", () =>
        HttpResponse.json(
          pipelineStatus({
            state: "running",
            steps: [
              pipelineStep("scan", { state: "done", summary: "Found 3,412 tracks" }),
              pipelineStep("discogs", { state: "running", share: 0.25, message: "Looking up 450/1,800" }),
              pipelineStep("analyse", { state: "running", share: 0.5, message: "Analysing 1,706/3,412" }),
              pipelineStep("cluster"),
            ],
          }),
        ),
      ),
    );
    await user.keyboard("{F5}");
    expect(await screen.findByText("Looking up 450/1,800")).toBeInTheDocument();
    expect(screen.getByText("Analysing 1,706/3,412")).toBeInTheDocument();
    expect(screen.getByText("25%")).toBeInTheDocument();
    expect(screen.getByText("50%")).toBeInTheDocument();
    expect(screen.getByText("Discogs running:")).toBeInTheDocument();
    expect(screen.getByText("Analyse running:")).toBeInTheDocument();
    expect(screen.getByText("Cluster waiting:")).toBeInTheDocument();
  });

  it("refreshes the library's numbers as each step finishes", async () => {
    const user = await openLibrary();
    server.use(
      http.post("/api/pipeline", () =>
        HttpResponse.json(
          pipelineStatus({
            state: "running",
            steps: [pipelineStep("scan", { state: "running" }), pipelineStep("discogs")],
          }),
          { status: 202 },
        ),
      ),
      http.get("/api/pipeline", () =>
        HttpResponse.json(
          pipelineStatus({
            state: "running",
            steps: [pipelineStep("scan", { state: "done" }), pipelineStep("discogs", { state: "running" })],
          }),
        ),
      ),
      http.get("/api/status", () => HttpResponse.json(libraryStatus({ tracks: 4000 }))),
    );
    await user.keyboard("u");
    expect(await screen.findByText("4,000", {}, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "8Stop" })).toBeEnabled();
  });

  it("explains when the library is already being updated", async () => {
    const busy = pipelineStatus({ state: "running", steps: [pipelineStep("scan", { state: "running" })] });
    const user = await openLibrary();
    server.use(
      http.post("/api/pipeline", () => HttpResponse.json(busy, { status: 409 })),
      http.get("/api/pipeline", () => HttpResponse.json(busy)),
    );
    await user.keyboard("u");
    expect(await screen.findByRole("alert")).toHaveTextContent("The library is already being updated.");
    await waitFor(() => expect(screen.getByRole("button", { name: "8Stop" })).toBeEnabled());
  });

  it("says when Crate won't update the library because a stick is being written", async () => {
    const user = await openLibrary();
    server.use(
      http.post("/api/pipeline", () =>
        HttpResponse.json({ error: "a stick is being written: try again once that's done" }, { status: 409 }),
      ),
    );
    await user.keyboard("u");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "A stick is being written: try again once that's done",
    );
  });
});

group("first run", () => {
  const unready = setupStatus({
    first_run: true,
    library: { tracks: 0, analysed: 0, playlists: false },
    models: {
      ready: false,
      files: [{ name: "discogs-effnet-bsdynamic-1.onnx", present: false, bytes: null }],
      job: { state: "idle", done: 0, total: 0, current: null, error: null },
    },
  });

  it("asks for a music folder when none has been chosen yet", async () => {
    server.use(http.get("/api/setup", () => HttpResponse.json({ ...unready, roots: [] })));
    await mountApp();
    await screen.findByRole("region", { name: "Welcome to Crate" });
    expect(
      screen.getByText("Waiting for a music folder that exists and the analysis models."),
    ).toBeInTheDocument();
    expect(screen.getByText("Add the folders your music lives in.")).toBeInTheDocument();
  });

  it.each([
    ["the command line", HOMEBREW],
    ["the app", REINSTALL],
  ])("passes on how %s gets ffmpeg back and waits for it before building", async (_, message) => {
    const ready = { ...unready, models: setupStatus().models };
    const noFfmpeg = { ...ready, ffmpeg: { ready: false, missing: ["ffmpeg", "ffprobe"], message } };
    server.use(http.get("/api/setup", () => HttpResponse.json(noFfmpeg)));
    const user = await mountApp();
    const welcome = await screen.findByRole("region", { name: "Welcome to Crate" });
    expect(within(welcome).getByRole("alert")).toHaveTextContent(`${message}, then press Try again.`);
    expect(screen.getByText("Waiting for ffmpeg.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Build my crates" })).toBeDisabled();
    server.use(http.get("/api/setup", () => HttpResponse.json(ready)));
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("button", { name: "Build my crates" })).toBeEnabled();
    expect(within(welcome).queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByText(/Waiting for/)).not.toBeInTheDocument();
  });

  it("lists everything it is waiting for", async () => {
    server.use(
      http.get("/api/setup", () =>
        HttpResponse.json({
          ...unready,
          roots: [],
          ffmpeg: { ready: false, missing: ["ffprobe"], message: HOMEBREW },
        }),
      ),
    );
    await mountApp();
    expect(
      await screen.findByText("Waiting for ffmpeg, a music folder that exists and the analysis models."),
    ).toBeInTheDocument();
  });

  it("welcomes a first run, fetches the models and builds the crates", async () => {
    server.use(http.get("/api/setup", () => HttpResponse.json(unready)));
    const user = await mountApp();
    await screen.findByRole("region", { name: "Welcome to Crate" });
    expect(screen.getByText("Waiting for the analysis models.")).toBeInTheDocument();
    expect(screen.getByText("not scanned yet")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Deck" })).not.toBeInTheDocument();
    const sections = screen.getByRole("navigation", { name: "Sections" });
    expect(within(sections).queryByRole("button", { current: "page" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Build my crates" })).toBeDisabled();
    const downloading = {
      ...unready,
      models: {
        ...unready.models,
        job: {
          state: "running" as const,
          done: 0,
          total: 1,
          current: "discogs-effnet-bsdynamic-1",
          error: null,
        },
      },
    };
    server.use(
      http.post("/api/setup/models", () => HttpResponse.json(downloading, { status: 202 })),
      http.get("/api/setup", () => HttpResponse.json({ ...unready, models: setupStatus().models })),
    );
    await user.keyboard("d");
    expect(await screen.findByText("Downloading 1 of 1: discogs-effnet-bsdynamic-1")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Download the models" })).not.toBeInTheDocument();
    expect(await screen.findByText("Ready", {}, { timeout: 3000 })).toBeInTheDocument();
    const started = capture<{ steps: StepName[] }>("post", "/api/pipeline", (body) =>
      pipelineStatus({ state: "running", steps: body.steps.map((name) => pipelineStep(name)) }),
    );
    server.use(
      http.get("/api/pipeline", () =>
        HttpResponse.json(
          pipelineStatus({
            state: "done",
            steps: [pipelineStep("cluster", { state: "done", summary: "Built 38 crates" })],
            log: ["Sorted 3,104 tracks into 38 crates"],
          }),
        ),
      ),
      http.get("/api/setup", () =>
        HttpResponse.json({
          ...unready,
          models: setupStatus().models,
          library: { tracks: 3104, analysed: 3104, playlists: true },
        }),
      ),
    );
    await user.click(screen.getByRole("button", { name: "Build my crates" }));
    expect(await screen.findByText("Your crates are ready.", {}, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Build my crates" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Skip setup for now" })).not.toBeInTheDocument();
    const open = screen.getByRole("button", { name: "Open my crates" });
    const output = screen.getByRole("log", { name: "Output" });
    expect(open.compareDocumentPosition(output) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    await user.keyboard("b");
    await user.click(open);
    expect(await within(list()).findByRole("option", { name: /Soulful, Jazzy/ })).toBeInTheDocument();
    expect(started).toEqual([{ steps: ["scan", "analyse", "cluster", "export"] }]);
  });

  it.each([
    [false, ["scan", "analyse", "cluster", "export"]],
    [true, ["scan", "discogs", "analyse", "cluster", "export"]],
  ])("looks up Discogs in the first build only when it is on (%s)", async (on, steps) => {
    savedSettings({ discogs: on });
    server.use(http.get("/api/setup", () => HttpResponse.json({ ...unready, models: setupStatus().models })));
    const started = capture<{ steps: StepName[] }>("post", "/api/pipeline", (body) =>
      pipelineStatus({ state: "running", steps: body.steps.map((name) => pipelineStep(name)) }),
    );
    const user = await mountApp();
    const lookup = await screen.findByRole("checkbox", { name: "Look up styles on Discogs" });
    await waitFor(() => expect((lookup as HTMLInputElement).checked).toBe(on));
    const listed = within(screen.getByRole("group", { name: "Steps" })).queryByText("Discogs");
    expect(listed !== null).toBe(on);
    await user.click(screen.getByRole("button", { name: "Build my crates" }));
    expect(started).toEqual([{ steps }]);
  });

  it("counts the music once the crates are built", async () => {
    const ready = { ...unready, models: setupStatus().models };
    server.use(http.get("/api/setup", () => HttpResponse.json(ready)));
    const user = await mountApp();
    expect(await screen.findByText("not scanned yet")).toBeInTheDocument();
    server.use(
      http.post("/api/pipeline", () =>
        HttpResponse.json(pipelineStatus({ state: "running", steps: [pipelineStep("scan")] }), {
          status: 202,
        }),
      ),
      http.get("/api/pipeline", () =>
        HttpResponse.json(
          pipelineStatus({ state: "done", steps: [pipelineStep("scan", { state: "done" })] }),
        ),
      ),
      http.get("/api/setup", () =>
        HttpResponse.json({ ...ready, library: { tracks: 3104, analysed: 3104, playlists: true } }),
      ),
    );
    await user.click(screen.getByRole("button", { name: "Build my crates" }));
    expect(await screen.findByText("Your crates are ready.", {}, { timeout: 3000 })).toBeInTheDocument();
    expect(await screen.findByText("3,104")).toBeInTheDocument();
    expect(screen.queryByText("not scanned yet")).not.toBeInTheDocument();
  });

  it("counts the music as soon as the scan finishes", async () => {
    const ready = { ...unready, models: setupStatus().models };
    server.use(http.get("/api/setup", () => HttpResponse.json(ready)));
    const user = await mountApp();
    expect(await screen.findByText("not scanned yet")).toBeInTheDocument();
    const scanning = pipelineStatus({
      state: "running",
      steps: [pipelineStep("scan", { state: "running" }), pipelineStep("discogs")],
    });
    const scanned = pipelineStatus({
      state: "running",
      steps: [pipelineStep("scan", { state: "done" }), pipelineStep("discogs", { state: "running" })],
    });
    server.use(
      http.post("/api/pipeline", () => HttpResponse.json(scanning, { status: 202 })),
      http.get("/api/pipeline", () => HttpResponse.json(scanned)),
      http.get("/api/setup", () =>
        HttpResponse.json({ ...ready, library: { tracks: 3104, analysed: 0, playlists: false } }),
      ),
    );
    await user.click(screen.getByRole("button", { name: "Build my crates" }));
    expect(await screen.findByText("3,104", {}, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Welcome to Crate" })).toBeInTheDocument();
    expect(screen.queryByText("Your crates are ready.")).not.toBeInTheDocument();
  });

  it("says when the music folders hold no music", async () => {
    const noMusic =
      "Crate didn't find any music in your folders. Add the folder your music is in, then build again.";
    const ready = { ...unready, models: setupStatus().models };
    server.use(
      http.get("/api/setup", () => HttpResponse.json(ready)),
      http.post("/api/pipeline", () =>
        HttpResponse.json(pipelineStatus({ state: "running", steps: [pipelineStep("scan")] }), {
          status: 202,
        }),
      ),
    );
    const user = await mountApp();
    expect(await screen.findByText("not scanned yet")).toBeInTheDocument();
    expect(screen.queryByText(noMusic)).not.toBeInTheDocument();
    server.use(
      http.get("/api/pipeline", () =>
        HttpResponse.json(
          pipelineStatus({ state: "done", steps: [pipelineStep("scan", { state: "done" })] }),
        ),
      ),
    );
    await user.click(screen.getByRole("button", { name: "Build my crates" }));
    expect(await screen.findByText(noMusic)).toBeInTheDocument();
    expect(screen.queryByText("Your crates are ready.")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Build my crates" })).toBeEnabled();
  });

  it("says when the first build finds too few tracks alike to make crates", async () => {
    const ready = { ...unready, models: setupStatus().models };
    const unbuilt = { ...library(), vibes: [], mixes: [], roles: [], runs: [] };
    server.use(
      http.get("/api/setup", () => HttpResponse.json(ready)),
      http.get("/api/library", () => HttpResponse.json(unbuilt)),
    );
    const user = await mountApp();
    expect(await screen.findByText("not scanned yet")).toBeInTheDocument();
    const names: StepName[] = ["scan", "discogs", "analyse", "cluster", "export"];
    const steps = names.map((name) => pipelineStep(name, { state: "done" }));
    const unsorted = {
      id: "unsorted",
      name: "Unsorted",
      folder: "Unsorted",
      description: "",
      tracks: ["/music/a.mp3"],
    };
    server.use(
      http.get("/api/pipeline", () => HttpResponse.json(pipelineStatus({ state: "done", steps }))),
      http.get("/api/setup", () =>
        HttpResponse.json({ ...ready, library: { tracks: 5, analysed: 5, playlists: true } }),
      ),
      http.get("/api/library", () => HttpResponse.json({ ...unbuilt, vibes: [unsorted] })),
    );
    await user.click(screen.getByRole("button", { name: "Build my crates" }));
    expect(
      await screen.findByText(
        "Too few of your tracks sound alike to make crates yet. Add more music, then build again.",
        {},
        { timeout: 3000 },
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText("Your crates are ready.")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Build my crates" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Skip setup for now" })).toBeInTheDocument();
  });

  it("doesn't take a scan on its own for building the crates", async () => {
    server.use(
      http.get("/api/setup", () =>
        HttpResponse.json({
          ...unready,
          models: setupStatus().models,
          library: { tracks: 3104, analysed: 0, playlists: false },
        }),
      ),
      http.get("/api/library", () =>
        HttpResponse.json({ ...library(), vibes: [], mixes: [], roles: [], runs: [] }),
      ),
      http.get("/api/pipeline", () =>
        HttpResponse.json(
          pipelineStatus({
            state: "done",
            steps: [pipelineStep("scan", { state: "done", summary: "Found 3,104 tracks" })],
          }),
        ),
      ),
    );
    await mountApp();
    expect(await screen.findByText("Found 3,104 tracks")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: "Build my crates" })).toBeEnabled());
    expect(screen.queryByText("Your crates are ready.")).not.toBeInTheDocument();
    expect(screen.queryByText(/sound alike/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Skip setup for now" })).toBeInTheDocument();
  });

  it("lets you skip the setup", async () => {
    server.use(http.get("/api/setup", () => HttpResponse.json(unready)));
    const user = await mountApp();
    await user.click(await screen.findByRole("button", { name: "Skip setup for now" }));
    expect(await within(list()).findByRole("option", { name: /Soulful, Jazzy/ })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Deck" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Crates", current: "page" })).toBeInTheDocument();
  });

  it.each([
    ["Crates", "c", "No crates yet. Open Library (Alt+L) and update it to sort your music into crates."],
    ["Tempo", "t", "No tempo playlists yet. Open Library (Alt+L) and update it to make them."],
    [
      "Roles",
      "r",
      "No warm-up, peak time or closing playlists yet. Open Library (Alt+L) and update it; each dance family with enough tracks gets its own.",
    ],
  ])("says how to fill %s when setup was skipped before anything was built", async (_tab, key, said) => {
    server.use(
      http.get("/api/setup", () => HttpResponse.json(unready)),
      http.get("/api/library", () =>
        HttpResponse.json({ ...library(), vibes: [], mixes: [], roles: [], runs: [] }),
      ),
    );
    const user = await mountApp();
    await user.click(await screen.findByRole("button", { name: "Skip setup for now" }));
    await user.keyboard(`{Alt>}${key}{/Alt}`);
    expect(await screen.findByText(said)).toBeInTheDocument();
  });

  it("goes straight to the crates once the library is set up", async () => {
    await renderApp();
    expect(screen.queryByRole("region", { name: "Welcome to Crate" })).not.toBeInTheDocument();
  });
});

group("music sources", () => {
  it("adds a music folder with the folder chooser", async () => {
    const saved = capture<{ roots: string[] }>("post", "/api/setup/roots", (body) =>
      setupStatus({ roots: body.roots.map((path) => ({ path, exists: true, tracks: 0 })) }),
    );
    server.use(http.post("/api/pick-folder", () => HttpResponse.json({ path: "/Volumes/Records/Music" })));
    const user = await openLibrary();
    expect(screen.getByRole("button", { name: "Stop using /Users/dj/Music/Tunes" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Add a folder…" }));
    expect(await screen.findByText("/Volumes/Records/Music")).toBeInTheDocument();
    expect(saved).toEqual([{ roots: ["/Users/dj/Music/Tunes", "/Volumes/Records/Music"] }]);
    expect(screen.getByRole("button", { name: "Stop using /Users/dj/Music/Tunes" })).toBeEnabled();
  });

  it("keeps the folders as they were when the chooser is cancelled", async () => {
    const saved = capture<{ roots: string[] }>("post", "/api/setup/roots", () => setupStatus());
    server.use(http.post("/api/pick-folder", () => HttpResponse.json({ cancelled: true })));
    const user = await openLibrary();
    await user.click(screen.getByRole("button", { name: "Add a folder…" }));
    expect(await screen.findByRole("button", { name: "Add a folder…" })).toBeEnabled();
    expect(saved).toEqual([]);
  });

  it.each([false, true])("starts the Discogs step from the setting (%s)", async (on) => {
    savedSettings({ discogs: on });
    await openLibrary();
    await waitFor(() =>
      expect((screen.getByRole("checkbox", { name: "Discogs" }) as HTMLInputElement).checked).toBe(on),
    );
  });

  it("turns the Discogs lookup on and off, and the update follows", async () => {
    const saved = savedSettings();
    const user = await openLibrary();
    const lookup = screen.getByRole("checkbox", { name: "Look up styles on Discogs" });
    const step = screen.getByRole("checkbox", { name: "Discogs" });
    expect(lookup).not.toBeChecked();
    expect(
      screen.getByText(
        "Slower: Discogs allows about one request a second. It helps most when your files have no genre tags.",
      ),
    ).toBeInTheDocument();
    await user.click(lookup);
    await waitFor(() => expect(lookup).toBeChecked());
    expect(saved.discogs).toBe(true);
    expect(step).toBeChecked();
    await user.click(step);
    expect(step).not.toBeChecked();
    await user.click(lookup);
    await waitFor(() => expect(lookup).not.toBeChecked());
    expect(saved.discogs).toBe(false);
    await user.click(lookup);
    await waitFor(() => expect(lookup).toBeChecked());
    expect(step).toBeChecked();
  });

  it("says why the Discogs lookup can't be switched", async () => {
    server.use(http.post("/api/settings", () => HttpResponse.json({ error: "disk full" }, { status: 500 })));
    const user = await openLibrary();
    await user.click(screen.getByRole("checkbox", { name: "Look up styles on Discogs" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Disk full");
    expect(screen.getByRole("checkbox", { name: "Look up styles on Discogs" })).not.toBeChecked();
  });

  it("turns the Discogs lookup on when you save a token", async () => {
    server.use(
      http.get("/api/setup", () =>
        HttpResponse.json(setupStatus({ discogs: { configured: false, masked: null } })),
      ),
      http.post("/api/setup/discogs", () => HttpResponse.json(setupStatus())),
    );
    const user = await openLibrary();
    const lookup = screen.getByRole("checkbox", { name: "Look up styles on Discogs" });
    expect(lookup).toBeDisabled();
    expect(lookup).not.toBeChecked();
    expect(screen.getByText("Saving a token turns this on.")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Discogs token"), "abc123{Enter}");
    expect(await screen.findByText("Discogs accepted the token.")).toBeInTheDocument();
    expect(lookup).toBeEnabled();
    expect(lookup).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Discogs" })).toBeChecked();
  });

  it.each([
    [
      true,
      false,
      true,
      "Slower: Discogs allows about one request a second. It helps most when your files have no genre tags.",
    ],
    [
      true,
      true,
      true,
      "Slower: Discogs allows about one request a second. It helps most when your files have no genre tags.",
    ],
    [false, false, false, "Saving a token turns this on."],
    [false, true, true, "Discogs needs a token: save one above, or untick this."],
  ])(
    "explains the Discogs lookup with a token %s and the lookup on %s",
    async (configured, on, enabled, hint) => {
      savedSettings({ discogs: on });
      server.use(
        http.get("/api/setup", () =>
          HttpResponse.json(setupStatus(configured ? {} : { discogs: { configured: false, masked: null } })),
        ),
      );
      await openLibrary();
      const lookup = screen.getByRole("checkbox", { name: "Look up styles on Discogs" });
      await waitFor(() => expect((lookup as HTMLInputElement).checked).toBe(on));
      expect((lookup as HTMLInputElement).disabled).toBe(!enabled);
      expect(screen.getByText(hint)).toBeInTheDocument();
    },
  );

  it("leaves the Discogs token alone when you cancel", async () => {
    const saved = capture<{ token: string }>("post", "/api/setup/discogs", () => setupStatus());
    const user = await openLibrary();
    await user.click(screen.getByRole("button", { name: "Change" }));
    expect(screen.getByLabelText("Discogs token")).toHaveFocus();
    await user.type(screen.getByLabelText("Discogs token"), "half a tok");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByRole("button", { name: "Change" })).toHaveFocus();
    expect(screen.getByText("Token ••••a1b2")).toBeInTheDocument();
    expect(saved).toEqual([]);
  });

  it("explains a Discogs token that Discogs turns down", async () => {
    server.use(
      http.post("/api/setup/discogs", () =>
        HttpResponse.json({ error: "Discogs didn't accept that token" }, { status: 400 }),
      ),
    );
    const user = await openLibrary();
    expect(screen.getByText("Token ••••a1b2")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Change" }));
    await user.type(screen.getByLabelText("Discogs token"), "abc123{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("Discogs didn't accept that token");
    server.use(http.post("/api/setup/discogs", () => HttpResponse.json(setupStatus())));
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Discogs accepted the token.")).toHaveAttribute("role", "status");
    expect(screen.queryByLabelText("Discogs token")).not.toBeInTheDocument();
  });
});

group("setup", () => {
  it("saves the clip length and the options", async () => {
    const saved = savedSettings();
    const user = await renderApp();
    await user.keyboard("{F2}");
    const dialog = screen.getByRole("dialog", { name: "Setup" });
    await user.click(within(dialog).getByRole("radio", { name: /Full track/ }));
    await user.click(within(dialog).getByRole("checkbox", { name: /Text-mode mouse cursor/ }));
    await user.click(within(dialog).getByRole("button", { name: "OK" }));
    await waitFor(() => expect(saved).toEqual({ clip: "full", textMouse: true }));
    expect(document.body).toHaveClass("text-mouse");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("remembers auto-advance, the text mouse and the volume when the app opens again", async () => {
    const saved = savedSettings();
    const first = await renderApp();
    await first.keyboard("c---0{F2}");
    await first.click(screen.getByRole("checkbox", { name: /Text-mode mouse cursor/ }));
    await first.click(screen.getByRole("button", { name: "OK" }));
    await waitFor(() =>
      expect(saved).toEqual({ clip: 30, auto: false, textMouse: true, volume: 0.7, muted: true }),
    );
    cleanups.splice(0).forEach((cleanup) => cleanup());
    localStorage.clear();
    const user = await renderApp();
    expect(within(deck()).getByRole("button", { name: "auto-advance off" })).toBeInTheDocument();
    expect(within(deck()).getByRole("slider", { name: "Volume" })).toHaveAttribute("aria-valuenow", "70");
    expect(within(deck()).getByRole("button", { name: "Mute volume" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await user.keyboard("{F2}");
    expect(screen.getByRole("checkbox", { name: /Text-mode mouse cursor/ })).toBeChecked();
  });

  it("keeps your clip length and options when Setup opens while the library is still loading", async () => {
    const loaded = signal();
    const saved = savedSettings({ clip: "full", auto: false, textMouse: true });
    server.use(
      http.get("/api/library", async () => {
        await loaded.promise;
        return HttpResponse.json(library());
      }),
    );
    const user = await mountApp();
    await waitFor(() => expect(document.body).toHaveClass("text-mouse"));
    await user.keyboard("{F2}");
    const dialog = screen.getByRole("dialog", { name: "Setup" });
    expect(within(dialog).getByRole("radio", { name: /Full track/ })).toBeChecked();
    expect(within(dialog).getByRole("checkbox", { name: /Auto-advance/ })).not.toBeChecked();
    expect(within(dialog).getByRole("checkbox", { name: /Text-mode mouse cursor/ })).toBeChecked();
    loaded.fire();
    await screen.findByRole("option", { name: "Moodymann — Shades of Jae" });
    await user.click(within(dialog).getByRole("button", { name: "OK" }));
    expect(within(deck()).getByRole("button", { name: "auto-advance off" })).toBeInTheDocument();
    expect(document.body).toHaveClass("text-mouse");
    expect(deck()).toHaveTextContent("full tracks");
    expect(saved).toEqual({ clip: "full", auto: false, textMouse: true });
  });

  it("keeps a clip length picked while the library is still loading", async () => {
    const loaded = signal();
    const saved = savedSettings({ textMouse: true });
    server.use(
      http.get("/api/library", async () => {
        await loaded.promise;
        return HttpResponse.json(library());
      }),
    );
    const user = await mountApp();
    await waitFor(() => expect(document.body).toHaveClass("text-mouse"));
    await user.keyboard("{F2}");
    await user.click(screen.getByRole("radio", { name: /Full track/ }));
    await user.click(screen.getByRole("button", { name: "OK" }));
    await waitFor(() => expect(deck()).toHaveTextContent("full tracks"));
    loaded.fire();
    await screen.findByRole("option", { name: "Moodymann — Shades of Jae" });
    expect(deck()).toHaveTextContent("full tracks");
    expect(saved).toEqual({ clip: "full", textMouse: true });
  });

  it("keeps a clip length picked while a library update reads the library again", async () => {
    const saved = savedSettings();
    const user = await renderApp();
    await user.keyboard("{Alt>}l{/Alt}");
    await screen.findByText("3,412");
    const reading = signal();
    const loaded = signal();
    server.use(
      http.get("/api/library", async () => {
        reading.fire();
        await loaded.promise;
        return HttpResponse.json(library());
      }),
      http.get("/api/pipeline", () =>
        HttpResponse.json(
          pipelineStatus({
            state: "done",
            steps: [pipelineStep("cluster", { state: "done", summary: "Built 38 crates" })],
          }),
        ),
      ),
    );
    await user.keyboard("{F5}");
    await reading.promise;
    await user.keyboard("{F2}");
    await user.click(screen.getByRole("radio", { name: /Full track/ }));
    await user.click(screen.getByRole("button", { name: "OK" }));
    await waitFor(() => expect(deck()).toHaveTextContent("full tracks"));
    loaded.fire();
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Library updated"));
    expect(deck()).toHaveTextContent("full tracks");
    expect(saved).toEqual({ clip: "full" });
  });

  it("moves options the page kept in the browser into the settings", async () => {
    localStorage.setItem(
      "crate-sort:prefs",
      JSON.stringify({ auto: false, textMouse: true, volume: 0.4, muted: true, crt: true }),
    );
    const saved = savedSettings();
    await renderApp();
    await waitFor(() => expect(localStorage.getItem("crate-sort:prefs")).toBeNull());
    expect(saved).toEqual({
      clip: 30,
      auto: false,
      textMouse: true,
      volume: 0.4,
      muted: true,
      zoom: 1,
      shuffle: false,
    });
    expect(within(deck()).getByRole("button", { name: "auto-advance off" })).toBeInTheDocument();
    expect(within(deck()).getByRole("slider", { name: "Volume" })).toHaveAttribute("aria-valuetext", "Muted");
  });

  it("keeps options the page kept in the browser until the settings take them", async () => {
    localStorage.setItem("crate-sort:prefs", JSON.stringify({ volume: 0.4 }));
    server.use(http.post("/api/settings", () => HttpResponse.json({ error: "disk full" }, { status: 500 })));
    await renderApp();
    expect(await screen.findByRole("status")).toHaveTextContent("Couldn't save your settings: disk full");
    expect(localStorage.getItem("crate-sort:prefs")).toBe(JSON.stringify({ volume: 0.4 }));
    expect(within(deck()).getByRole("slider", { name: "Volume" })).toHaveAttribute("aria-valuenow", "40");
  });

  it("moves options the page kept in the browser with the next change when moving them fails", async () => {
    localStorage.setItem("crate-sort:prefs", JSON.stringify({ auto: false, textMouse: true, volume: 0.4 }));
    const posted = capture<Partial<Settings>>("post", "/api/settings", (body) => settings(body));
    server.use(
      http.post("/api/settings", () => HttpResponse.json({ error: "disk full" }, { status: 500 }), {
        once: true,
      }),
    );
    const user = await renderApp();
    expect(await screen.findByRole("status")).toHaveTextContent("Couldn't save your settings: disk full");
    await user.keyboard("0");
    await waitFor(() =>
      expect(posted).toEqual([
        { auto: false, textMouse: true, volume: 0.4, muted: true, zoom: 1, shuffle: false },
      ]),
    );
    await waitFor(() => expect(localStorage.getItem("crate-sort:prefs")).toBeNull());
  });

  it("ignores options the page kept in the browser once the settings have some", async () => {
    localStorage.setItem("crate-sort:prefs", JSON.stringify({ auto: false, volume: 0.4 }));
    const saved = savedSettings({ volume: 0.6 });
    await renderApp();
    expect(within(deck()).getByRole("button", { name: "auto-advance on" })).toBeInTheDocument();
    expect(within(deck()).getByRole("slider", { name: "Volume" })).toHaveAttribute("aria-valuenow", "60");
    expect(saved).toEqual({ clip: 30, volume: 0.6 });
  });

  it("has no CRT scanlines, even for settings that turn them on", async () => {
    server.use(http.get("/api/settings", () => HttpResponse.json({ ...settings(), crt: true })));
    const user = await renderApp();
    await user.keyboard("{F2}");
    const dialog = screen.getByRole("dialog", { name: "Setup" });
    expect(within(dialog).queryByRole("checkbox", { name: /CRT/ })).not.toBeInTheDocument();
    expect(document.body).not.toHaveClass("crt");
  });

  it("explains clip lengths and keeps the loaded clip until the next track", async () => {
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await renderApp();
    await user.keyboard("{Enter}{F2}");
    const dialog = screen.getByRole("dialog", { name: "Setup" });
    expect(dialog).toHaveTextContent(
      "Clips start about a third of the way in. Full tracks play from the start.",
    );
    await user.click(within(dialog).getByRole("radio", { name: /Full track/ }));
    await user.click(within(dialog).getByRole("button", { name: "OK" }));
    await waitFor(() =>
      expect(screen.getByRole("status")).toHaveTextContent("Tracks play in full from the next one"),
    );
    expect(deck()).toHaveTextContent("30 second clips");
    await user.keyboard("n");
    expect((play.mock.contexts.at(-1) as HTMLAudioElement).src).toMatch(/length=full$/);
    expect(deck()).toHaveTextContent("full tracks");
  });

  it("turns auto-advance off and on from the Deck or with C", async () => {
    const posted = capture<Partial<Settings>>("post", "/api/settings", (body) => settings(body));
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await renderApp();
    await user.keyboard("{Enter}");
    const audio = play.mock.contexts[0] as HTMLAudioElement;
    await user.click(within(deck()).getByRole("button", { name: "auto-advance on" }));
    expect(screen.getByRole("status")).toHaveTextContent("Auto-advance off");
    audio.dispatchEvent(new Event("ended"));
    expect(play).toHaveBeenCalledTimes(1);
    await user.keyboard("c");
    expect(within(deck()).getByRole("button", { name: "auto-advance on" })).toBeInTheDocument();
    audio.dispatchEvent(new Event("ended"));
    expect(audio.src).toMatch(/path=%2Fmusic%2Fb\.mp3/);
    await waitFor(() => expect(posted).toEqual([{ auto: false }, { auto: true }]));
  });

  it("turns shuffle on and off from the Deck or with Shift+S", async () => {
    const posted = capture<Partial<Settings>>("post", "/api/settings", (body) => settings(body));
    const user = await renderApp();
    const toggle = within(deck()).getByRole("button", { name: "Shuffle" });
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    await user.keyboard("S");
    expect(screen.getByRole("status")).toHaveTextContent("Shuffle on");
    expect(toggle).toHaveAttribute("aria-pressed", "true");
    expect(toggle).toHaveTextContent("shuffle on");
    await user.click(toggle);
    expect(screen.getByRole("status")).toHaveTextContent("Shuffle off");
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    await waitFor(() => expect(posted).toEqual([{ shuffle: true }, { shuffle: false }]));
  });

  it("plays the rest of the crate once each in a shuffled order", async () => {
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await renderApp();
    await user.keyboard("S{Enter}");
    const audio = play.mock.contexts[0] as HTMLAudioElement;
    const now = () => decodeURIComponent(/path=([^&]+)/.exec(audio.src)?.[1] ?? "");
    const first = now();
    await user.keyboard("n");
    const second = now();
    await user.keyboard("n");
    const third = now();
    await user.keyboard("n");
    expect(first).toBe("/music/a.mp3");
    expect(now()).toBe(third);
    expect([first, second, third].sort()).toEqual(["/music/a.mp3", "/music/b.mp3", "/music/c.mp3"]);
  });

  it("remembers shuffle when the app opens again", async () => {
    savedSettings({ shuffle: true });
    await renderApp();
    expect(within(deck()).getByRole("button", { name: "Shuffle" })).toHaveAttribute("aria-pressed", "true");
  });

  it("lists the shuffle key in Help", async () => {
    const user = await renderApp();
    await user.keyboard("?");
    const help = within(screen.getByRole("dialog", { name: "Help" }));
    const rows = [...(help.getByText("Listening").nextElementSibling?.children ?? [])].map(
      (cell) => cell.textContent,
    );
    expect(rows).toEqual(
      expect.arrayContaining(["Shift+S", "Shuffle the rest of the list, or play it in order"]),
    );
  });

  it("changes nothing when cancelled", async () => {
    const posted = capture<{ clip: string }>("post", "/api/settings", (body) => body);
    const user = await renderApp();
    await user.keyboard("{F2}");
    await user.click(screen.getByRole("radio", { name: /Full track/ }));
    await user.keyboard("{Escape}");
    expect(posted).toEqual([]);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});

group("deck", () => {
  it("says how to start playing when nothing is loaded", async () => {
    await renderApp();
    expect(
      within(deck()).getByText("No track loaded. Press Enter on a track, or Space to play from the top."),
    ).toBeInTheDocument();
  });

  it.each([
    ["Library", "l"],
    ["USB", "s"],
  ])("points at the crates on the %s tab, where nothing can play", async (_tab, key) => {
    const user = await renderApp();
    await user.keyboard(`{Alt>}${key}{/Alt}`);
    expect(
      await within(deck()).findByText("No track loaded. Open a crate and press Enter on a track."),
    ).toBeInTheDocument();
  });

  it("says when it's muted", async () => {
    const user = await renderApp();
    const meter = within(deck()).getByRole("slider", { name: "Volume" });
    expect(meter).not.toHaveTextContent("muted");
    await user.keyboard("0");
    expect(meter).toHaveTextContent("muted");
    await user.keyboard("+");
    expect(meter).not.toHaveTextContent("muted");
  });

  it("turns the volume down and up with - and +, mutes with 0 and remembers it", async () => {
    const saved = savedSettings();
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await renderApp();
    await user.keyboard("{Enter}");
    const audio = play.mock.contexts[0] as HTMLAudioElement;
    await user.keyboard("---");
    expect(audio.volume).toBe(0.7);
    expect(within(deck()).getByRole("slider", { name: "Volume" })).toHaveAttribute("aria-valuenow", "70");
    await user.keyboard("+");
    expect(audio.volume).toBe(0.8);
    await user.keyboard("0");
    expect(audio.muted).toBe(true);
    const mute = within(deck()).getByRole("button", { name: "Mute volume" });
    expect(mute).toHaveAttribute("aria-pressed", "true");
    expect(mute).toHaveTextContent(/^Volume$/);
    await user.click(mute);
    expect(audio.muted).toBe(false);
    expect(mute).toHaveAttribute("aria-pressed", "false");
    expect(mute).toHaveTextContent(/^Volume$/);
    await waitFor(() => expect(saved).toEqual({ clip: 30, volume: 0.8, muted: false }));
  });

  it.each([
    [
      "dragging along the meter",
      async (user: User) => {
        const meter = sized(within(deck()).getByRole("slider", { name: "Volume" }), 80);
        await user.pointer([
          { keys: "[MouseLeft>]", target: meter, coords: { clientX: 20 } },
          { target: meter, coords: { clientX: 28 } },
          { target: meter, coords: { clientX: 36 } },
          { target: meter, coords: { clientX: 44 } },
          { keys: "[/MouseLeft]", target: meter },
        ]);
      },
    ],
    ["pressing - over and over", (user: User) => user.keyboard("----")],
  ])("saves the volume once, after %s", async (_how, change) => {
    const posted = capture<Partial<Settings>>("post", "/api/settings", (body) => settings(body));
    const user = await renderApp();
    await change(user);
    await waitFor(() => expect(posted).toEqual([{ volume: 0.6 }]));
  });

  it("saves changes in the order they were made while the one before is still saving", async () => {
    const held = signal();
    const waits = [held.promise];
    const received: Partial<Settings>[] = [];
    const applied: Partial<Settings>[] = [];
    server.use(
      http.post("/api/settings", async ({ request }) => {
        const body = (await request.json()) as Partial<Settings>;
        received.push(body);
        await waits.shift();
        applied.push(body);
        return HttpResponse.json(settings(body));
      }),
    );
    const user = await renderApp();
    await user.keyboard("0");
    await waitFor(() => expect(received).toEqual([{ muted: true }]));
    await user.keyboard("0");
    held.fire();
    await waitFor(() => expect(applied).toEqual([{ muted: true }, { muted: false }]));
  });

  it("sets the volume by clicking or dragging along the meter", async () => {
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await renderApp();
    await user.keyboard("{Enter}");
    const audio = play.mock.contexts[0] as HTMLAudioElement;
    const meter = sized(within(deck()).getByRole("slider", { name: "Volume" }), 80);
    await user.pointer({ keys: "[MouseLeft>]", target: meter, coords: { clientX: 20 } });
    expect(audio.volume).toBe(0.3);
    await user.pointer({ target: meter, coords: { clientX: 44 } });
    await user.pointer({ keys: "[/MouseLeft]", target: meter });
    expect(audio.volume).toBe(0.6);
  });

  it("names Space, N and P on its buttons only while they do the same", async () => {
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await renderApp();
    const button = (name: string) => within(deck()).getByRole("button", { name });
    const titles = () => ["Previous", "Pause", "Next"].map((name) => button(name).getAttribute("title"));
    await user.keyboard("{Enter}");
    expect(titles()).toEqual(["Previous track (P)", "Play or pause (Space)", "Next track (N)"]);
    await user.keyboard("{Alt>}m{/Alt}");
    await screen.findByRole("listbox", { name: "Tracks in this mix" });
    expect(titles()).toEqual(["Previous track", "Play or pause", "Next track"]);
    await user.click(button("Pause"));
    const audio = play.mock.contexts[0] as HTMLAudioElement;
    expect(audio.src).toMatch(/path=%2Fmusic%2Fa\.mp3/);
    expect(audio.paused).toBe(true);
    await user.keyboard(" ");
    expect(audio.src).toMatch(/mix\.mp3$/);
    expect(titles()).toEqual(["Previous track (P)", "Play or pause (Space)", "Next track (N)"]);
  });

  it("starts at the volume you left it at", async () => {
    server.use(http.get("/api/settings", () => HttpResponse.json(settings({ volume: 0.4, muted: true }))));
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await renderApp();
    await user.keyboard("{Enter}");
    const audio = play.mock.contexts[0] as HTMLAudioElement;
    expect(audio.volume).toBe(0.4);
    expect(audio.muted).toBe(true);
  });

  it("turns the volume down from where you left it while the library is still loading", async () => {
    const loaded = signal();
    const saved = savedSettings({ volume: 0.4 });
    server.use(
      http.get("/api/library", async () => {
        await loaded.promise;
        return HttpResponse.json(library());
      }),
    );
    const user = await mountApp();
    const meter = within(deck()).getByRole("slider", { name: "Volume" });
    await waitFor(() => expect(meter).toHaveAttribute("aria-valuenow", "40"));
    await user.keyboard("-");
    await waitFor(() => expect(saved).toEqual({ clip: 30, volume: 0.3 }));
    loaded.fire();
    await screen.findByRole("option", { name: "Moodymann — Shades of Jae" });
    expect(meter).toHaveAttribute("aria-valuenow", "30");
  });

  it("keeps volume changes made before the settings arrive", async () => {
    const answered = signal();
    const saved = savedSettings({ volume: 0.4 });
    server.use(
      http.get("/api/settings", async () => {
        await answered.promise;
        return HttpResponse.json(saved);
      }),
    );
    const user = await mountApp();
    await user.keyboard("-0");
    answered.fire();
    await screen.findByRole("option", { name: "Moodymann — Shades of Jae" });
    expect(within(deck()).getByRole("slider", { name: "Volume" })).toHaveAttribute("aria-valuenow", "90");
    expect(within(deck()).getByRole("button", { name: "Mute volume" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await waitFor(() => expect(saved).toEqual({ clip: 30, volume: 0.9, muted: true }));
  });

  it("keeps a volume change when a library update reloads older settings", async () => {
    server.use(http.get("/api/settings", () => HttpResponse.json(settings({ volume: 0.4 }))));
    const posted = capture<Partial<Settings>>("post", "/api/settings", (body) => settings(body));
    const user = await renderApp();
    await user.keyboard("-");
    await waitFor(() => expect(posted).toEqual([{ volume: 0.3 }]));
    await user.keyboard("{Alt>}l{/Alt}");
    await screen.findByText("3,412");
    server.use(
      http.get("/api/pipeline", () =>
        HttpResponse.json(
          pipelineStatus({
            state: "done",
            steps: [pipelineStep("cluster", { state: "done", summary: "Built 38 crates" })],
          }),
        ),
      ),
    );
    await user.keyboard("{F5}");
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Library updated"));
    expect(within(deck()).getByRole("slider", { name: "Volume" })).toHaveAttribute("aria-valuenow", "30");
    expect(posted).toEqual([{ volume: 0.3 }]);
  });

  it("scrubs through a clip by dragging along the position bar", async () => {
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await renderApp();
    await user.keyboard("{Enter}");
    const audio = play.mock.contexts[0] as HTMLAudioElement;
    Object.defineProperty(audio, "duration", { configurable: true, value: 30 });
    audio.dispatchEvent(new Event("durationchange"));
    const bar = sized(within(deck()).getByRole("slider", { name: "Position" }), 300);
    await user.pointer({ keys: "[MouseLeft>]", target: bar, coords: { clientX: 60 } });
    expect(audio.currentTime).toBe(6);
    await user.pointer({ target: bar, coords: { clientX: 150 } });
    expect(audio.currentTime).toBe(15);
    await user.pointer({ keys: "[/MouseLeft]", target: bar });
    expect(bar).toHaveAttribute("aria-valuenow", "15");
  });
});

group("carrying on where you left off", () => {
  const LEFT_ON: DeckState = {
    kind: "track",
    path: "/music/b.mp3",
    queue: ["/music/a.mp3", "/music/b.mp3", "/music/gone.mp3", "/music/c.mp3"],
    clip: 60,
    at: 12,
  };
  const HOUSE_JOURNEY = "20261215-0556-house-journey";

  function remembered(state: DeckState | null): (DeckState | null)[] {
    const saves: (DeckState | null)[] = [];
    server.use(
      http.get("/api/deck", () => HttpResponse.json(state)),
      http.post("/api/deck", async ({ request }) => {
        const body = (await request.json()) as DeckState | null;
        saves.push(body);
        return HttpResponse.json(body);
      }),
    );
    return saves;
  }

  async function reopened(state: DeckState, title: RegExp) {
    const saves = remembered(state);
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await renderApp();
    await within(deck()).findByText(title);
    return { saves, play, user };
  }

  it("reopens the last track paused where you left it, with its queue and clip length", async () => {
    const { play, user } = await reopened(LEFT_ON, /Falling Up/);
    expect(deck()).toHaveTextContent("00:12 of 00:00 · 1 minute clips");
    expect(within(deck()).getByRole("button", { name: "Play" })).toBeInTheDocument();
    expect(play).not.toHaveBeenCalled();
    await user.keyboard(" ");
    const audio = play.mock.contexts[0] as HTMLAudioElement;
    expect([audio.src, audio.currentTime]).toEqual([expect.stringMatching(/b\.mp3&length=60$/), 12]);
    await user.keyboard("n");
    expect(audio.src).toMatch(/c\.mp3&length=30$/);
  });

  it.each([
    [100, /House journey ▸ Moodymann — Shades of Jae/, "01:40", 100],
    [9999, /House journey ▸ Kerri Chandler — Rain/, "08:00", 480],
  ])("reopens the last mix paused at %is, inside its length", async (at, playing, shown, seconds) => {
    const { play, user } = await reopened({ kind: "mix", id: HOUSE_JOURNEY, at }, /House journey/);
    expect(deck()).toHaveTextContent(playing);
    expect(deck()).toHaveTextContent(`${shown} of 00:00 · whole mix`);
    expect(play).not.toHaveBeenCalled();
    await user.keyboard(" ");
    const audio = play.mock.contexts[0] as HTMLAudioElement;
    expect([audio.src, audio.currentTime]).toEqual([expect.stringMatching(/mix\.mp3$/), seconds]);
  });

  it.each<[string, DeckState, () => void, (audio: () => HTMLMediaElement | undefined) => Promise<void>]>([
    [
      "a track that's left the library",
      { ...LEFT_ON, path: "/music/gone.mp3" },
      () => undefined,
      async () => undefined,
    ],
    [
      "a mix that's been deleted",
      { kind: "mix", id: "20261001-0900-gone", at: 30 },
      () =>
        server.use(
          http.get("/api/mixes/:id", () => HttpResponse.json({ error: "not found" }, { status: 404 })),
        ),
      async () => undefined,
    ],
    [
      "a mix with no audio",
      { kind: "mix", id: HOUSE_JOURNEY, at: 30 },
      () => server.use(http.get("/api/mixes/:id", () => HttpResponse.json({ ...mixDocument(), file: null }))),
      async () => undefined,
    ],
    [
      "a track whose audio won't load",
      LEFT_ON,
      () => undefined,
      async (audio) => {
        await within(deck()).findByText(/Falling Up/);
        audio()?.dispatchEvent(new Event("error"));
      },
    ],
  ])("quietly forgets %s", async (_label, state, answer, fail) => {
    const saves = remembered(state);
    const sources = vi.spyOn(HTMLMediaElement.prototype, "src", "set");
    answer();
    await renderApp();
    await fail(() => sources.mock.contexts[0] as HTMLMediaElement | undefined);
    await waitFor(() => expect(saves).toEqual([null]));
    expect(within(deck()).getByText(/No track loaded/)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("saves when you play, every few seconds while playing, and when you pause", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { saves, play, user } = await reopened(LEFT_ON, /Falling Up/);
    await user.keyboard(" ");
    await waitFor(() => expect(saves).toHaveLength(1));
    const audio = play.mock.contexts[0] as HTMLAudioElement;
    audio.currentTime = 20;
    audio.dispatchEvent(new Event("timeupdate"));
    await vi.advanceTimersByTimeAsync(SAVE_EVERY_MS);
    await waitFor(() => expect(saves).toHaveLength(2));
    await user.keyboard(" ");
    await waitFor(() => expect(saves).toHaveLength(3));
    await vi.advanceTimersByTimeAsync(SAVE_EVERY_MS * 3);
    expect(saves).toEqual([
      { ...LEFT_ON, queue: ["/music/a.mp3", "/music/b.mp3", "/music/c.mp3"] },
      expect.objectContaining({ path: "/music/b.mp3", at: 20 }),
      expect.objectContaining({ path: "/music/b.mp3", at: 20 }),
    ]);
  });

  it("saves where you move to while paused", async () => {
    const { saves, user } = await reopened(LEFT_ON, /Falling Up/);
    within(deck()).getByRole("slider", { name: "Position" }).focus();
    await user.keyboard("{ArrowRight}");
    await waitFor(() => expect(saves).toEqual([expect.objectContaining({ at: 17 })]));
  });

  it("never saves from a window that only reopened the deck", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { saves } = await reopened(LEFT_ON, /Falling Up/);
    await vi.advanceTimersByTimeAsync(SAVE_EVERY_MS * 4);
    window.dispatchEvent(new Event("pagehide"));
    await vi.advanceTimersByTimeAsync(100);
    expect(saves).toEqual([]);
  });

  it("saves one last time when the page goes away", async () => {
    const { saves, user } = await reopened(LEFT_ON, /Falling Up/);
    await user.keyboard(" ");
    await waitFor(() => expect(saves).toHaveLength(1));
    window.dispatchEvent(new Event("pagehide"));
    await waitFor(() => expect(saves).toHaveLength(2));
  });

  it("forgets the mix once it's moved to the Bin", async () => {
    const { saves, user } = await reopened({ kind: "mix", id: HOUSE_JOURNEY, at: 100 }, /House journey/);
    await user.keyboard("{Alt>}m{/Alt}");
    await screen.findByRole("listbox", { name: "Tracks in this mix" });
    await user.keyboard("{ArrowRight}d{Enter}");
    expect(await within(deck()).findByText(/No track loaded/)).toBeInTheDocument();
    await waitFor(() => expect(saves).toEqual([null]));
  });
});

group("trouble", () => {
  it.each<[string, () => Promise<User>, string]>([
    [
      "a clip",
      async () => {
        const user = await renderApp();
        await user.keyboard("{Enter}");
        return user;
      },
      "Moodymann — Shades of Jae",
    ],
    [
      "a mix",
      async () => {
        const user = await openMixes();
        await user.click(screen.getByRole("button", { name: "► Play" }));
        return user;
      },
      "House journey ▸ Moodymann — Shades of Jae",
    ],
  ])("says when %s can't be played and tries again with Space", async (_label, start, playing) => {
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await start();
    const audio = play.mock.contexts[0] as HTMLAudioElement;
    const source = audio.src;
    audio.dispatchEvent(new Event("error"));
    expect(await within(deck()).findByRole("alert")).toHaveTextContent(
      "Couldn't play that. Is the file still there?",
    );
    expect(deck()).toHaveTextContent(playing);
    expect(within(deck()).getByRole("button", { name: "Play" })).toBeInTheDocument();
    await user.keyboard(" ");
    expect(play).toHaveBeenCalledTimes(2);
    expect(audio.src).toBe(source);
    expect(within(deck()).queryByRole("alert")).not.toBeInTheDocument();
  });

  it.each([
    ["the command line", HOMEBREW],
    ["the app", REINSTALL],
  ])("says how %s gets ffmpeg back when a clip can't be cut without it", async (_, message) => {
    const play = vi.spyOn(HTMLMediaElement.prototype, "play");
    const user = await renderApp();
    server.use(
      http.get("/api/setup", () =>
        HttpResponse.json(setupStatus({ ffmpeg: { ready: false, missing: ["ffmpeg", "ffprobe"], message } })),
      ),
    );
    await user.keyboard("{Enter}");
    (play.mock.contexts[0] as HTMLAudioElement).dispatchEvent(new Event("error"));
    expect(await within(deck()).findByText(`Couldn't play that. ${message}, then try again.`)).toHaveRole(
      "alert",
    );
  });

  it("says when Crate isn't answering and tries again", async () => {
    server.use(http.get("/api/library", () => HttpResponse.error(), { once: true }));
    const user = await mountApp();
    expect(await screen.findByRole("alert")).toHaveTextContent("Crate isn't answering. Is it still running?");
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("option", { name: "Moodymann — Shades of Jae" })).toBeInTheDocument();
  });

  it("says when a save fails and keeps the changes", async () => {
    server.use(http.post("/api/save", () => HttpResponse.json({ error: "disk full" }, { status: 500 })));
    const user = await renderApp();
    await user.keyboard("{F7}");
    await user.type(screen.getByLabelText("Name"), "Keep{Enter}");
    await user.keyboard("{F9}");
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Couldn't save: disk full"));
    expect(screen.getByRole("button", { name: /Save/ })).toBeEnabled();
  });
});

group("quitting", () => {
  function lastGuard(invoke: { mock: { calls: unknown[][] } }): unknown {
    return invoke.mock.calls.filter(([command]) => command === "guard").at(-1)?.[1];
  }

  it("asks before quitting the desktop app with unsaved changes", async () => {
    const invoke = vi.fn(() => Promise.resolve());
    Object.assign(window, { __TAURI__: { core: { invoke } } });
    const user = await renderApp();
    await user.keyboard("{F7}");
    await user.type(screen.getByLabelText("Name"), "Keep{Enter}");
    await user.keyboard("{F10}");
    const dialog = screen.getByRole("dialog", { name: "Quit" });
    await user.click(within(dialog).getByRole("button", { name: "Don't save" }));
    expect(invoke).toHaveBeenCalledWith("quit");
  });

  it("saves a run that didn't save before quitting", async () => {
    const invoke = vi.fn(() => Promise.resolve());
    Object.assign(window, { __TAURI__: { core: { invoke } } });
    const posted = capture<SavedRuns>("post", "/api/runs", (body) => ({
      saved: body.runs.length,
      runs: body.runs,
    }));
    server.use(http.post("/api/runs", () => HttpResponse.error(), { once: true }));
    const user = await renderApp();
    await user.keyboard("{Alt>}u{/Alt}{Delete}");
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Couldn't save your runs"));
    await user.keyboard("{F10}");
    const dialog = screen.getByRole("dialog", { name: "Quit" });
    await user.click(within(dialog).getByRole("button", { name: "Save and quit" }));
    await waitFor(() => expect(invoke).toHaveBeenCalledWith("quit"));
    expect(posted).toEqual([{ runs: [expect.objectContaining({ tracks: ["/music/c.mp3"] })], deleted: [] }]);
  });

  it("asks before quitting the desktop app while a stick is being written", async () => {
    const invoke = vi.fn(() => Promise.resolve());
    Object.assign(window, { __TAURI__: { core: { invoke } } });
    server.use(
      http.get("/api/usb", () =>
        HttpResponse.json(
          usbStatus({
            job: usbJob({
              state: "running",
              target: "/Volumes/TOMDJ",
              format: "aiff",
              step: "Copying",
              done: 12,
              total: 4264,
            }),
          }),
        ),
      ),
    );
    const user = await renderApp();
    await user.keyboard("{Alt>}s{/Alt}");
    await screen.findByText("Copying · 12 of 4,264");
    await user.keyboard("{Alt>}c{/Alt}{F10}");
    const dialog = screen.getByRole("dialog", { name: "Quit" });
    expect(dialog).toHaveTextContent(
      "TOMDJ is still being written. If you quit now, it keeps the crates it had before this write.",
    );
    await user.click(within(dialog).getByRole("button", { name: "Quit anyway" }));
    expect(invoke).toHaveBeenCalledWith("quit");
  });

  it("asks about both unsaved changes and the stick being written", async () => {
    const invoke = vi.fn(() => Promise.resolve());
    Object.assign(window, { __TAURI__: { core: { invoke } } });
    server.use(
      http.get("/api/usb", () =>
        HttpResponse.json(
          usbStatus({ job: usbJob({ state: "running", target: "/Volumes/TOMDJ", format: "aiff" }) }),
        ),
      ),
    );
    const user = await renderApp();
    await user.keyboard("{Alt>}s{/Alt}");
    await screen.findByText("Starting…");
    await user.keyboard("{Alt>}c{/Alt}{F7}");
    await user.type(screen.getByLabelText("Name"), "Keep{Enter}");
    await user.keyboard("{F10}");
    expect(screen.getByRole("dialog", { name: "Quit" })).toHaveTextContent(
      "You have unsaved changes. Save them before you go? TOMDJ is still being written. If you quit now, it keeps the crates it had before this write.",
    );
  });

  it("asks before quitting the desktop app while a mix is being made", async () => {
    const invoke = vi.fn(() => Promise.resolve());
    Object.assign(window, { __TAURI__: { core: { invoke } } });
    server.use(
      http.get("/api/mixes/job", () => HttpResponse.json(idleJob({ state: "running", stage: "rendering" }))),
    );
    const user = await renderApp();
    await waitFor(() => expect(lastGuard(invoke)).toEqual({ reason: "a mix being made" }));
    await user.keyboard("{F10}");
    const dialog = screen.getByRole("dialog", { name: "Quit" });
    expect(dialog).toHaveTextContent(
      "A mix is still being made. If you quit now, you'll need to make it again.",
    );
    await user.click(within(dialog).getByRole("button", { name: "Quit anyway" }));
    expect(invoke).toHaveBeenCalledWith("quit");
  });

  it("asks before quitting the desktop app while the library is being updated", async () => {
    const invoke = vi.fn(() => Promise.resolve());
    Object.assign(window, { __TAURI__: { core: { invoke } } });
    server.use(
      http.get("/api/pipeline", () =>
        HttpResponse.json(
          pipelineStatus({ state: "running", steps: [pipelineStep("analyse", { state: "running" })] }),
        ),
      ),
    );
    const user = await renderApp();
    await user.keyboard("{Alt>}l{/Alt}");
    await waitFor(() => expect(lastGuard(invoke)).toEqual({ reason: "a library update" }));
    await user.keyboard("{F10}");
    expect(screen.getByRole("dialog", { name: "Quit" })).toHaveTextContent(
      "Your library is still being updated. If you quit now, the next update picks up where this one stopped.",
    );
  });

  it("tells the desktop app when quitting would lose something", async () => {
    const invoke = vi.fn(() => Promise.resolve());
    Object.assign(window, { __TAURI__: { core: { invoke } } });
    const user = await renderApp();
    await waitFor(() => expect(lastGuard(invoke)).toEqual({ reason: null }));
    await user.keyboard("{F7}");
    await user.type(screen.getByLabelText("Name"), "Keep{Enter}");
    await waitFor(() => expect(lastGuard(invoke)).toEqual({ reason: "unsaved changes" }));
    await user.keyboard("{F9}");
    await waitFor(() => expect(lastGuard(invoke)).toEqual({ reason: null }));
  });

  it("asks about unsaved changes when the desktop app is told to quit", async () => {
    const invoke = vi.fn(() => Promise.resolve());
    Object.assign(window, { __TAURI__: { core: { invoke } } });
    const user = await renderApp();
    await user.keyboard("{F7}");
    await user.type(screen.getByLabelText("Name"), "Keep{Enter}");
    await act(() => window.crate?.quit());
    const dialog = await screen.findByRole("dialog", { name: "Quit" });
    expect(dialog).toHaveTextContent("You have unsaved changes.");
    expect(within(dialog).getByRole("button", { name: "Save and quit" })).toHaveFocus();
    expect(invoke).not.toHaveBeenCalledWith("quit");
  });

  it.each([
    ["Enter", "{Enter}"],
    ["Space", " "],
  ])("focuses Cancel when macOS asks to quit, so a stray %s doesn't quit", async (_key, press) => {
    const invoke = vi.fn(() => Promise.resolve());
    Object.assign(window, { __TAURI__: { core: { invoke } } });
    server.use(
      http.get("/api/mixes/job", () => HttpResponse.json(idleJob({ state: "running", stage: "rendering" }))),
    );
    const user = await renderApp();
    await waitFor(() => expect(lastGuard(invoke)).toEqual({ reason: "a mix being made" }));
    await act(() => window.crate?.quit({ unprompted: true }));
    const dialog = await screen.findByRole("dialog", { name: "Quit" });
    expect(within(dialog).getByRole("button", { name: "Cancel" })).toHaveFocus();
    await user.keyboard(press);
    expect(invoke).not.toHaveBeenCalledWith("quit");
    expect(dialog).not.toBeInTheDocument();
  });

  it("focuses Cancel when macOS asks to quit while Crate's own quit dialog is open", async () => {
    const invoke = vi.fn(() => Promise.resolve());
    Object.assign(window, { __TAURI__: { core: { invoke } } });
    server.use(
      http.get("/api/mixes/job", () => HttpResponse.json(idleJob({ state: "running", stage: "rendering" }))),
    );
    const user = await renderApp();
    await waitFor(() => expect(lastGuard(invoke)).toEqual({ reason: "a mix being made" }));
    await user.keyboard("{F10}");
    expect(
      within(screen.getByRole("dialog", { name: "Quit" })).getByRole("button", { name: "Quit anyway" }),
    ).toHaveFocus();
    await act(() => window.crate?.quit({ unprompted: true }));
    const dialog = screen.getByRole("dialog", { name: "Quit" });
    expect(within(dialog).getByRole("button", { name: "Cancel" })).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(invoke).not.toHaveBeenCalledWith("quit");
  });

  it("does not offer quitting in a browser tab", async () => {
    await renderApp();
    expect(screen.getByRole("button", { name: /Quit/ })).toBeDisabled();
  });
});

group("usb sticks", () => {
  type Started = { target: string; format: UsbFormat; check: boolean; prune: number; stick: string };

  const WRITING = usbJob({
    state: "running",
    target: "/Volumes/TOMDJ",
    format: "aiff",
    step: "Copying and converting music",
    done: 12,
    total: 4264,
    current: "Shades of Jae.aiff",
  });

  function menu(): HTMLElement {
    return screen.getByRole("navigation", { name: "Sections" });
  }

  function sticks(): HTMLElement {
    return screen.getByRole("listbox", { name: "Sticks" });
  }

  async function openUsb() {
    const user = await renderApp();
    await user.keyboard("{Alt>}s{/Alt}");
    await screen.findByRole("listbox", { name: "Sticks" });
    return user;
  }

  it("opens the sticks plugged in with Alt+S and says what a write needs", async () => {
    await openUsb();
    expect(within(menu()).getByRole("button", { name: "USB", current: "page" })).toHaveAttribute(
      "title",
      "Write your crates to a USB stick for Pioneer CDJ and XDJ players (Alt+S)",
    );
    expect(within(sticks()).getByRole("option", { name: /TOMDJ/, selected: true })).toHaveTextContent(
      /TOMDJ\s*FAT32 · 64 GB · 41 GB free/,
    );
    expect(screen.getByRole("radio", { name: "Lossless" })).toBeChecked();
    expect(screen.getByText("about 38 GB")).toBeInTheDocument();
    expect(screen.getByText("about 14 GB")).toBeInTheDocument();
    expect(screen.getByText(/^Needs about 38 GB · TOMDJ has 41 GB free$/)).toBeInTheDocument();
    expect(screen.getByText(/^Plug in a stick/)).toHaveTextContent(
      "Plug in a stick formatted as MS-DOS (FAT32), which every Pioneer player reads. Older players like the XDJ-700 can't read exFAT, and none read Mac (APFS) sticks. To format one, open Disk Utility, choose View › Show All Devices, select the stick itself and erase it as MS-DOS (FAT) with the Master Boot Record scheme. Press R to look again.",
    );
    expect(screen.getByText(/^Writes your crates/)).toHaveTextContent(
      "Writes your crates, tempo playlists, roles and runs to the stick as a rekordbox library that Pioneer CDJ and XDJ players can read, with waveforms for every track, and a beat grid for every track with a steady beat once it's been analysed: crate grids in Terminal analyses them all. Music some players can't play, like FLAC, is converted on the way.",
    );
    expect(within(screen.getByRole("region", { name: "Sticks" })).getByText(/^Works with/)).toHaveTextContent(
      "Works with CDJ-3000, XDJ-XZ, XDJ-RX3 and older. The CDJ-3000X, CDJ-1500X, XDJ-AZ, XDJ-AN, OPUS-QUAD and OMNIS-DUO need OneLibrary: connect the stick to rekordbox 7.3 or later once after writing.",
    );
  });

  it("says when a stick has all the music in the sound you pick, but still needs writing", async () => {
    server.use(
      http.get("/api/usb", () =>
        HttpResponse.json(usbStatus({ volumes: [stickVolume({ needed: { aiff: 0, mp3: 109_000_000 } })] })),
      ),
    );
    await openUsb();
    expect(
      screen.getByText(
        /^No new music to copy \(writing still updates the playlists\) · TOMDJ has 41 GB free$/,
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("no new music")).toBeInTheDocument();
    expect(screen.getByText("about 109 MB")).toBeInTheDocument();
  });

  it("looks for sticks once when the tab opens, not over and over", async () => {
    const asked = { count: 0 };
    server.use(
      http.get("/api/usb", () => {
        asked.count += 1;
        return HttpResponse.json(usbStatus());
      }),
    );
    await openUsb();
    await new Promise((resolve) => setTimeout(resolve, 300));
    expect(asked.count).toBe(1);
  });

  it("works out what a write needs in the sound you pick", async () => {
    const user = await openUsb();
    await user.click(screen.getByRole("radio", { name: "Smaller" }));
    expect(screen.getByText(/^Needs about 14 GB · TOMDJ has 41 GB free$/)).toBeInTheDocument();
  });

  it("says how big the library is on a stick before one is plugged in", async () => {
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ volumes: [] }))));
    const user = await renderApp();
    await user.keyboard("{Alt>}s{/Alt}");
    expect(await screen.findByText("No sticks plugged in.")).toBeInTheDocument();
    expect(screen.getByText("about 199 GB")).toBeInTheDocument();
    expect(screen.getByText("about 70 GB")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "5Write" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "7Eject" })).toBeDisabled();
  });

  it("picks another stick with the arrow keys", async () => {
    const spare = stickVolume({ path: "/Volumes/SPARE", name: "SPARE", free: 7_900_000_000 });
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ volumes: [stickVolume(), spare] }))));
    const user = await openUsb();
    await user.keyboard("{ArrowDown}");
    expect(within(sticks()).getByRole("option", { name: /SPARE/ })).toHaveAttribute("aria-selected", "true");
    expect(
      screen.getByText(/^Needs about 38 GB · SPARE has 7\.9 GB free · not enough room$/),
    ).toBeInTheDocument();
  });

  it("says why a stick can't be written to", async () => {
    const reason = "tomdrive is ExFAT, and only FAT16 or FAT32 sticks work in every Pioneer player";
    const tomdrive = stickVolume({
      path: "/Volumes/tomdrive",
      name: "tomdrive",
      filesystem: "ExFAT",
      usable: false,
      reason,
    });
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ volumes: [tomdrive] }))));
    await openUsb();
    expect(within(sticks()).getByRole("option", { name: /tomdrive/ })).toHaveTextContent(reason);
    expect(screen.getByRole("button", { name: "Write to stick" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "5Write" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "6Check" })).toBeDisabled();
  });

  it("checks what a write would do", async () => {
    const started = capture<Started>("post", "/api/usb", (body) => usbJob({ state: "running", ...body }));
    const user = await openUsb();
    const checked = usbJob({
      state: "done",
      check: true,
      target: "/Volumes/TOMDJ",
      format: "aiff",
      plan: usbPlan({ cleared: 5, backup: 3_200_000 }),
    });
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ job: checked }))));
    await user.keyboard("k");
    await waitFor(() =>
      expect(started).toEqual([
        { target: "/Volumes/TOMDJ", format: "aiff", check: true, prune: 0, stick: "6E5F-1A2B" },
      ]),
    );
    const plan = await screen.findByLabelText("What a write does");
    expect(plan).toHaveTextContent(/Tracks\s*4,264 in 131 playlists/);
    expect(plan).toHaveTextContent(/Convert\s*2,587/);
    expect(plan).toHaveTextContent(/Renamed to fit the stick\s*2/);
    expect(plan).toHaveTextContent(/Back up the old library\s*3\.2 MB to your Mac/);
    expect(plan).toHaveTextContent(/Clear rekordbox's copy\s*5 files, kept on your Mac/);
    expect(screen.getByText(/^Needs 37 GB · TOMDJ has 41 GB free$/)).toBeInTheDocument();
    expect(within(menu()).getByRole("status")).toHaveTextContent(
      "Checked TOMDJ: see USB for what a write would do",
    );
  });

  it("keeps a check's outcome on show until the USB tab is opened", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const checking = usbJob({ state: "running", check: true, target: "/Volumes/TOMDJ", format: "aiff" });
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ job: checking }))));
    const user = await openUsb();
    await user.keyboard("{Alt>}c{/Alt}");
    const checked = usbJob({ ...checking, state: "done", plan: usbPlan() });
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ job: checked }))));
    await vi.waitFor(async () => {
      await vi.advanceTimersByTimeAsync(1000);
      expect(within(menu()).getByRole("status")).toHaveTextContent(
        "Checked TOMDJ: see USB for what a write would do",
      );
    });
    await vi.advanceTimersByTimeAsync(10_000);
    expect(within(menu()).getByRole("status")).toHaveTextContent(
      "Checked TOMDJ: see USB for what a write would do",
    );
    await user.keyboard("{Alt>}s{/Alt}");
    await screen.findByLabelText("What a write does");
    expect(within(menu()).getByRole("status")).toHaveTextContent(
      "Checked TOMDJ: see USB for what a write would do",
    );
  });

  it("puts what stops a write before what the write would do", async () => {
    const problem = "TOMDJ needs 52 GB but has 41 GB free";
    const checked = usbJob({
      state: "done",
      check: true,
      target: "/Volumes/TOMDJ",
      format: "aiff",
      plan: usbPlan({ problems: [problem] }),
    });
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ job: checked }))));
    await openUsb();
    const plan = screen.getByLabelText("What a write would do once that's fixed");
    expect(screen.getByText("What a write would do once that's fixed")).toBeVisible();
    expect(plan).not.toHaveTextContent("rekordbox's copy");
    expect(plan).not.toHaveTextContent("Back up");
    expect(
      screen.getByText(problem).compareDocumentPosition(plan) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("doesn't show a check made for the other sound", async () => {
    const checked = usbJob({
      state: "done",
      check: true,
      target: "/Volumes/TOMDJ",
      format: "aiff",
      plan: usbPlan(),
    });
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ job: checked }))));
    const user = await openUsb();
    expect(screen.getByLabelText("What a write does")).toBeInTheDocument();
    await user.click(screen.getByRole("radio", { name: "Smaller" }));
    expect(screen.queryByLabelText("What a write does")).not.toBeInTheDocument();
    expect(screen.getByText(/^Needs about 14 GB · TOMDJ has 41 GB free$/)).toBeInTheDocument();
  });

  it("doesn't show a check made on another stick with the same name", async () => {
    const checked = usbJob({
      state: "done",
      check: true,
      target: "/Volumes/TOMDJ",
      format: "aiff",
      plan: usbPlan(),
    });
    const another = stickVolume({ id: "0B5E-11A1" });
    server.use(
      http.get("/api/usb", () => HttpResponse.json(usbStatus({ volumes: [another], job: checked }))),
    );
    await openUsb();
    expect(screen.queryByLabelText("What a write does")).not.toBeInTheDocument();
    expect(screen.getByText(/^Needs about 38 GB · TOMDJ has 41 GB free$/)).toBeInTheDocument();
  });

  const GUARD =
    "this would remove 480 of the 4264 tracks on TOMDJ, with any cues set on the deck: check the music is reachable and the playlists are the ones you meant";
  const SHOWN =
    "This would remove 480 of the 4264 tracks on TOMDJ, with any cues set on the deck: check the music is reachable and the playlists are the ones you meant";

  it.each([
    [
      "a refused write",
      usbJob({ state: "failed", target: "/Volumes/TOMDJ", format: "aiff", error: GUARD, dropping: 480 }),
    ],
    [
      "a check",
      usbJob({
        state: "done",
        check: true,
        target: "/Volumes/TOMDJ",
        format: "aiff",
        plan: usbPlan({ dropping: 480, problems: [GUARD] }),
      }),
    ],
  ])("starts what %s found with a capital letter", async (_job, job) => {
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ job }))));
    await openUsb();
    expect(screen.getByText(SHOWN)).toBeInTheDocument();
  });

  const HOLDS =
    "TOMDJ holds your music folder /Volumes/TOMDJ/Contents, and Crate won't write to it because writing could remove that music: copy the music to your Mac or another drive and use that folder instead, or use another stick";

  it.each([
    [
      "a refused write",
      usbJob({ state: "failed", target: "/Volumes/TOMDJ", format: "aiff", error: GUARD, dropping: 480 }),
    ],
    [
      "a check",
      usbJob({
        state: "done",
        check: true,
        target: "/Volumes/TOMDJ",
        format: "aiff",
        plan: usbPlan({ dropping: 480, problems: [GUARD] }),
      }),
    ],
  ])("never offers to write anyway to a stick that holds a music folder after %s", async (_job, job) => {
    const holding = stickVolume({ usable: false, reason: HOLDS });
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ volumes: [holding], job }))));
    const user = await openUsb();
    expect(within(sticks()).getByRole("option", { name: /TOMDJ/ })).toHaveTextContent(HOLDS);
    expect(screen.queryByText(/write anyway/)).not.toBeInTheDocument();
    await user.keyboard("{F5}");
    expect(screen.queryByRole("dialog", { name: "Write to TOMDJ" })).not.toBeInTheDocument();
  });

  it("counts a single playlist as one playlist", async () => {
    const checked = usbJob({
      state: "done",
      check: true,
      target: "/Volumes/TOMDJ",
      format: "aiff",
      plan: usbPlan({ tracks: 7, playlists: 1 }),
    });
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ job: checked }))));
    await openUsb();
    expect(screen.getByText("7 in 1 playlist")).toBeInTheDocument();
  });

  it("asks before a write takes a lot of tracks off the stick", async () => {
    const checked = usbJob({
      state: "done",
      check: true,
      target: "/Volumes/TOMDJ",
      format: "aiff",
      plan: usbPlan({ dropping: 480, problems: [GUARD] }),
    });
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ job: checked }))));
    const started = capture<Started>("post", "/api/usb", (body) => usbJob({ state: "running", ...body }));
    const user = await openUsb();
    expect(screen.getByText(SHOWN)).toBeInTheDocument();
    expect(screen.getByText("Press F5 to write anyway and take them off TOMDJ.")).toBeInTheDocument();
    await user.keyboard("{F5}");
    const dialog = screen.getByRole("dialog", { name: "Write to TOMDJ" });
    expect(dialog).toHaveTextContent(
      "This write takes 480 tracks off TOMDJ, along with any cues set on the deck for them. Check your music is reachable and your crates are the ones you meant. It keeps a copy of the old library, rekordbox's copy included, on your Mac. Write anyway?",
    );
    await user.click(within(dialog).getByRole("button", { name: "Remove and write" }));
    await waitFor(() =>
      expect(started).toEqual([
        { target: "/Volumes/TOMDJ", format: "aiff", check: false, prune: 480, stick: "6E5F-1A2B" },
      ]),
    );
  });

  it("offers to take the tracks off after a write was refused for them", async () => {
    const refused = usbJob({
      state: "failed",
      target: "/Volumes/TOMDJ",
      format: "aiff",
      error: GUARD,
      dropping: 480,
    });
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ job: refused }))));
    const started = capture<Started>("post", "/api/usb", (body) => usbJob({ state: "running", ...body }));
    const user = await openUsb();
    expect(screen.getByText("Press F5 to write anyway and take them off TOMDJ.")).toBeInTheDocument();
    await user.click(screen.getByRole("radio", { name: "Smaller" }));
    expect(screen.queryByText("Press F5 to write anyway and take them off TOMDJ.")).not.toBeInTheDocument();
    await user.click(screen.getByRole("radio", { name: "Lossless" }));
    await user.keyboard("{F5}");
    const dialog = screen.getByRole("dialog", { name: "Write to TOMDJ" });
    await user.click(within(dialog).getByRole("button", { name: "Remove and write" }));
    await waitFor(() =>
      expect(started).toEqual([
        { target: "/Volumes/TOMDJ", format: "aiff", check: false, prune: 480, stick: "6E5F-1A2B" },
      ]),
    );
  });

  it("keeps a refused write's offer to take tracks off with the stick it was refused for", async () => {
    const refused = usbJob({
      state: "failed",
      target: "/Volumes/TOMDJ",
      stick: "0B5E-0000",
      format: "aiff",
      error: GUARD,
      dropping: 480,
      log: [GUARD],
    });
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ job: refused }))));
    const started = capture<Started>("post", "/api/usb", (body) => usbJob({ state: "running", ...body }));
    const user = await openUsb();
    expect(screen.queryByText("Press F5 to write anyway and take them off TOMDJ.")).not.toBeInTheDocument();
    expect(screen.queryByText(SHOWN)).not.toBeInTheDocument();
    await user.keyboard("{F5}");
    const dialog = screen.getByRole("dialog", { name: "Write to TOMDJ" });
    await user.click(within(dialog).getByRole("button", { name: "Write" }));
    await waitFor(() =>
      expect(started).toEqual([
        { target: "/Volumes/TOMDJ", format: "aiff", check: false, prune: 0, stick: "6E5F-1A2B" },
      ]),
    );
  });

  it("forgets how many tracks a refused write would take off once you start a library update", async () => {
    const refused = usbJob({
      state: "failed",
      target: "/Volumes/TOMDJ",
      stick: "6E5F-1A2B",
      format: "aiff",
      error: GUARD,
      dropping: 480,
      log: [GUARD],
    });
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ job: refused }))));
    const user = await openUsb();
    expect(await screen.findByText("Press F5 to write anyway and take them off TOMDJ.")).toBeInTheDocument();
    await user.keyboard("{Alt>}l{/Alt}");
    server.use(
      http.get("/api/usb", () => delay("infinite")),
      http.get("/api/pipeline", () =>
        HttpResponse.json(
          pipelineStatus({
            state: "done",
            steps: [pipelineStep("cluster", { state: "done", summary: "Built 38 crates" })],
          }),
        ),
      ),
    );
    await user.keyboard("{F5}");
    await waitFor(() => expect(within(menu()).getByRole("status")).toHaveTextContent("Library updated"), {
      timeout: 3000,
    });
    await user.keyboard("{Alt>}s{/Alt}");
    await screen.findByRole("listbox", { name: "Sticks" });
    expect(screen.queryByText("Press F5 to write anyway and take them off TOMDJ.")).not.toBeInTheDocument();
    await user.keyboard("{F5}");
    const dialog = screen.getByRole("dialog", { name: "Write to TOMDJ" });
    expect(within(dialog).getByRole("button", { name: "Write" })).toBeInTheDocument();
  });

  it("forgets the count even when a stick look-up was on its way as the update started", async () => {
    const refused = usbJob({
      state: "failed",
      target: "/Volumes/TOMDJ",
      stick: "6E5F-1A2B",
      format: "aiff",
      error: GUARD,
      dropping: 480,
      log: [GUARD],
    });
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ job: refused }))));
    const user = await openUsb();
    expect(await screen.findByText("Press F5 to write anyway and take them off TOMDJ.")).toBeInTheDocument();
    const reached = signal();
    const released = signal();
    server.use(
      http.get(
        "/api/usb",
        async () => {
          reached.fire();
          await released.promise;
          return HttpResponse.json(
            usbStatus({ volumes: [stickVolume({ free: 12_000_000_000 })], job: refused }),
          );
        },
        { once: true },
      ),
    );
    await user.keyboard("r");
    await reached.promise;
    server.use(http.get("/api/usb", () => delay("infinite")));
    await user.keyboard("{Alt>}l{/Alt}");
    server.use(
      http.get("/api/pipeline", () =>
        HttpResponse.json(
          pipelineStatus({
            state: "done",
            steps: [pipelineStep("cluster", { state: "done", summary: "Built 38 crates" })],
          }),
        ),
      ),
    );
    await user.keyboard("{F5}");
    await waitFor(() => expect(within(menu()).getByRole("status")).toHaveTextContent("Library updated"), {
      timeout: 3000,
    });
    await user.keyboard("{Alt>}s{/Alt}");
    await screen.findByRole("listbox", { name: "Sticks" });
    released.fire();
    expect(await screen.findByText("FAT32 · 64 GB · 12 GB free")).toBeInTheDocument();
    expect(screen.queryByText("Press F5 to write anyway and take them off TOMDJ.")).not.toBeInTheDocument();
  });

  it("keeps a failed write's problem and output with the stick it was for", async () => {
    const failed = usbJob({
      state: "failed",
      target: "/Volumes/TOMDJ",
      format: "aiff",
      error: "rekordbox is running: quit it first",
      log: ["Planning", "rekordbox is running: quit it first"],
    });
    const spare = stickVolume({ path: "/Volumes/SPARE", name: "SPARE" });
    server.use(
      http.get("/api/usb", () =>
        HttpResponse.json(usbStatus({ volumes: [stickVolume(), spare], job: failed })),
      ),
    );
    const user = await openUsb();
    expect(screen.getByRole("log", { name: "Output" })).toHaveTextContent("Planning");
    await user.click(screen.getByRole("option", { name: /SPARE/ }));
    expect(screen.getByText("Write to SPARE")).toBeInTheDocument();
    expect(screen.queryAllByText("rekordbox is running: quit it first")).toEqual([]);
    expect(screen.queryByRole("log", { name: "Output" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("option", { name: /TOMDJ/ }));
    expect(screen.getByRole("log", { name: "Output" })).toHaveTextContent("Planning");
  });

  it("leaves the output where you scrolled it until a new line comes in", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const log = ["Planning", "rekordbox is running: quit it first"];
    const failed = usbJob({ state: "failed", target: "/Volumes/TOMDJ", format: "aiff", error: log[1], log });
    const looked: UsbStatus[] = [];
    server.use(
      http.get("/api/usb", () => {
        const status = usbStatus({ job: failed });
        looked.push(status);
        return HttpResponse.json(status);
      }),
    );
    await openUsb();
    const output = screen.getByRole("log", { name: "Output" });
    const scrolled: number[] = [];
    Object.defineProperty(output, "scrollTop", {
      configurable: true,
      get: () => 0,
      set: (value: number) => scrolled.push(value),
    });
    const before = looked.length;
    await vi.advanceTimersByTimeAsync(5000);
    await waitFor(() => expect(looked.length).toBeGreaterThan(before));
    expect(scrolled).toEqual([]);
    const later = usbJob({ ...failed, log: [...log, "Stopped"] });
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ job: later }))));
    await vi.advanceTimersByTimeAsync(5000);
    await waitFor(() => expect(scrolled).toHaveLength(1));
  });

  it("drops a stick's problem once crate moves on to another stick", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const spare = stickVolume({ path: "/Volumes/SPARE", name: "SPARE" });
    server.use(
      http.get("/api/usb", () => HttpResponse.json(usbStatus({ volumes: [stickVolume(), spare] }))),
      http.post("/api/usb", () =>
        HttpResponse.json({ error: "that stick isn't plugged in" }, { status: 404 }),
      ),
    );
    const user = await openUsb();
    await user.click(screen.getByRole("button", { name: "Check first" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That stick isn't plugged in");
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ volumes: [spare] }))));
    await vi.advanceTimersByTimeAsync(5000);
    await screen.findByText("Write to SPARE");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("writes to the stick once you say so", async () => {
    const started = capture<Started>("post", "/api/usb", (body) => usbJob({ state: "running", ...body }));
    const user = await openUsb();
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ job: WRITING }))));
    await user.keyboard("w");
    const dialog = screen.getByRole("dialog", { name: "Write to TOMDJ" });
    expect(dialog).toHaveTextContent(
      "Write your crates, tempo playlists, roles and runs to TOMDJ? Crate replaces what it wrote there before, clears rekordbox's OneLibrary copy if there is one, and leaves everything else on the stick alone. It keeps a copy of the old library, rekordbox's copy included, on your Mac.",
    );
    expect(started).toEqual([]);
    await user.click(within(dialog).getByRole("button", { name: "Write" }));
    await waitFor(() =>
      expect(started).toEqual([
        { target: "/Volumes/TOMDJ", format: "aiff", check: false, prune: 0, stick: "6E5F-1A2B" },
      ]),
    );
    expect(await screen.findByText("Copying and converting music · 12 of 4,264")).toBeInTheDocument();
    expect(screen.getByText("Shades of Jae.aiff")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "5Write" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "7Eject" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "8Stop" })).toBeEnabled();
    const written = usbJob({ state: "done", target: "/Volumes/TOMDJ", format: "aiff" });
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ job: written }))));
    await waitFor(
      () =>
        expect(within(menu()).getByRole("status")).toHaveTextContent(
          "Written to TOMDJ. Eject it before you unplug it.",
        ),
      { timeout: 3000 },
    );
  });

  it("lists what a write left off the stick", async () => {
    const missing = "/music/Shades of Jae.flac is missing";
    const written = usbJob({
      state: "done",
      target: "/Volumes/TOMDJ",
      format: "aiff",
      warnings: [missing],
      left_off: 1,
    });
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ job: written }))));
    await openUsb();
    expect(screen.getByText(`! ${missing}`)).toBeInTheDocument();
    expect(screen.getByText("1 track was left off TOMDJ.")).toBeInTheDocument();
  });

  it("keeps following a write when one look at the stick fails", async () => {
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ job: WRITING }))));
    const user = await renderApp();
    await user.keyboard("{Alt>}s{/Alt}");
    await screen.findByText("Copying and converting music · 12 of 4,264");
    const written = usbJob({ state: "done", target: "/Volumes/TOMDJ", format: "aiff" });
    server.use(
      http.get("/api/usb", () => HttpResponse.error(), { once: true }),
      http.get("/api/usb", () => HttpResponse.json(usbStatus({ job: written }))),
    );
    await waitFor(
      () =>
        expect(within(menu()).getByRole("status")).toHaveTextContent(
          "Written to TOMDJ. Eject it before you unplug it.",
        ),
      { timeout: 4000 },
    );
    expect(screen.getByRole("button", { name: "8Stop" })).toBeDisabled();
  });

  it.each([
    [
      "write",
      false,
      "Crate restarted before TOMDJ was written. It may hold a half-written track, so write it again before you play from it.",
    ],
    ["check", true, "Crate restarted before it finished checking TOMDJ."],
  ])("says when Crate restarted before a %s finished", async (_job, check, said) => {
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ job: { ...WRITING, check } }))));
    const user = await renderApp();
    await user.keyboard("{Alt>}s{/Alt}");
    await screen.findByText("Copying and converting music · 12 of 4,264");
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus())));
    await waitFor(() => expect(within(menu()).getByRole("status")).toHaveTextContent(said), {
      timeout: 4000,
    });
    expect(screen.getByRole("button", { name: "8Stop" })).toBeDisabled();
  });

  it("closes the write dialog when its stick goes, rather than writing to another", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const spare = stickVolume({ path: "/Volumes/SPARE", name: "SPARE" });
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ volumes: [stickVolume(), spare] }))));
    const started = capture<Started>("post", "/api/usb", (body) => usbJob({ state: "running", ...body }));
    const user = await openUsb();
    await user.keyboard("{ArrowDown}w");
    expect(screen.getByRole("dialog", { name: "Write to SPARE" })).toBeInTheDocument();
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ volumes: [stickVolume()] }))));
    await vi.advanceTimersByTimeAsync(5000);
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(within(menu()).getByRole("status")).toHaveTextContent(
      "The SPARE you picked isn't plugged in any more, so nothing was written.",
    );
    await user.keyboard("{Enter}");
    expect(started).toEqual([]);
  });

  it("closes the write dialog when another stick with the same name takes its place", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const started = capture<Started>("post", "/api/usb", (body) => usbJob({ state: "running", ...body }));
    const user = await openUsb();
    await user.keyboard("w");
    expect(screen.getByRole("dialog", { name: "Write to TOMDJ" })).toBeInTheDocument();
    server.use(
      http.get("/api/usb", () =>
        HttpResponse.json(usbStatus({ volumes: [stickVolume({ id: "0B5E-0000" })] })),
      ),
    );
    await vi.advanceTimersByTimeAsync(5000);
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(within(menu()).getByRole("status")).toHaveTextContent(
      "The TOMDJ you picked isn't plugged in any more, so nothing was written.",
    );
    await user.keyboard("{Enter}");
    expect(started).toEqual([]);
  });

  it("gives the desk back when the stick goes while the write dialog is open", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = await openUsb();
    await user.keyboard("w");
    expect(screen.getByRole("dialog", { name: "Write to TOMDJ" })).toBeInTheDocument();
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ volumes: [] }))));
    await vi.advanceTimersByTimeAsync(5000);
    await screen.findByText("No sticks plugged in.");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByRole("main")).toHaveProperty("inert", false);
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus())));
    await vi.advanceTimersByTimeAsync(5000);
    await screen.findByRole("option", { name: /TOMDJ/ });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("saves crate changes before writing them to a stick", async () => {
    const saved = capture<Saved>("post", "/api/save", (body) => ({ saved: body.vibes.length }));
    const started = capture<Started>("post", "/api/usb", (body) => usbJob({ state: "running", ...body }));
    const user = await renderApp();
    await user.keyboard("{Tab}{F8}");
    await user.click(
      within(screen.getByRole("dialog", { name: "Dissolve" })).getByRole("button", { name: "Dissolve" }),
    );
    await user.keyboard("{Alt>}s{/Alt}");
    await screen.findByRole("listbox", { name: "Sticks" });
    await user.keyboard("{F5}");
    const dialog = screen.getByRole("dialog", { name: "Write to TOMDJ" });
    expect(dialog).toHaveTextContent("You have unsaved changes. Save them first so TOMDJ gets them?");
    await user.click(within(dialog).getByRole("button", { name: "Save and write" }));
    await waitFor(() => expect(started).toHaveLength(1));
    expect(saved).toHaveLength(1);
  });

  it("stops the stick being written with F8, and leaves the library update alone", async () => {
    const stopped = capture<object>("post", "/api/usb/stop", () => usbJob({ ...WRITING, step: "Stopping" }));
    const updateStopped = capture<object>("post", "/api/pipeline/stop", () =>
      pipelineStatus({ state: "stopped" }),
    );
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ job: WRITING }))));
    const user = await renderApp();
    await user.keyboard("{Alt>}s{/Alt}");
    expect(await screen.findByText("Copying and converting music · 12 of 4,264")).toBeInTheDocument();
    await user.keyboard("{F8}");
    await waitFor(() => expect(stopped).toHaveLength(1));
    expect(updateStopped).toEqual([]);
  });

  it("ejects the stick", async () => {
    const ejected = capture<{ target: string }>("post", "/api/usb/eject", (body) => ({
      ejected: body.target,
    }));
    const user = await openUsb();
    await user.keyboard("e");
    await waitFor(() => expect(ejected).toEqual([{ target: "/Volumes/TOMDJ" }]));
    expect(within(menu()).getByRole("status")).toHaveTextContent("Ejected TOMDJ. You can unplug it now.");
  });

  it("lists the USB keys in Help", async () => {
    const user = await openUsb();
    await user.keyboard("?");
    const help = screen.getByRole("dialog", { name: "Help" });
    expect(help).toHaveTextContent("USB sticks");
    expect(help).toHaveTextContent("Write your crates to the stick");
    expect(help).toHaveTextContent("Stop writing the stick");
    expect(within(help).getByText("F6 K")).toBeInTheDocument();
  });

  it("moves through the sticks as the other lists do", async () => {
    const spare = stickVolume({ path: "/Volumes/NO NAME", name: "NO NAME" });
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ volumes: [stickVolume(), spare] }))));
    const user = await openUsb();
    const list = screen.getByRole("listbox", { name: "Sticks" });
    list.focus();
    await user.keyboard("{ArrowDown}");
    const chosen = within(list).getByRole("option", { selected: true });
    expect(chosen).toHaveTextContent("NO NAME");
    expect(list).toHaveAttribute("aria-activedescendant", chosen.id);
    await user.keyboard("{Enter}");
    expect(within(list).getByRole("option", { selected: true })).toBe(chosen);
    expect(
      within(list)
        .getAllByRole("option")
        .map((option) => option.tabIndex),
    ).toEqual([-1, -1]);
  });

  it("keeps the stick being written chosen until it's done", async () => {
    const spare = stickVolume({ path: "/Volumes/SPARE", name: "SPARE" });
    server.use(
      http.get("/api/usb", () =>
        HttpResponse.json(usbStatus({ volumes: [stickVolume(), spare], job: WRITING })),
      ),
    );
    const user = await openUsb();
    await screen.findByText("Copying and converting music · 12 of 4,264");
    await user.click(screen.getByRole("option", { name: /SPARE/ }));
    await user.keyboard("{ArrowDown}");
    expect(screen.getByRole("option", { selected: true })).toHaveTextContent("TOMDJ");
    expect(screen.getByText("Write to TOMDJ")).toBeInTheDocument();
    expect(screen.getByRole("option", { name: /SPARE/ })).toHaveAttribute("aria-disabled", "true");
  });

  it("leaves the arrow keys to the Sound choice when it has focus", async () => {
    const spare = stickVolume({ path: "/Volumes/SPARE", name: "SPARE" });
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ volumes: [stickVolume(), spare] }))));
    const user = await openUsb();
    await user.click(screen.getByRole("radio", { name: "Lossless" }));
    await user.keyboard("{ArrowDown}");
    expect(screen.getByRole("radio", { name: "Smaller" })).toBeChecked();
    expect(screen.getByText("Write to TOMDJ")).toBeInTheDocument();
  });

  it("leaves C to auto-advance on the USB tab", async () => {
    const started = capture<Started>("post", "/api/usb", (body) => usbJob({ state: "running", ...body }));
    const user = await openUsb();
    await user.keyboard("c");
    expect(within(menu()).getByRole("status")).toHaveTextContent("Auto-advance off");
    expect(started).toEqual([]);
  });

  const UNBUILT = usbStatus({
    playlists: false,
    estimates: { aiff: 0, mp3: 0 },
    volumes: [stickVolume({ needed: { aiff: 0, mp3: 0 } })],
  });

  it("points to Library before there are any crates to write", async () => {
    server.use(http.get("/api/usb", () => HttpResponse.json(UNBUILT)));
    await openUsb();
    expect(screen.getByText("No crates yet. Open Library (Alt+L) and update it first.")).toBeInTheDocument();
    expect(screen.queryByText(/no new music/i)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Write to stick" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Check first" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "5Write" })).toBeDisabled();
  });

  it("doesn't count what a write needs while the first crates are being made", async () => {
    server.use(
      http.get("/api/usb", () => HttpResponse.json(UNBUILT)),
      http.get("/api/pipeline", () =>
        HttpResponse.json(
          pipelineStatus({ state: "running", steps: [pipelineStep("scan", { state: "running" })] }),
        ),
      ),
    );
    await openUsb();
    await screen.findByText("Your library is being updated. You can write to a stick once that's done.");
    expect(screen.queryByText(/no new music/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/^No crates yet/)).not.toBeInTheDocument();
  });

  it("holds off writing while the library is being updated", async () => {
    server.use(
      http.get("/api/pipeline", () =>
        HttpResponse.json(
          pipelineStatus({ state: "running", steps: [pipelineStep("scan", { state: "running" })] }),
        ),
      ),
    );
    await openUsb();
    expect(
      await screen.findByText("Your library is being updated. You can write to a stick once that's done."),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Write to stick" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Check first" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "5Write" })).toBeDisabled();
  });

  it("says when Crate won't use a stick because the library is being updated", async () => {
    server.use(
      http.post("/api/usb", () =>
        HttpResponse.json(
          { error: "your library is being updated: try again once that's done" },
          { status: 409 },
        ),
      ),
    );
    const user = await openUsb();
    await user.click(screen.getByRole("button", { name: "Check first" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Your library is being updated: try again once that's done",
    );
  });

  it("holds off updating the library while a stick is being written", async () => {
    const started = capture<{ steps: StepName[] }>("post", "/api/pipeline", (body) =>
      pipelineStatus({ state: "running", steps: body.steps.map((name) => pipelineStep(name)) }),
    );
    server.use(http.get("/api/usb", () => HttpResponse.json(usbStatus({ job: WRITING }))));
    const user = await openUsb();
    await screen.findByText("Copying and converting music · 12 of 4,264");
    await user.keyboard("{Alt>}l{/Alt}");
    expect(
      await screen.findByText("TOMDJ is being written. You can update the library once that's done."),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Update the library" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "5Update" })).toBeDisabled();
    await user.keyboard("u{F5}");
    expect(started).toEqual([]);
  });
});

group("dialogs", () => {
  function scrollArea(dialog: HTMLElement): HTMLElement {
    const area = dialog.querySelector(".body");
    if (!(area instanceof HTMLElement)) {
      throw new Error("The dialog has nowhere to scroll");
    }
    return area;
  }

  function tooTall(area: HTMLElement): HTMLElement {
    Object.defineProperties(area, {
      scrollHeight: { configurable: true, value: 800 },
      clientHeight: { configurable: true, value: 400 },
    });
    return area;
  }

  it.each([
    ["{ArrowDown}", 16],
    ["{PageDown}", 384],
    ["{End}", 400],
    ["{End}{ArrowUp}", 384],
    ["{End}{Home}", 0],
  ])("scrolls Help that's taller than the window with %s", async (pressed, top) => {
    const user = await renderApp();
    await user.keyboard("{F1}");
    const area = tooTall(scrollArea(screen.getByRole("dialog", { name: "Help" })));
    await user.keyboard(pressed);
    expect(area.scrollTop).toBe(top);
  });

  it("keeps OK focused when Help opens", async () => {
    const user = await renderApp();
    await user.keyboard("{F1}");
    expect(
      within(screen.getByRole("dialog", { name: "Help" })).getByRole("button", { name: "OK" }),
    ).toHaveFocus();
  });

  it("keeps OK focused when the scroll arrow is clicked", async () => {
    const user = await renderApp();
    await user.keyboard("{F1}");
    const dialog = screen.getByRole("dialog", { name: "Help" });
    const scrollBy = vi.fn();
    Object.defineProperty(tooTall(scrollArea(dialog)), "scrollBy", { configurable: true, value: scrollBy });
    await user.click(within(dialog).getByText("▼"));
    expect(scrollBy).toHaveBeenCalledWith({ top: 48 });
    expect(within(dialog).getByRole("button", { name: "OK" })).toHaveFocus();
  });

  it.each(["{ArrowDown}", "{PageDown}"])(
    "leaves %s to the crate list when the dialog is taller than the window",
    async (pressed) => {
      const user = await renderApp();
      await user.keyboard("{F6}");
      const dialog = screen.getByRole("dialog", { name: "Move track to" });
      const area = tooTall(scrollArea(dialog));
      await user.keyboard(pressed);
      expect(within(dialog).getByRole("option", { selected: true })).not.toHaveTextContent("New crate");
      expect(area.scrollTop).toBe(0);
    },
  );

  it("leaves the arrow keys to the field being typed in", async () => {
    const user = await renderApp();
    await user.keyboard("{Alt>}u{/Alt}{F4}");
    const dialog = screen.getByRole("dialog", { name: "Rename run" });
    const area = tooTall(scrollArea(dialog));
    await user.keyboard("{ArrowDown}");
    expect(area.scrollTop).toBe(0);
  });
});

group("zoom", () => {
  type Invoke = (command: string, args?: { level: Zoom }) => Promise<unknown>;

  function macApp(zoomTo: (level: Zoom) => Promise<unknown> = roomFor(1.75)): Mock<Invoke> {
    const invoke = vi.fn<Invoke>((command, args) =>
      command === "zoom" && args ? zoomTo(args.level) : Promise.resolve(),
    );
    Object.assign(window, { __TAURI__: { core: { invoke } } });
    return invoke;
  }

  function roomFor(largest: Zoom): (level: Zoom) => Promise<Zoom> {
    return (level) => Promise.resolve(level > largest ? largest : level);
  }

  function zooms(invoke: Mock<Invoke>): unknown[] {
    return invoke.mock.calls.filter(([command]) => command === "zoom").map(([, args]) => args);
  }

  function posts(initial: Partial<Settings> = {}): Partial<Settings>[] {
    server.use(http.get("/api/settings", () => HttpResponse.json(settings(initial))));
    return capture<Partial<Settings>>("post", "/api/settings", (body) => settings({ ...initial, ...body }));
  }

  function badge(): HTMLElement | null {
    return within(screen.getByRole("navigation", { name: "Sections" })).queryByTitle(/^Zoom/);
  }

  function keyFor(meaning: string): string | null {
    return screen.getByText(meaning).previousElementSibling?.textContent ?? null;
  }

  it("zooms the Mac app in from the View menu, says so and remembers it", async () => {
    const invoke = macApp();
    const posted = posts();
    await renderApp();
    await act(() => window.crate?.zoom("in"));
    await waitFor(() => expect(posted).toEqual([{ zoom: 1.25 }]));
    expect(screen.getByRole("status")).toHaveTextContent("Zoom 125% · ⌘0 goes back to 100%");
    expect(badge()).toHaveTextContent("125%");
    expect(zooms(invoke)).toEqual([{ level: 1 }, { level: 1.25 }]);
  });

  it("zooms in with ⌘+, which the menu's ⌘= doesn't catch", async () => {
    const invoke = macApp();
    const posted = posts();
    await renderApp();
    expect(
      await fireEvent.keyDown(document.body, { key: "+", code: "Equal", metaKey: true, shiftKey: true }),
    ).toBe(false);
    await waitFor(() => expect(posted).toEqual([{ zoom: 1.25 }]));
    expect(zooms(invoke)).toEqual([{ level: 1 }, { level: 1.25 }]);
  });

  it("stays at 175% and saves nothing when the screen has no room for 200%", async () => {
    const invoke = macApp(roomFor(1.75));
    const posted = posts({ zoom: 1.75 });
    await renderApp();
    await waitFor(() => expect(badge()).toHaveTextContent("175%"));
    await act(() => window.crate?.zoom("in"));
    await waitFor(() =>
      expect(screen.getByRole("status")).toHaveTextContent(/^This screen has room for up to 175%$/),
    );
    expect(badge()).toHaveTextContent("175%");
    await act(() => window.crate?.zoom("out"));
    await waitFor(() => expect(posted).toEqual([{ zoom: 1.5 }]));
    expect(zooms(invoke)).toEqual([{ level: 1.75 }, { level: 2 }, { level: 1.5 }]);
  });

  it("opens a saved 200% as far as the screen allows and keeps 200% for a bigger screen", async () => {
    const invoke = macApp(roomFor(1.75));
    const posted = posts({ zoom: 2 });
    const user = await renderApp();
    await waitFor(() => expect(badge()).toHaveTextContent("175%"));
    await user.keyboard("c");
    await waitFor(() => expect(posted).toEqual([{ auto: false }]));
    expect(zooms(invoke)).toEqual([{ level: 2 }]);
  });

  it("sets the Mac app back to 100% when a page opens without a saved zoom", async () => {
    const invoke = macApp();
    posts();
    await renderApp();
    await waitFor(() => expect(zooms(invoke)).toEqual([{ level: 1 }]));
    expect(badge()).not.toBeInTheDocument();
  });

  it("leaves the Mac app's zoom alone until the saved zoom arrives", async () => {
    const invoke = macApp();
    const asked = signal();
    const answer = signal();
    server.use(
      http.get("/api/settings", async () => {
        asked.fire();
        await answer.promise;
        return HttpResponse.json(settings({ zoom: 1.5 }));
      }),
    );
    await mountApp();
    await asked.promise;
    expect(zooms(invoke)).toEqual([]);
    answer.fire();
    await waitFor(() => expect(badge()).toHaveTextContent("150%"));
    expect(zooms(invoke)).toEqual([{ level: 1.5 }]);
  });

  it("goes back to 100% with Actual Size", async () => {
    const invoke = macApp();
    const posted = posts({ zoom: 1.5 });
    await renderApp();
    await waitFor(() => expect(badge()).toHaveTextContent("150%"));
    await act(() => window.crate?.zoom("reset"));
    await waitFor(() => expect(posted).toEqual([{ zoom: 1 }]));
    expect(screen.getByRole("status")).toHaveTextContent(/^Zoom 100%$/);
    expect(badge()).not.toBeInTheDocument();
    expect(zooms(invoke)).toEqual([{ level: 1.5 }, { level: 1 }]);
  });

  it("says when the Mac app couldn't zoom", async () => {
    macApp(() => Promise.reject("the window has gone"));
    const posted = posts({ zoom: 1.5 });
    const user = await renderApp();
    const status = await screen.findByRole("status");
    await waitFor(() => expect(status).toHaveTextContent("Couldn't zoom: the window has gone"));
    await user.keyboard("c");
    expect(screen.getByRole("status")).toHaveTextContent("Auto-advance off");
    await act(() => window.crate?.zoom("in"));
    await waitFor(() =>
      expect(screen.getByRole("status")).toHaveTextContent("Couldn't zoom: the window has gone"),
    );
    await waitFor(() => expect(posted).toEqual([{ auto: false }]));
    expect(badge()).not.toBeInTheDocument();
  });

  it.each<[string, Zoom, ZoomStep[], Zoom[], string]>([
    ["⌘= ⌘=", 1, ["in", "in"], [1, 1.25, 1.5], "Zoom 150% · ⌘0 goes back to 100%"],
    ["⌘= ⌘−", 1, ["in", "out"], [1, 1.25, 1], "Zoom 100%"],
    ["⌘= on a saved 150%", 1.5, ["in"], [1.5, 1.75], "Zoom 175% · ⌘0 goes back to 100%"],
  ])(
    "%s while the window is still zooming steps on from the level it reaches",
    async (_keys, saved, steps, levels, said) => {
      const answer = signal();
      const invoke = macApp(async (level) => {
        await answer.promise;
        return level;
      });
      const posted = posts({ zoom: saved });
      await renderApp();
      await waitFor(() => expect(zooms(invoke)).toEqual([{ level: saved }]));
      await act(() => steps.forEach((step) => window.crate?.zoom(step)));
      answer.fire();
      await waitFor(() => expect(posted).toEqual(levels.slice(1).map((zoom) => ({ zoom }))));
      expect(zooms(invoke)).toEqual(levels.map((level) => ({ level })));
      expect(screen.getByRole("status")).toHaveTextContent(said);
    },
  );

  it.each([
    ["⌘−", { key: "-", code: "Minus" }],
    ["⌘=", { key: "=", code: "Equal" }],
    ["⌘0", { key: "0", code: "Digit0" }],
  ])("leaves %s to the Mac app's menu rather than the volume", async (_name, key) => {
    const invoke = macApp();
    await renderApp();
    expect(await fireEvent.keyDown(document.body, { ...key, metaKey: true })).toBe(true);
    expect(within(deck()).getByRole("slider", { name: "Volume" })).toHaveAttribute("aria-valuetext", "100%");
    expect(zooms(invoke)).toEqual([{ level: 1 }]);
  });

  it("lists the Mac app's zoom keys in Help", async () => {
    macApp();
    const user = await renderApp();
    await user.keyboard("{F1}");
    expect(keyFor("Zoom in or out, from 100% to 200%")).toBe("⌘=  ⌘−");
    expect(keyFor("Back to 100%")).toBe("⌘0");
  });

  it("leaves zooming to the browser outside the Mac app", async () => {
    posts({ zoom: 1.5 });
    const user = await renderApp();
    expect(
      await fireEvent.keyDown(document.body, { key: "+", code: "Equal", metaKey: true, shiftKey: true }),
    ).toBe(true);
    expect(badge()).not.toBeInTheDocument();
    await user.keyboard("{F1}");
    expect(keyFor("Zoom in or out with your browser")).toBe("⌘+  ⌘−");
  });
});
