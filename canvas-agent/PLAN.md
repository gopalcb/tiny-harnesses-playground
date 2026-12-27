# Tiny Harness implementation plan

1. Remove the phrase router. Read available motions and durations from the shipped asset manifest. Send the model the question, history, current HTML and CSS, renderer defaults, stage size, measured robot state and motion preference. Let it select replies, gestures, reset, replacement code or a CSS change.
2. Keep one bounded tool run per question. Validate each draft and send a one-use probe to the requesting page. Reserve headless measurement for offline clients. Measure the sandboxed draft there, including animation samples and runtime errors. Return the measurements to the same model run. Allow corrections and publish only a passing revision.
3. Persist accepted query/answer pairs, motions, editable source and verification notes in local SQLite. Partition by browser and execution context. Recheck exact matches before replay. Use paraphrases as examples for fresh generation. Give the user a separate control to forget saved answers.
4. Render a line figure by default. Keep the robot as an alternate character, share pose geometry, and repeat open-ended activities in one direction. Handle stop commands locally, including during a pending model turn.
5. Stream model, tool, validation and reflection events into the turn’s Details panel. Show each test on stage before starting the accepted simulation.
6. Test routing with a fake provider, exercise browser-only faults, delayed feedback, cancellation, cache isolation and replay, and verify a real local-model animation through the portfolio proxy on port 4200.
