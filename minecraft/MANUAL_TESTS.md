# Manual acceptance — Windows and macOS

Run on actual desktop hardware with a disposable test instance and an authorized Microsoft account. GitHub hosted smoke tests are not a substitute.

| Check | Windows | macOS |
|---|---|---|
| Fresh installation and first launch | Pending | Pending |
| Upgrade existing stable launcher, verify worlds and mods | Pending | Pending |
| Microsoft login, restart, refresh and logout | Pending | Pending |
| Vanilla, Fabric, Quilt, Forge, NeoForge launch to menu and enter a world | Pending | Pending |
| Cancel game preparation and Forge installer; retry | Pending | Pending |
| Restore worlds and mod updates; verify untouched original data | Pending | Pending |
| Components, lock/filter, groups, notes, icons, screenshots and datapacks | Pending | Pending |
| Tampered installer rejected; network failure handled | Pending | Pending |

Record OS/version, release commit, outcome and redacted logs. Do not share tokens or raw Java crash logs.

## 2.0.2 — additional acceptance cases (pending)

- [ ] Duplicate mod IDs: preview resolution, decline, confirm, re-enable.
- [ ] Modrinth/CurseForge: import with baseline, modify config, preserve worlds; update in place; verify backup and refusal on overlap.
- [ ] FTB: public client manifest, checksum mismatch, server-only and optional exclusion.
- [ ] ATLauncher: supported direct/CDN files, configuration archives, reject unsupported/custom install steps.
- [ ] Technic Solder: verified archives and standard loader profile; reject legacy custom JAR and unverified URLs.
- [ ] Cancel external install and check no partial instance appears.

## 2.0.3 — Stability Update (pending manual verification)

- [ ] Cancel a multi-mod update partway through; completed changes remain, pending changes can retry.
- [ ] Cancel missing dependency repair; no partial mod transactions.
- [ ] Corrupt cached file with correct length but incorrect digest; verify replacement.
- [ ] Diagnose an immediate Java process failure without showing credentials.
- [ ] Review Qt and Minecraft screenshot artifacts on a phone.
- [ ] Verify main menu, a real singleplayer world, and authorized Microsoft login separately.

## 2.1.0 — Modpack Update (pending)

- [ ] Choose an older and newer public version in each supported catalog; ensure exact version is installed and unavailable versions fail without substitution.
- [ ] Inspect update preview, cancel, then choose a newer version; confirm backup and protected worlds.
- [ ] Import a closed Prism/MultiMC instance directory; verify source unchanged and worlds/mods copied; reject links and unsupported components.
- [ ] Verify server-only and conditional dependencies do not appear as unconditional missing client mods.

## 2.1.1 — Font Fix

- [ ] Review RU/UK/EN screenshot artifacts visually, including menu, headings and console.
- [ ] Verify installed Windows, macOS and Linux UI fonts. Emoji coverage depends on the platform.
