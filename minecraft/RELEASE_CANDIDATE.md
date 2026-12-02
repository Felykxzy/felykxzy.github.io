# Zexora 2.0.0 RC1

Development branch: `torchlight-dev`. The stable `launcher` release and main branch are not modified.

- Windows / macOS / Linux: unit tests and packaged Qt smoke tests must pass before a prerelease is published.
- Preview app data is separate from stable data; import a copy of a modpack for testing. Windows Preview uses a separate installer ID and folder.
- Release assets retain the established filenames for updater compatibility. SHA256SUMS.txt is generated from the packaged binaries.
- Live Minecraft tests are separate from packaging: Vanilla, Fabric, Quilt, Forge and NeoForge, import/export, catalog and a catalog pack launch.
- This is an RC, not a claim of perfect compatibility. Actual gameplay on the three OSes, real large modpacks, Microsoft authentication and independent review remain required before stable release.
- Do not merge into main until the owner approves. Before promoting, set the final version, review migration and confirm all release criteria.
