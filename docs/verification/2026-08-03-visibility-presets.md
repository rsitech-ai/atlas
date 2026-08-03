# Native Visibility Presets — 2026-08-03

## Verdict

The native app now provides persisted Analyst, Advanced, and Engineering visibility presets over
the workspaces that are actually installed. This slice is repo-ready and visually observed in the
debug app. Criterion 2 remains `not_proven`: the complete Engineering Studio module set and exact
release-artifact interaction/accessibility evidence do not yet exist.

## Behavior

- Analyst shows Command Center, Evidence, Research, and Comparison.
- Advanced adds the installed Chunks execution-detail workspace.
- Engineering exposes all currently installed workspaces without inventing unavailable Studio
  destinations.
- An invalid persisted value fails closed to Analyst.
- A preset change preserves a visible destination and returns a now-hidden selection to Command
  Center.
- An explicit `Inspect chunks` action from Analyst promotes to the minimum Advanced preset before
  opening Chunks, so the detail view cannot become disconnected from a hidden sidebar row.
- The selector uses stable accessibility identifier `navigation.visibility_preset` and exposes a
  concise scope value. The selected preset is persisted through `AppStorage` and shared across app
  windows.

## Evidence

Test-first development recorded a missing-type compile failure before implementation. The focused
four-test suite then passed, followed by the complete native gate:

```text
swift test --package-path apps/macos
  82 tests in 20 suites passed

swift build --package-path apps/macos --product RSIAtlas
  passed

git diff --check
  passed
```

A fresh compact debug launch against an authenticated external UDS showed the Analyst selector at
the top of the native sidebar with exactly the four Analyst workspaces and no clipping at the
860×600 content size. No synthetic UI click was claimed: macOS Accessibility permission for the UI
control service remains an explicit user action.

## Remaining boundary

- Implement the normative Engineering Studio destinations and preset-specific detail surfaces.
- Exercise all three selector choices through the literal native accessibility tree, including
  keyboard-only operation, VoiceOver value/announcement, multi-window synchronization, and relaunch
  persistence.
- Repeat the preset matrix against the exact signed distribution artifact before promoting
  criterion 2.
