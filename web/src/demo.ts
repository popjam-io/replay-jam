import manifest from "../../fixtures/manifest.json";
import type { Config, Finding, FixtureManifest, SessionDetail } from "./types";

const fixtures = manifest as unknown as FixtureManifest;
export const demoSessions = fixtures.sessions.map((item) => item.session);
const verdicts = new Map<string, Finding["human_verdict"]>();
const viewed = new Set<string>();
export const demo = {
  config: (): Config => ({
    project: {
      id: "demo",
      name: "The sample shop",
      capture_key: "demo-no-recording",
      allowed_origins: [],
    },
    model: "Saved illustrative report",
    model_configured: false,
    retention_days: 14,
    daily_review_limit: 10,
    public_url: "https://replay.popjam.io",
    demo_mode: true,
  }),
  sessions: () =>
    demoSessions.map((session) => ({
      ...session,
      viewed: viewed.has(session.id),
    })),
  detail: (id: string): SessionDetail => {
    const entry = fixtures.sessions.find((item) => item.session.id === id);
    if (!entry) throw new Error("This sample session does not exist.");
    return {
      ...entry.session,
      ...entry.detail,
      viewed: viewed.has(id),
      findings: entry.detail.findings.map((f) => ({
        ...f,
        human_verdict: verdicts.get(f.id) ?? null,
      })),
    };
  },
  events: (id: string) => {
    const entry = fixtures.sessions.find((item) => item.session.id === id);
    if (!entry) throw new Error("This sample session does not exist.");
    return entry.events;
  },
  findings: () =>
    fixtures.sessions.flatMap((item) =>
      item.detail.findings.map((f) => ({
        ...f,
        human_verdict: verdicts.get(f.id) ?? null,
      })),
    ),
  feedback: (id: string, value: Finding["human_verdict"]) => {
    verdicts.set(id, value);
  },
  viewed: (id: string, value: boolean) => {
    if (value) viewed.add(id);
    else viewed.delete(id);
  },
  reset: () => {
    verdicts.clear();
    viewed.clear();
  },
};
