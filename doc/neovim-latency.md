# Neovim key latency

The daemon uses protocol 3. Rebuild rime-query after updating the plugin.
Neovim still processes keys in order and waits for each reply. The default
key deadline is 1600 ms. Set g:im_key_deadline_ms before loading the plugin
to choose a value between 800 and 2500 ms. This does not change warmup,
deploy or sync deadlines.

When a request fails during Insert mode and the existing preedit still
matches the buffer, the frontend keeps those bytes and uses its normal
literal fallback for the key. It does not resend the request. A lost reply
does not reveal whether the engine has already committed the selection.
The deadline is a recovery limit, not a speed improvement.

## Troubleshooting

Use a writable g:im_log_file. Check the time and request id in the same
session. Clients may reuse ids. The new events contain timings and status,
without input text or candidates.

- Slow key records frontend waits of at least 40 ms after sending. It excludes
  queued editor input and menu rendering.
- Slow engine records at least 35 ms in the key handler, after session lookup.
  Process measures process_key. Context includes fetching commit and input
  plus building the context. CPU is process-wide, in milliseconds.
- A failed request or a broken pipe alone does not identify the slow stage.

Run python3 tests/late_key.py on Linux with Neovim for isolated delayed
reply and timeout checks. No live daemon or user dictionary is required.
