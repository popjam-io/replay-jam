# Replay Jam launch kit

Working launch copy. Publish after the public repository, demo and quickstart have been verified. No social posts or community submissions have been sent.

## Positioning

**Replay Jam** is open source session replay with an AI reviewer.

**Find where people get stuck. Replay the evidence.**

The audience is founders and product engineers who want a small tool they can run themselves. Lead with the finding-to-replay loop. Keep the creator credit visible: **Built by Doruk at POPJAM**.

## Founder post

We built an agent to review our own session replays at POPJAM. We liked using it enough to turn it into an open source tool.

Today we're releasing it as Replay Jam.

It records browser sessions, looks for possible bugs and confusing flows, and links each finding to a moment you can replay. Check what happened, then copy an issue to file yourself.

The demo shows a failed save that never displays an error. Click the finding and watch that moment. It uses synthetic recordings and saved example reports, so you can try the review loop without signing up or adding a model key.

To use it with your own app, run the Docker setup and add the recorder snippet. Playback works without a model key. Live review uses PydanticAI and your own Google API key.

Demo: https://replay.popjam.io
Code: https://github.com/popjam-io/replay-jam

Tell me where setup gets in the way, or what the reviewer missed.

Built by Doruk at POPJAM

## Short post

We built Replay Jam at POPJAM to review session recordings. Now it's open source.

It flags possible bugs with timestamps you can check in the replay.

Try the synthetic demo, with saved example reports: https://replay.popjam.io

Built by Doruk at POPJAM

## Show HN

Title: **Show HN: Replay Jam, open-source session replay with an AI reviewer**

Submission URL: https://replay.popjam.io

Opening comment:

Hi HN, I'm Doruk, founder of POPJAM. We built a session replay reviewer for our own product and extracted it into Replay Jam.

It combines an rrweb recorder, a sandboxed player and a PydanticAI agent. The agent reviews a timeline and rendered screenshots, then returns possible problems with timestamps and evidence. Clicking a finding takes you to the relevant moment. Copy issue gives you text to review and file yourself.

The public demo uses synthetic recordings and hand-authored saved example reports, labeled in the UI. It needs no account or model key. Self-hosting uses Docker Compose, SQLite and a private data volume. For live AI review, add your own Google API key. Model usage is charged by the provider.

We check visual markers and evidence references before accepting a report, but the model can still miss a problem or misread intentional behavior. The evaluation uses a small synthetic cohort, so we don't claim a customer-session accuracy rate.

Source: https://github.com/popjam-io/replay-jam
How the reviewer works: https://github.com/popjam-io/replay-jam/blob/main/docs/how-review-works.md

I'd appreciate feedback on the first setup and whether the evidence is useful enough to decide what to investigate.

Built by Doruk at POPJAM

## Demo clip

The prepared [30-second clip](assets/replay-jam-demo.mp4) uses the synthetic failed-save recording. Its saved-example label remains visible. It shows the real UI at normal speed, with a final-frame hold, and does not present a saved report as a live model response. Source and provenance: [release media](assets/README.md).

1. Open Problems and select the silent failed save.
2. Show the finding beside its replay.
3. Click the finding's timestamp and play through the failed save.
4. Copy the suggested issue.
5. End on Replay Jam, `replay.popjam.io`, and **Built by Doruk at POPJAM**.

For future recordings, aim for about 30 seconds and use captions that describe the actions. Keep the synthetic-session and saved-report labels visible throughout the review.

## Rollout

Start with Doruk's founder post and the clip. Put the demo link in the post and the repository link beside it. Publish the engineering article as a companion for people interested in PydanticAI and replay internals.

Submit Show HN when Doruk can stay available to answer technical questions. Follow the [Show HN guidelines](https://news.ycombinator.com/showhn.html): offer something people can try, describe personal work, and do not coordinate votes or comments. Share in relevant developer communities only where project posts are welcome.

Use the first week to fix reported installation problems and publish a short follow-up with actual examples. Avoid promising a viral outcome, asking for empty engagement, or presenting stars as usage.

## Measure the useful outcomes

| Question | Evidence |
| --- | --- |
| Do people try it? | Aggregate hosting traffic where available and voluntary feedback, without recording demo visitors. |
| Can developers install it? | Setup issues, reproducible reports and voluntary successful-install reports. No automatic phone-home telemetry. |
| Is the project useful? | Concrete problems found, repeat use reported voluntarily, fixes and contributions. |
| Does attribution work? | POPJAM visits through tagged credit links and relevant inbound conversations. |

Record the starting GitHub traffic and star count at publication, then compare at 24 hours and seven days. Use aggregate traffic only. No recurring monitoring or messages are scheduled by this document.
