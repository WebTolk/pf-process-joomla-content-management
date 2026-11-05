# Synthetic authoring example

See `examples/site-profile.json`, `request.json`, and `verified-context.json` at the
pack root. These JSON files are internal agent/integration fixtures. The human
entry point is one free-form Markdown document, shown in `examples/site-rules.md`.
The fixtures demonstrate com_content, com_jshopping and com_swjprojects, shared
site rules, section overrides, hybrid REST/browser operations and a conversion
plugin that does not own image resizing. Zero hashes and example resources are
fixtures only. No credentials or real site configuration are included.

The same process accepts an interactive source, a native PF handoff or one scheduled
occurrence. Use actual PF provenance and source bytes for a real run.
