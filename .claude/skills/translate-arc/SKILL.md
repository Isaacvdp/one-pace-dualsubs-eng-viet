---
name: translate-arc
description: Translate a One Pace arc's English subtitles to Vietnamese and build the dual subs, using as little usage as possible. Use when the user asks to do a new arc or episodes, e.g. "/translate-arc Wano 1-30" or "/translate-arc Onigashima 30-45 D:\Videos\Onigashima".
---

# Translate an arc (low-usage procedure)

Arguments: arc name as in the video file names (e.g. `Wano`, `Onigashima`), an episode range, and the video folder if the videos are on this machine.

Work from the project folder. Keep your own context small: never read whole .en.txt/.vi.txt files or crop sheets you don't need.

## 0. Where does the English come from?

Check one video in the folder: `python dualsub.py transcribe` is only for videos **with the English burned into the picture and no subtitles anywhere** (no subtitle track, and One Pace's subtitle repo doesn't have the episodes; e.g. the Onigashima release by HatSubs). For normal One Pace videos skip to step 1.

### Burned-in videos: read the English off the video (cheap)

a. `python dualsub.py transcribe <range> --arc <Arc> --video-dir "<folder>"` — about 2 minutes per episode, no Claude usage. If it says packages are missing: `python -m pip install -r requirements.txt`. Episodes already transcribed are left as is.

b. For each episode it lists the lines whose reading looks doubtful in `english/<Arc>/check/NN.txt` (`N|text`) with numbered pictures `NN.png`, `NN-2.png`, ... Common letter mix-ups are already repaired automatically.

c. First mark the songs yourself, cheaply, from text only: print the line times and text (`grep "^Dialogue" work/<Arc>/NN.en.ass | cut -d, -f2,10- | nl`, first ~40 and last ~40 lines) and set `N|-` in the .txt for every opening/ending lyric and credit line (they come in a block in the first ~90 seconds and the last ~2 minutes; add rows for lyric lines that aren't listed). The user doesn't want songs, signs or captions translated.

d. Then have ONE Sonnet helper per episode (`model: "sonnet"`) correct the remaining rows from the pictures: give it the folder, the row range to check, the rule "write exactly the on-screen text, \N between two lines, `N|-` for crops with no spoken subtitle; leave `N|-` rows alone", the usual mix-ups (t read as f } * {, s/y read as g, apostrophe read as l or 1, missing first letter), and tell it to write the whole .txt once and reply in ≤5 lines. Don't read the pictures yourself: images are the expensive part.

e. `python dualsub.py transcribe <range> --arc <Arc> --apply` writes the corrections into `work/<Arc>/NN.en.ass` (kept in git).

## 1. Export

`python dualsub.py export <range> --arc <Arc>`. For normal One Pace videos on this machine add `--video-dir "<folder>"` so the English comes from the videos themselves (the repo's wording can differ from a release). Note the line count per episode from the output.

## 2. Translate with helpers

Spawn them in ONE message, all with `model: "sonnet"`, about 3 episodes (~1,000 lines) each. Batching keeps overhead down: every helper pays to read the glossary and system prompt. Use this prompt, filling in PROJECT, ARC and EPISODES:

> Translate One Pace English subtitles to natural, spoken Vietnamese (viewer hears Japanese audio). Folder: PROJECT. Read glossary.md once and follow its terms and pronoun rules. For each episode NN in EPISODES: read `work\ARC\NN.en.txt` once, then write `work\ARC\NN.vi.txt` with the Write tool: same line numbers, format `N|text`, one line per input line, no `|` inside text, keep `--`, `...` and the honorifics. Write each file once; do not read it back, do not run any commands. Reply with at most 8 lines: only new recurring terms as `English = Vietnamese`, or "done".

PROJECT is the full path of this project folder on this machine.

## 3. Validate

One command: `python dualsub.py build <range> --arc <Arc>`. Any `!` line means missing lines: send only those line numbers back to that helper (SendMessage), don't redo the episode.

## 4. Consistency pass

Collect the new terms from the helpers' replies. Where two helpers, or a helper and earlier episodes of the arc, translated the same term differently (grep `work\<Arc>\*.vi.txt`), pick the one already used, fix it with a single regex script, and add it to glossary.md under a section for this arc.

Spot-check 10-20 lines with a script if needed; don't read whole translated files.

## 5. Videos

If the videos are on this machine: `python dualsub.py mux <range> --video-dir "<folder>"`. They go into `<folder>\dual\` with a playlist and a "Continue <Arc>.bat".

## Lines without Vietnamese
Combining matches lines worded differently in the user's video by timing, and prints how many. A few English-only lines per episode (sound effects, captions, songs) are fine and wanted. If many lines show "! N lines have no Vietnamese", ask the user before re-translating anything.
