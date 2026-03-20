#!/usr/bin/env python3
"""Claude usage dashboard for Inky wHAT e-ink display.

Reads token usage from OpenClaw session logs and renders progress bars
showing consumption against Claude Max plan limits.

Display: 400x300, black/white/red, mounted upside down (ROTATE_180).
"""

import json
import glob
from datetime import datetime, timezone, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

# === Config ===

# Claude Max 5x plan limits (per 5-hour rolling window)
# The actual limit is complex — Claude uses a cost-based rate limit, not raw token count.
# Output tokens cost ~5x more than input. Cache writes cost ~1.25x input.
# Using cost as the primary metric instead — Max5 is ~$35/5h window equivalent.
MAX_COST = 35.00  # approximate cost limit per 5h window
OUTPUT_LIMIT = 200_000  # rough output token limit
WARN_THRESHOLD = 0.75  # show red at 75%+

# Paths
OPENCLAW_SESSIONS = Path.home() / ".openclaw" / "agents" / "main" / "sessions"
CLAUDE_PROJECTS = Path.home() / ".claude" / "projects"
OUTPUT_PATH = Path.home() / ".openclaw" / "workspace" / "scripts" / "usage-display.png"

# Fonts
try:
    FONT_BOLD = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 22)
    FONT_REGULAR = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 16)
    FONT_SMALL = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 13)
    FONT_TINY = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 11)
except OSError:
    FONT_BOLD = ImageFont.load_default()
    FONT_REGULAR = ImageFont.load_default()
    FONT_SMALL = ImageFont.load_default()
    FONT_TINY = ImageFont.load_default()

# Colours (Inky wHAT palette)
WHITE = 1  # background
BLACK = 0
RED = 2


def get_openclaw_usage(hours: int = 5) -> dict:
    """Get token usage from OpenClaw session logs within the rolling window."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    
    totals = {
        "input": 0,
        "output": 0,
        "cache_read": 0,
        "cache_write": 0,
        "total": 0,
        "cost": 0.0,
        "messages": 0,
    }
    
    for jsonl_path in OPENCLAW_SESSIONS.glob("*.jsonl"):
        try:
            with open(jsonl_path) as f:
                for line in f:
                    try:
                        entry = json.loads(line)
                        ts_str = entry.get("timestamp", "")
                        if not ts_str:
                            continue
                        
                        # Parse timestamp
                        ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                        if ts < cutoff:
                            continue
                        
                        # Parse usage — stored at message.usage in OpenClaw sessions
                        msg = entry.get("message", {})
                        usage = msg.get("usage", {}) if isinstance(msg, dict) else {}
                        if not usage or not isinstance(usage, dict):
                            continue
                        
                        totals["input"] += usage.get("input", 0)
                        totals["output"] += usage.get("output", 0)
                        totals["cache_read"] += usage.get("cacheRead", 0)
                        totals["cache_write"] += usage.get("cacheWrite", 0)
                        totals["total"] += usage.get("totalTokens", 0)
                        cost = usage.get("cost", {})
                        if isinstance(cost, dict):
                            totals["cost"] += cost.get("total", 0)
                        totals["messages"] += 1
                        
                    except (json.JSONDecodeError, ValueError):
                        continue
        except (IOError, PermissionError):
            continue
    
    return totals


def get_claude_cli_usage(hours: int = 5) -> dict:
    """Get token usage from Claude CLI session logs within the rolling window."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    
    totals = {
        "input": 0,
        "output": 0,
        "cache_read": 0,
        "cache_write": 0,
        "total": 0,
        "messages": 0,
    }
    
    for jsonl_path in CLAUDE_PROJECTS.rglob("*.jsonl"):
        try:
            with open(jsonl_path) as f:
                for line in f:
                    try:
                        entry = json.loads(line)
                        ts_str = entry.get("timestamp", "")
                        if not ts_str:
                            continue
                        
                        ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                        if ts < cutoff:
                            continue
                        
                        usage = entry.get("message", {}).get("usage", {})
                        if not usage:
                            continue
                        
                        totals["input"] += usage.get("input_tokens", 0)
                        totals["output"] += usage.get("output_tokens", 0)
                        totals["cache_read"] += usage.get("cache_read_input_tokens", 0)
                        totals["cache_write"] += usage.get("cache_creation_input_tokens", 0)
                        totals["total"] += (
                            usage.get("input_tokens", 0) +
                            usage.get("output_tokens", 0) +
                            usage.get("cache_read_input_tokens", 0) +
                            usage.get("cache_creation_input_tokens", 0)
                        )
                        totals["messages"] += 1
                        
                    except (json.JSONDecodeError, ValueError):
                        continue
        except (IOError, PermissionError):
            continue
    
    return totals


def get_daily_usage() -> dict:
    """Get today's total usage across both sources."""
    today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    hours_since_midnight = (datetime.now(timezone.utc) - today_start).total_seconds() / 3600
    
    # Use 24h window for daily stats
    oc = get_openclaw_usage(hours=max(1, int(hours_since_midnight) + 1))
    cli = get_claude_cli_usage(hours=max(1, int(hours_since_midnight) + 1))
    
    return {
        "input": oc["input"] + cli["input"],
        "output": oc["output"] + cli["output"],
        "cache_read": oc["cache_read"] + cli["cache_read"],
        "cache_write": oc["cache_write"] + cli["cache_write"],
        "total": oc["total"] + cli["total"],
        "cost": oc.get("cost", 0),
        "messages": oc["messages"] + cli["messages"],
    }


def draw_progress_bar(draw: ImageDraw.Draw, x: int, y: int, width: int, height: int,
                       progress: float, label: str, value_text: str, colour=BLACK):
    """Draw a progress bar with label and value."""
    # Label
    draw.text((x, y - 16), label, fill=BLACK, font=FONT_SMALL)
    # Value on right
    bbox = draw.textbbox((0, 0), value_text, font=FONT_SMALL)
    text_w = bbox[2] - bbox[0]
    draw.text((x + width - text_w, y - 16), value_text, fill=BLACK, font=FONT_SMALL)
    
    # Bar outline
    draw.rectangle([x, y, x + width, y + height], outline=BLACK, width=1)
    
    # Fill
    fill_width = int(width * min(progress, 1.0))
    if fill_width > 0:
        fill_colour = RED if progress >= WARN_THRESHOLD else BLACK
        draw.rectangle([x + 1, y + 1, x + fill_width - 1, y + height - 1], fill=fill_colour)


def format_tokens(n: int) -> str:
    """Format token count for display."""
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    elif n >= 1_000:
        return f"{n / 1_000:.1f}k"
    return str(n)


def render_display():
    """Render the usage dashboard to an image."""
    # 400x300, palette mode (P) for Inky
    img = Image.new("P", (400, 300), WHITE)
    
    # Set palette: 0=black, 1=white, 2=red
    palette = [0] * 768
    palette[0:3] = [0, 0, 0]        # 0 = black
    palette[3:6] = [255, 255, 255]   # 1 = white
    palette[6:9] = [255, 0, 0]       # 2 = red
    img.putpalette(palette)
    
    draw = ImageDraw.Draw(img)
    
    # Get usage data
    rolling = get_openclaw_usage(hours=5)
    cli_rolling = get_claude_cli_usage(hours=5)
    daily = get_daily_usage()
    
    # Combine rolling window
    rolling_total = rolling["total"] + cli_rolling["total"]
    rolling_output = rolling["output"] + cli_rolling["output"]
    rolling_msgs = rolling["messages"] + cli_rolling["messages"]
    
    now = datetime.now(timezone(timedelta(hours=0)))  # UTC
    dublin = datetime.now(timezone(timedelta(hours=0)))  # will show UTC
    
    # Try to get Dublin time
    try:
        from zoneinfo import ZoneInfo
        dublin = datetime.now(ZoneInfo("Europe/Dublin"))
    except ImportError:
        pass
    
    # === Header ===
    draw.text((10, 8), "🪈 Claude Usage", fill=BLACK, font=FONT_BOLD)
    time_str = dublin.strftime("%H:%M")
    bbox = draw.textbbox((0, 0), time_str, font=FONT_REGULAR)
    draw.text((390 - (bbox[2] - bbox[0]), 10), time_str, fill=BLACK, font=FONT_REGULAR)
    
    # Divider
    draw.line([(10, 36), (390, 36)], fill=BLACK, width=1)
    
    # === 5-Hour Rolling Window ===
    draw.text((10, 42), "5-HOUR WINDOW", fill=BLACK, font=FONT_SMALL)
    draw.text((10, 56), f"Max5 plan  •  {rolling_msgs} messages", fill=BLACK, font=FONT_TINY)
    
    # Cost bar — most accurate metric for Max plan limits
    rolling_cost = rolling.get("cost", 0)
    cost_pct = rolling_cost / MAX_COST if MAX_COST else 0
    draw_progress_bar(
        draw, 10, 86, 380, 20, cost_pct,
        "Cost (5h window)",
        f"${rolling_cost:.2f} / ${MAX_COST:.0f}"
    )
    
    # Output tokens bar
    output_pct = rolling_output / OUTPUT_LIMIT if OUTPUT_LIMIT else 0
    draw_progress_bar(
        draw, 10, 126, 380, 20, output_pct,
        "Output Tokens",
        f"{format_tokens(rolling_output)} / {format_tokens(OUTPUT_LIMIT)}"
    )
    
    # === Daily Stats ===
    draw.line([(10, 160), (390, 160)], fill=BLACK, width=1)
    draw.text((10, 166), "TODAY", fill=BLACK, font=FONT_SMALL)
    
    # Stats grid
    y_stats = 186
    col1_x = 10
    col2_x = 200
    
    draw.text((col1_x, y_stats), "Input:", fill=BLACK, font=FONT_SMALL)
    draw.text((col1_x + 70, y_stats), format_tokens(daily["input"]), fill=BLACK, font=FONT_SMALL)
    
    draw.text((col2_x, y_stats), "Output:", fill=BLACK, font=FONT_SMALL)
    draw.text((col2_x + 70, y_stats), format_tokens(daily["output"]), fill=BLACK, font=FONT_SMALL)
    
    y_stats += 20
    draw.text((col1_x, y_stats), "Cache R:", fill=BLACK, font=FONT_SMALL)
    draw.text((col1_x + 70, y_stats), format_tokens(daily["cache_read"]), fill=BLACK, font=FONT_SMALL)
    
    draw.text((col2_x, y_stats), "Cache W:", fill=BLACK, font=FONT_SMALL)
    draw.text((col2_x + 70, y_stats), format_tokens(daily["cache_write"]), fill=BLACK, font=FONT_SMALL)
    
    y_stats += 20
    draw.text((col1_x, y_stats), "Messages:", fill=BLACK, font=FONT_SMALL)
    draw.text((col1_x + 70, y_stats), str(daily["messages"]), fill=BLACK, font=FONT_SMALL)
    
    if daily["cost"] > 0:
        draw.text((col2_x, y_stats), "Cost:", fill=BLACK, font=FONT_SMALL)
        draw.text((col2_x + 70, y_stats), f"${daily['cost']:.2f}", fill=BLACK, font=FONT_SMALL)
    
    # === Cron Status ===
    draw.line([(10, 250), (390, 250)], fill=BLACK, width=1)
    draw.text((10, 256), "TECH ORACLE", fill=BLACK, font=FONT_SMALL)
    
    # Show next evolution run time
    status_text = f"Next evolve: {dublin.strftime('%H:%M')} • 12 sources • 319 stories"
    draw.text((10, 274), status_text, fill=BLACK, font=FONT_TINY)
    
    # Rotate 180° for upside-down mount
    img = img.rotate(180)
    
    return img


def main():
    img = render_display()
    img.save(str(OUTPUT_PATH))
    print(f"Saved to {OUTPUT_PATH}")
    
    # Display on Inky if available
    try:
        import subprocess
        result = subprocess.run(
            ["inkycli", "image", str(OUTPUT_PATH)],
            capture_output=True, text=True, timeout=30
        )
        if result.returncode == 0:
            print("Displayed on Inky!")
        else:
            print(f"inkycli error: {result.stderr}")
    except FileNotFoundError:
        print("inkycli not found — image saved but not displayed")
    except subprocess.TimeoutExpired:
        print("inkycli timed out")


if __name__ == "__main__":
    main()
