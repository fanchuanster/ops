# rednote

Notes for the 小红书 (RedNote) channel that points readers to the tax
service. Video goes through the shared editing engine in `others/media`.
Image notes are composed here from text cards and photos. Every note is
checked against the site's limits and the content rules, approved by the
owner, and then published on `creator.xiaohongshu.com`: at once by
default, or with 定时发布 for a given time.

The `rednote` and `rednote-style` skills in `skills/` say how Claude uses
this. This file is for setting it up and for what bites.

## Files

| File | What |
|---|---|
| `rednote` | the launcher: `process`, `render` and `box` go to the engine's container, the rest to `rednote.py` |
| `rednote.py` | the CLI |
| `notes.py` | composing image notes, checks, approval, scheduling |
| `rules.py` | pure rules: lengths, content, Toronto↔Beijing time, the approval digest |
| `limits.py` | the creator site's limits, in one table |
| `outlet.py`, `edit.py` | the 小红书 profile for the engine, and the container's entry |
| `creator.mjs` | the browser driver for the creator site |

## Setup

Needs Python 3.12+, Node 22+ (for its built-in WebSocket), Google Chrome,
and Docker for video notes.

```sh
cd others/rednote
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -e ../media
.venv/bin/python -m pytest -q
ln -s "$PWD/rednote" ~/.local/bin/rednote
ln -s "$PWD/skills/rednote" "$PWD/skills/rednote-style" ~/.claude/skills/
mkdir -p ~/Movies/Rednote/inbox ~/Movies/Rednote/ready
```

Video notes also need the engine's Whisper models and its container image;
see `others/media/README.md`.

Sign in once: run any `rednote publish … --dry-run`, or start Chrome with
`--user-data-dir=$HOME/.cache/claude-chrome-rednote
--remote-debugging-port=9335`, and scan the QR code on
`creator.xiaohongshu.com` with the 小红书 app. The session lives in that
profile. Leave the window open or closed; the driver reuses it or starts it.

## Workflow

```
video:  inbox/ ─process─▶ ready/<slug>/video.mp4 ─(fix captions, render)─┐
images: ready/<slug>/note.json ─compose─▶ slides/01.png…                  ├─▶ check ─▶ owner looks ─▶ approve --yes ─▶ publish [--at] ─▶ scheduled/<slug>/
                                                                          ┘
```

`approve` stores a digest of the title, body, topics and media. `publish`
recomputes it, so anything changed after approval needs approving again.

`publish` checks everything before it opens the browser: approval, the
window when there is a time, the limits and the content rules. Then
`creator.mjs` uploads, fills the form, sets 定时发布 on with the Beijing time
or off when there is none, submits, and looks for the note in 笔记管理 at
that time (or, publishing now, within a few minutes of the submit). Only then does the folder move to
`scheduled/`.

## Exit codes of `creator.mjs`

| Code | Meaning | What to do |
|---|---|---|
| 0 | published or scheduled and found in 笔记管理 (or, with `--dry-run`, the form filled) | nothing |
| 1 | an unexpected error | read the message |
| 3 | the profile is not signed in | sign in in the window that opened, then rerun |
| 5 | an element the driver needs is not on the page | look at `creator-missing.png` in the note folder; the site changed, so update `SELECTORS` |
| 6 | submitted, but not found in 笔记管理 | look on the creator site before anything else; never rerun blindly |

`rednote publish` turns each of these into a message and leaves the note in
`ready/`.

## Things that bite

- **A second run can post twice.** After exit 6 the note may well be
  live or scheduled. Check 笔记管理 before running `publish` again.
- **Drafts pile up in the browser.** The form saves a draft as soon as a file
  is uploaded, and drafts live in the Chrome profile, not the account. Every
  run, dry or real, leaves one. Delete them in 草稿箱.
- **The time picker follows the browser's clock.** The driver sets the page's
  time zone to `Asia/Shanghai`; without that, its default and its allowed
  days are Toronto's while the label says 北京时间.
- **The submit button is in a closed shadow root** (`<xhs-publish-btn>`).
  Page scripts cannot see it; the driver finds it over CDP and clicks it only
  when it reads 定时发布 for a scheduled note and 发布 for one going out now.
- **Whisper mishears tax words.** Read `work/<slug>/captions.segments.json`
  before rendering for real.
- **Cmd+A over CDP selects nothing on a Mac.** The driver selects text
  through the DOM instead.
- **A topic must be picked from the suggestions** to become a real topic
  (`a.tiptap-topic`). One the site does not offer stays as plain text.

## Creator site

Checked by hand on 2026-12-12 in the dedicated Chrome profile
(`~/.cache/claude-chrome-rednote`, debugging port 9335). Nothing was
published. The site auto-saves the form as a draft, so the two test
drafts were deleted.

### Publish page

`https://creator.xiaohongshu.com/publish/publish?from=menu&target=image`
for image notes, and `target=video` for video. Its tabs are 上传视频,
上传图文, 写长文 and 发播客.

| What | Selector | Notes |
|---|---|---|
| Image upload | `input.upload-input` (accept `.jpg,.jpeg,.png,.webp`, multiple) | Up to 18 images (counter "1/18"), 32 MB each, no gif or live photos. 3:4 to 2:1 recommended, at least 720×960. |
| Video upload | `input.upload-input` (accept `.mp4,.mov,…`) | Up to 4 hours and 20 GB. |
| Title | `input[placeholder="填写标题会有更多赞哦"]`, counter `.count-tip` | "N / 20", turns red past 20. |
| Body | `div.tiptap.ProseMirror` (contenteditable) | Counter "N/1000". |
| Topic | type `#词` in the body | A suggestion list opens (`#报税` showed 6.6亿浏览, `#加拿大报税` 1682.6万). Escape closes it. |
| Schedule switch | `.custom-switch-text-content` "定时发布", then its `.d-switch-indicator` | Under 更多设置. When it is on, the 发布 button becomes 定时发布. |
| Schedule time | `.date-picker-container input.d-text` | `YYYY-MM-DD HH:MM`, labelled 北京时间. Picker popover `.post-time-date-picker-popover-class`. Disabled days have class `disabled`. |
| Video cover | 编辑封面 on the cover, then `.cover-modal` | 上传 has an image input (`image/png, image/jpeg`). The frame is 3:4. 完成 saves. Without it the first frame is the cover. |
| Draft / publish | 暂存离开 / 发布 | 发布 with the schedule switch off posts at once; that is the default. |

### Counting

The title counter counts each ASCII character as half and every other
UTF-16 unit as one, then rounds up. Measured: "RRSP deadline 2027 tax"
→ 11, "abc" → 2, "税a" → 2, "税ab" → 2, "😀" → 2. `rules.title_length`
follows this.

The body counter counts one per character ("abcd 报税" → 7). Topics
typed into the body count towards it. The check counts UTF-16 units, so
an emoji counts as 2; the site was not measured for emoji in the body.

### Scheduling window

With the browser's clock set to Beijing time, the picker offered today
through today + 14 days, and defaulted to now + 1 hour. The days come
from the browser's own clock, not Beijing's: under Toronto time it
defaulted to 13:10 at 12:09 Toronto. So the driver sets the page's time
zone to `Asia/Shanghai` before it opens the form. Whether one hour is
the minimum or only the default is not yet known. The checks keep to
1 hour – 14 days either way.

### Scheduled list

笔记管理 (`/new/note-manager`) has the tabs 全部, 已发布, 审核中 and
未通过, with no separate tab for scheduled notes. A scheduled note shows in
全部 as a `.note-card` reading 审核中, its title, 定时发布 and the Beijing
time as `YYYY-MM-DD HH:MM`. A real submission leaves no draft behind. The
first note, scheduled 2026-12-12 at 13:40 Toronto time with a lead of
72 minutes, was accepted.

A note submitted on 2026-12-12 with 定时发布 set to 13:50 Toronto time
instead showed at once as 审核中 with its submit time (12:42 Toronto) and
no 定时发布, so the driver did not find it at the scheduled time and exited 6.
Why the schedule did not hold is not known; look at the card before trusting
a scheduled time.

### Drafts

Drafts are stored in the browser profile, not on the account: "草稿存储于
当前使用的浏览器本地". Clearing the profile loses them. The form saves a draft
by itself as soon as a file is uploaded.

### Not yet known

- The topic limit (the check uses 10).
- The minimum scheduling lead (72 minutes was accepted).
