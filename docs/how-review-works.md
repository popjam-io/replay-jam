# How Replay Jam reviews a recording

We built a replay reviewer inside POPJAM because we wanted to understand where people got stuck. The useful part was a short finding that we could check against the recording. Replay Jam makes that loop available as a standalone tool.

The first example is a failed save. A user edits a form, clicks Save, and receives no visible error when the request fails. The recording contains a click, a failed request and the page that remained afterward. The reviewer can connect those observations and suggest an issue. A person still checks the replay before deciding whether it is a bug.

## From events to evidence

The browser recorder uses rrweb to capture changes to the page. A private collector stores ordered chunks. Duplicate retries are accepted only when their bytes match; conflicting sequence numbers are rejected. After a missing chunk, playback waits for a new full snapshot rather than applying dependent changes to a page it no longer understands.

The review engine builds a timeline of clicks, navigation, requests and pauses. It chooses screenshots around those events and renders them in Chromium. A failed request and the click before it are useful places to look; regular screenshots between actions help show longer waits.

The PydanticAI agent receives the timeline and actual screenshots. Its tools let it inspect more of that same recording. The output includes a journey summary, possible problems, timestamps, evidence references and suggested issue text.

## Checking what the model saw

A plausible paragraph is not proof that the model inspected a screenshot. Rendered frames include random visual markers and selected visible elements. The response has to identify that visual evidence. A failed sight check makes the review fail instead of publishing a confident-looking report.

Findings also have to reference events and frames that exist in the recording. Their timestamps must fall inside the session. These checks constrain the evidence; they do not prove the model's interpretation is correct. A slow operation may be intentional. A masked label may hide context. A clean recording should be allowed to produce no findings.

## What stays under your control

Recordings remain in your installation. Text and inputs are masked by default. AI review sends selected text and screenshots to your configured model provider only when you request it. Provider usage is billed to your API account.

Both the player and renderer treat recordings as untrusted input. Recorded scripts do not run. External assets are blocked by default. The agent cannot navigate your live app, call authenticated product APIs or create issues. The UI copies a proposed issue for you to review.

## What we can measure

The repository includes three synthetic recordings: two planted problems and one clean control. The saved demo reports are hand-authored examples. They let someone try the UI without a model key and are labeled accordingly.

The live evaluation runs the actual renderer and reviewer against pinned recordings, with repeat attempts. It records sight failures, execution failures, detection, clean-control behavior, time and model cost. See the evaluation report for measured results. A small synthetic cohort is a regression check, not an estimate of accuracy on customer sessions.

Replay Jam is deliberately small: one installation, one project, one review queue and a useful path from a finding to its evidence. If it helps you understand a real product problem, that is the story we want to hear.

Built by Doruk at [POPJAM](https://popjam.io). Built with [PydanticAI](https://ai.pydantic.dev) and [rrweb](https://github.com/rrweb-io/rrweb).
