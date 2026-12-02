# Zexora 2.0.0 RC2

Branch: `torchlight-dev`. Stable release and main are unchanged.

## RC2
- Tolerant Fabric metadata reading for literal control characters in JSON strings; malformed structure still rejected.
- Java detection, version test and Mojang runtime download from Settings; explicit JVM minimum validation.
- Microsoft session refresh preserves refresh tokens; credentials are stored in an available trusted OS credential store, otherwise kept only for the session.
- Cooperative cancellation of Minecraft/Java preparation. Restarting reuses completed verified files; partial-byte resume and full pause are not implemented.
- World restore through the Worlds tab preserves the previous saves directory in backups.
- Undo recorded RC2 mod replacements when the installed files and metadata still match; newer files are kept separately. Earlier backups remain manual.
- Update links use the selected release channel. Windows installer start failures no longer force launcher exit.

## Release checks
Windows, macOS, Linux automated tests and packaged Qt smoke tests gate prerelease publication. Live Minecraft checks run separately. RC1 passed all three packaged builds and 11/12 live checks. RC2 results must be checked for this commit; do not treat RC1 results as RC2 verification.

Before stable release: verify actual Microsoft login and OS vaults, launch real modpacks, test old game versions, validate update/rollback and review with the owner. No claim of universal mod compatibility or full dependency resolution.
