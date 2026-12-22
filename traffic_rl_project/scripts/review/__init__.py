"""Cross-agent review pipeline (v0).

The package is intentionally dependency-light and contains only the
mechanical parts of the review workflow: packet building, packet checking,
deterministic number verification, and report validation.  Judgment stays in
the review agents; this package enforces the boundaries around them.
"""
