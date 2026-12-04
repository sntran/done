# dOne development

- Work directly on `main`. Do not create feature branches or isolated worktrees
  unless the user explicitly requests them. Delegated agents share the checkout;
  assign separate files and integrate their work on `main`.
- Use official Bellard QuickJS. QuickJS-ng is retired and must not be used as a
  fallback or described as an official QuickJS build. V8 remains a later backend.
- Keep source changes in tracked patches and adapters. Generated upstream trees
  are derived from checksum-verified archives; do not modify Cargo's registry.
- Keep generated sources, toolchains and logs under `build/`, Cargo outputs under
  `target/`, and verified deliverables under `dist/`.
- Commit coherent changes as they pass their relevant checks. Run
  `git diff --cached --check` before committing and preserve unrelated edits.
- Verify the actual runtime and its artifact hash. An engine probe, successful
  link, or server startup does not establish full Deno or cross-platform support.
  Keep engine assertions enabled and report unsupported behavior honestly.
