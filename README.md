# Click-spike audio logger

Small Python tool that listens to your **default microphone**, detects **short loud transients** (treated as “clicks”), and **appends a line to a log** each time. Optionally it saves a **short WAV per event** (pre-roll from a ring buffer + post-roll only), so nothing is recorded during silence.

## Requirements

- **Python 3.10+** (tested with the current `sounddevice` / NumPy stack)
- **Microphone** access for the terminal or app you run Python from
- **macOS or Linux** (Windows may work with PortAudio installed; not verified here)

## Install dependencies

From the repository root:

```bash
chmod +x install-deps.sh   # once, if needed
./install-deps.sh
```

This creates `.venv/` and installs packages from `requirements.txt`. The `.venv` directory is gitignored.

**Manual option** (same result):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run

```bash
source .venv/bin/activate
python click_logger.py
```

Stop with **Ctrl+C**.

### Options

| Flag | Meaning |
|------|--------|
| `--out-dir PATH` | Where `events.log` and `click_*.wav` are written (default: `click-logs` under the current working directory). |
| `--no-wav` | Log times and peak dB only; do not write WAV files. |

Examples:

```bash
python click_logger.py --out-dir ./my-run
python click_logger.py --no-wav
```

## macOS microphone permission

The first run usually prompts for **Microphone** access. If capture fails, open **System Settings → Privacy & Security → Microphone** and enable the app you use (Terminal, iTerm2, Cursor, etc.).

## Output

- **`events.log`** in your chosen `--out-dir`: first line is a `#` comment with sample rate and device info; each event is one CSV-style line: `utc_iso,peak_dbfs,wav_path` (path empty if `--no-wav`).
- **`click_*.wav`**: short clips (16-bit mono PCM), unless `--no-wav`.

## Tuning detection

All detection timing is controlled by **constants at the top of `click_logger.py`** (threshold, hysteresis, cooldown, pre/post roll, block size). Adjust those if you get false triggers or miss quiet clicks.
