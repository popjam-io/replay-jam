# Chromium sandbox profile

`seccomp.json` is derived from the [Moby default seccomp profile at 9ee3204f0d0cfa19ca2c6a7b0fcf5a2b353954ae](https://raw.githubusercontent.com/moby/profiles/9ee3204f0d0cfa19ca2c6a7b0fcf5a2b353954ae/seccomp/default.json), licensed Apache-2.0. The only change is the first syscall group: allow `clone`, `setns` and `unshare` so Chromium can create its user namespace sandbox, following [Playwright Docker guidance](https://playwright.dev/docs/docker). The default deny rule and other syscall conditions remain intact.

Upstream file SHA-256: `3320527d4568265ac97a077609b1bfd4cfd0d789eeb9239b7e094b1526675406`.

Chromium runs as an unprivileged user. No privileged mode, SYS_ADMIN capability or host IPC is needed. The older profile linked in Playwright documentation omits newer runtime syscalls and failed container startup on the verified Docker29 runtime, so this release uses the current Moby base.
