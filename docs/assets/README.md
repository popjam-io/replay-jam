# Public release media

These assets contain only the bundled synthetic demo. They show sessions recorded on the fixture app, together with hand-authored illustrative reports. They contain no customer recordings, private accounts, credentials or live model results.

- `replay-jam-preview.png`: desktop review screenshot, 1440 × 1245. The synthetic-demo banner and saved-report label remain visible. Exact copy of the screenshot approved for release.
- `replay-jam-demo.mp4`: 30-second walkthrough of the same sample, with captions explaining the finding, timestamp, replay and issue copy. The recording ends with the Replay Jam landing page and creator credit. The final frame is held for 4.5 seconds; no analysis is presented as a fresh model run.
- `../../web/public/social-preview.png`: 1200 × 630 social card, composed from a crop of the approved screenshot, the project name, product description and exact creator credit. `social-preview.svg` is its editable, self-contained source.

The source sessions and report provenance live in `../../fixtures/`. `../../web/scripts/demo-clip.mjs` records the walkthrough. `../../web/scripts/social-preview.mjs` builds the social card with the bundled fonts and screenshot. Third-party license notices are preserved in `../../web/public/third-party-notices.txt`.

Approved source checksums (SHA-256):

```text
replay-jam-demo.mp4
0db1c07517c4c56812322fdfa7893d986d89eaaf101e53bd516776c52a5bdc99

replay-jam-preview.png
ce9ed858a9704ddcae29a0d313115f945a5ef2007c4f621f0ff5134e41c22829
```
