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
