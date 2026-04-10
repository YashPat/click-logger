# Click-spike audio logger

Small Python tool that listens to your **default microphone**, detects **short loud transients** (treated as “clicks”), and **appends a line to a log** each time. Optionally it saves a **WAV per event** (default ~10 s: 5 s pre-roll from a ring buffer + 5 s post-roll after a trigger), so nothing is recorded during silence.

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
| `--pre-ms N` | Pre-roll duration in milliseconds (default: 5000). |
| `--post-ms N` | Post-roll duration in milliseconds (default: 5000). |

Examples:

```bash
python click_logger.py --out-dir ./my-run
python click_logger.py --no-wav
python click_logger.py --pre-ms 2000 --post-ms 3000
```

## macOS microphone permission

The first run usually prompts for **Microphone** access. If capture fails, open **System Settings → Privacy & Security → Microphone** and enable the app you use (Terminal, iTerm2, Cursor, etc.).

## Output

- **`events.log`** in your chosen `--out-dir`: each run that logs at least one event starts with a `#` comment line (sample rate, device index/name, and `started` as local time-of-day with offset, no calendar date), then a CSV header row `time_utc,peak_dbfs,wav_path`, then one CSV row per event. `time_utc` uses the same time-of-day style (e.g. `02:49:04.127712+05:30`, no year/month/day). `wav_path` is the WAV filename only (in `--out-dir`), or empty if `--no-wav`.
- **`click_*.wav`**: mono 16-bit PCM clips whose length depends on `--pre-ms` and `--post-ms` (defaults sum to ~10 s at typical sample rates). The ring/post stitch can overlap samples at long windows; tune or edit the script if you need strict non-overlapping alignment.

## Publish to GitHub (CLI only)

You can create the remote repository and push **without opening github.com in a browser** for the repo-creation step, using [GitHub CLI](https://cli.github.com/) (`gh`).

1. **Install** (macOS): `brew install gh` (already done if you use this machine’s Homebrew setup).

2. **Log in once** (interactive — picks HTTPS or SSH and stores credentials):

   ```bash
   gh auth login
   ```

3. **Create the repo and push** from this project root:

   ```bash
   chmod +x create-github-remote.sh   # once, if needed
   ./create-github-remote.sh              # public repo named click-logger
   ./create-github-remote.sh my-name private   # private repo named my-name
   ```

   Equivalent one-liner after `gh auth login`:

   ```bash
   gh repo create click-logger --public --source=. --remote=origin --push
   ```

   Use `--private` instead of `--public` for a private repo.

**Headless / CI:** set a `GH_TOKEN` (or `GITHUB_TOKEN`) with `repo` scope and pipe it to `gh auth login --with-token`, or call the [GitHub REST API](https://docs.github.com/en/rest/repos/repos?apiVersion=2022-11-28#create-a-repository-for-the-authenticated-user) with `curl` and a personal access token.

## Tuning detection

All detection timing is controlled by **constants at the top of `click_logger.py`** (threshold, hysteresis, cooldown, pre/post roll, block size). Adjust those if you get false triggers or miss quiet clicks.
