# Claude Usage Display

E-ink dashboard for monitoring Claude API usage on a Raspberry Pi with a Pimoroni Inky wHAT display.

Shows real-time progress bars for your Claude Max plan limits, daily stats, and project status.

## What It Shows

- **5-hour rolling window** — cost and output token progress bars against Max plan limits
- **Daily stats** — input/output tokens, cache usage, message count, cost
- **Project status** — Tech Oracle pipeline info

Progress bars turn red when usage exceeds 75% of the limit.

## How It Works

Reads token usage data from:
- **OpenClaw session logs** (`~/.openclaw/agents/main/sessions/*.jsonl`) — usage tracked per message with cost breakdowns
- **Claude CLI session logs** (`~/.claude/projects/**/*.jsonl`) — token counts from direct CLI usage

Renders a 400×300 image using Pillow, optimised for the Inky wHAT's 3-colour palette (black, white, red), and displays it via `inkycli`.

## Requirements

- Python 3.12+
- Pillow
- Pimoroni Inky wHAT (400×300, 3-colour)
- [inkycli](https://github.com/conorluddy/inkycli) for display output
- DejaVu Sans fonts (`/usr/share/fonts/truetype/dejavu/`)

## Usage

```bash
# Run with the Inky venv (has Pillow + inky deps)
source ~/inky-env/bin/activate
python usage_display.py
```

This generates the dashboard image and pushes it to the e-ink display.

## Display

The display is mounted upside down, so the image is pre-rotated 180° before output.

## Configuration

Edit the constants at the top of `usage_display.py`:

- `MAX_COST` — cost limit for the 5-hour window (default: $35 for Max5)
- `OUTPUT_LIMIT` — output token limit (default: 200k)
- `WARN_THRESHOLD` — percentage at which bars turn red (default: 0.75)

## License

MIT
