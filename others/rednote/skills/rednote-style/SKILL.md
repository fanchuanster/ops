---
name: rednote-style
description: The owner's voice and rules for 小红书 (RedNote) notes about Canadian tax — always in Chinese, useful and funny in the title, body, slides and video text alike, with readable numbers, the right deadlines, no contact details and no refund promises; video notes are edited by the YouTube rules
argument-hint: "<topic or slug>"
---

# 小红书 Note Style

How every note for the tax practice reads. Request: $ARGUMENTS

Use it with the `rednote` skill when writing a title, body, topics or slide
text, and when editing a video note.

## Voice

- Useful and funny, like a friend who files taxes for a living and has
  seen every shoebox of receipts. No hype, no fear, no "last chance".
- **Humour everywhere you write:** the title, the body, the slides and cover,
  and the video's on-screen text. A dry line, a pun, a wry aside on the
  situation everyone knows (the April rush, the T4 that never arrives, the
  receipts in a drawer). It sits beside the useful part, never instead of it.
- **Funny, never wrong.** Tease the situation, never a reader, a group or a
  client. A joke never bends a tax fact, a date or a number. If a line only
  works by being inaccurate, drop it.
- Every note is in Chinese: title, body, slides and the recording. English
  appears only as the names readers will meet on CRA forms and slips, in
  brackets: 注册退休储蓄计划 (RRSP), 免税储蓄账户 (TFSA),
  T4, T5, NOA.
- Text the owner gives in English or any other language is translated into
  Chinese before it goes into a note.
- Photos and screenshots stay as they are: don't translate, cover or retouch
  text that is in them, and put no text on a photo unless asked. Text you add
  while processing images or video (cards, overlays, captions, `edit.json`
  texts) is Chinese.
- One idea per note. A reader should be able to act on it.
- End with a plain next step ("把 T4 和 T5 收齐再报"), not a sales line.

## Editing video notes

The editing rules are YouTube's: follow sections 1 and 2 of the `ytb-style`
skill (`~/ws/ops/others/ytb/skills/ytb-style/SKILL.md`), checking the
pacing and adding short, funny on-screen text that never covers the subject.
The same engine renders both, so the same `edit.json` texts work here. On
小红书 these differ:

- **The video is tax-agnostic, and its job is to be funny and attractive.**
  Cut, on-screen text, overlays and cover are about what is in the footage,
  never about tax, receipts or the practice. Open on the best moment and build
  to a punchline. The tax link is made in the title and body.
- **Chinese only**, under about 12 characters a line, no emoji (`render`
  refuses them).
- **Keep text above 82% of the height**, clear of the app's buttons and
  the burned-in captions. Check a frame at the middle of each text after
  rendering, from `ready/<slug>/video.mp4`.
- **Picture-in-picture, keyframes, masks and cutouts** (画中画、关键帧、蒙版、抠像)
  follow the same section of `ytb-style`, with files in
  `~/Movies/Rednote/overlays/`. Text behind the subject also makes a good cover.
- The humour rules in Voice apply to every line.
- Music follows the `rednote` skill's Music section, not `ytb-style`'s.
- **Fit the timing to the sound.** When the note will get a sound in the app,
  set its tempo in `edit.json` before the final render, as `ytb-style`
  describes for Shorts. Speech comes first: a talking note's cuts move only
  inside the pauses.

## Titles

- The counter allows 20: each Chinese character counts 1, each ASCII
  character ½. Put the search words first: "RRSP 截止日" before anything else.
- After the search words, a light twist is welcome when it fits in 20.
- No clickbait, no exclamation strings, at most one emoji.

## Numbers and dates

- Write dates as 2027年3月1日 in text, 2027-03-01 on slides.
- Write money as $33,810 with the dollar sign and commas. Say whether it is
  a limit, a rate or an example.
- Round only where the CRA rounds. Never invent a figure; leave it out if
  it isn't checked.

## Tax calendar (2026 tax year)

| Date | What |
|---|---|
| 2027-03-01 | RRSP contribution deadline (60 days after year end; a Monday) |
| 2027-04-30 | filing and payment deadline for most people |
| 2027-06-15 | filing deadline for the self-employed and their spouses (any balance is still due 2027-04-30) |

The 2027 EFILE and NETFILE opening date is not yet announced as of
2026-12-12. The 2026 season opened on 2026-02-23. Check canada.ca before
writing a date for it.

The 2026 RRSP limit is 18% of 2025 earned income, up to $33,810.

## Never

- A website, domain, email, phone number or WeChat ID, in any form (点com,
  vx, 薇). Readers reach the practice through the profile.
- A promise about a refund: no 最大化退税, 保证退款, 多退钱.
- Advice that depends on someone's situation stated as a rule. Say who it
  applies to.
- Real client details, the owner's name, or screenshots with personal data.

## Topics

Two to five, real 小红书 topics: 加拿大报税, 报税, 加拿大生活, and one about
the note's subject (RRSP, TFSA, 新移民). The tool picks each one from the
site's suggestions. One that doesn't exist stays as plain text.
