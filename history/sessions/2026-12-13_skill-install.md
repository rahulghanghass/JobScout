# Session 2026-12-13: installing the code-correct skill

Redacted: personal email addresses, phone numbers, the resume file and its owner's name. Tool output and reasoning are left out.

### User · 2026-12-13 23:44 UTC

install this repo as a skill naming code correct
https://github.com/DietrichGebert/ponytail


### Claude · 2026-12-13 23:44 UTC

I'll clone it to a temporary folder first and read it before installing anything.

- *Bash*: Clone the repo to scratch and list its files and existing skills
  `cd "C:/Users/rahul/AppData/Local/Temp/claude/s/051069155049/scratchpad" && git clone --depth 1 https://github.com/DietrichGebert/ponytail ponytail-src 2>&1 | tail -2; cd ponytail-src && git log -1 --format='%H %cd' && git ls-files | head -150 && find . -name SKILL.md -not -path './.git/*' | xargs wc`
- *Bash*: Read the skill files and plugin manifest
  `cd "C:/Users/rahul/AppData/Local/Temp/claude/s/051069155049/scratchpad/ponytail-src" && cat skills/ponytail/SKILL.md; ls -R skills; cat .claude-plugin/plugin.json; echo; for s in audit debt gain help review task-to-pr; do echo "=== $s"; cat skills/ponytail-$s/SKILL.md; done`
- *Bash*: Read install instructions and current settings
  `cd "C:/Users/rahul/AppData/Local/Temp/claude/s/051069155049/scratchpad/ponytail-src" && grep -n -i -A25 'claude code' README.md INSTALL.md | head -120; git ls-files hooks scripts; cat ~/.claude/settings.json`

### Claude · 2026-12-13 23:44 UTC

The repo's core is one prompt, and the README says to install `skills/ponytail/SKILL.md` as the skill. I'll read the rest of that file before copying it under your name.

- *Bash*: Read the rest of the main skill and check for name conflicts
  `cd "C:/Users/rahul/AppData/Local/Temp/claude/s/051069155049/scratchpad/ponytail-src" && ls -R skills; tail -n +17 skills/ponytail/SKILL.md; ls -la ~/.claude/skills/synced ~/.claude/skills/.trash; ls -a /c/Users/rahul/jobSCOU/.claude 2>&1`
- *Bash*: Install the skill under the name code-correct and show what changed
  `SRC="C:/Users/rahul/AppData/Local/Temp/claude/s/051069155049/scratchpad/ponytail-src"; D=~/.claude/skills/code-correct test -e "$D" && { echo exists; exit 1; } mkdir -p "$D" && cp "$SRC/LICENSE" "$D/LICENSE" && sed -e 's/^name: ponytail$/name: code-correct/' -e 's/^  "ponytail", "be lazy"/  "code co`

### Claude · 2026-12-13 23:44 UTC

I installed ponytail as a skill called `code-correct` in `C:\Users\rahul\.claude\skills\code-correct\`, so it works in all your projects. I haven't run it yet. If `/code-correct` doesn't show up, start a new Claude Code session.

**What it does:** it tells Claude to make the smallest change that fully solves the task. It won't cut validation, security, accessibility or data-loss handling.

**How to use it:**
- **Turn it on:** type `/code-correct`. Claude can also pick it up by itself on coding tasks.
- **Change the level:** type `/code-correct lite`, `full` (the default) or `ultra`.
- **Turn it off:** say "stop code correct" or "normal mode".

**What I changed:** only the name, the title, the command references and an added "code correct" trigger phrase. The rules are the author's originals, and I included their MIT license.

**What I left out:**
- **Extra commands:** the repo also has review, audit, debt, gain, help and task-to-PR skills.
- **Hooks:** these load ponytail automatically in every session and add a cost/usage band. The band doesn't show in the VS Code chat panel anyway.

This is a copy, so it won't update when the repo does. If you want the extras and the hooks, run these two commands in Claude Code, one at a time. That version keeps the name `ponytail`, so remove `code-correct` first to avoid having the same rules twice.

```
/plugin marketplace add DietrichGebert/ponytail
/plugin install ponytail@ponytail
```


### User · 2026-12-13 23:46 UTC

is it created as a skilll


### Claude · 2026-12-13 23:46 UTC

Yes. `code-correct` is now in this session's list of available skills, so Claude Code has picked it up and you don't need to restart.

Type `/code-correct` to turn it on. Claude can also start it by itself on coding tasks. The skill file is `C:\Users\rahul\.claude\skills\code-correct\SKILL.md`, and it works in all your projects.


### User · 2026-12-13 23:47 UTC

why is it not available in regular claude


### Claude · 2026-12-13 23:47 UTC

Skills in `C:\Users\rahul\.claude\skills` are only read by Claude Code on this computer. The regular Claude app and claude.ai use the skills saved to your account, so you have to upload it there separately. I'll make a zip you can upload.

- *Bash*: Package the skill as an uploadable zip in Downloads and check its contents
  `S="C:/Users/rahul/AppData/Local/Temp/claude/s/051069155049/scratchpad/upload"; OUT="C:/Users/rahul/Downloads/code-correct.zip" test -e "$OUT" && { echo "zip already exists"; exit 1; } test -d "C:/Users/rahul/Downloads" || { echo "no Downloads folder"; exit 1; } mkdir -p "$S/code-correct" && cp ~/.cl`

### Claude · 2026-12-13 23:47 UTC

Regular Claude can't see it because I only installed the skill for Claude Code, which reads it from a folder on your computer. The Claude app and claude.ai use the skills saved to your account, and I can't upload to your account from here.

I made the upload file for you: `C:\Users\rahul\Downloads\code-correct.zip`

**To add it:**
1. Open claude.ai or the Claude desktop app and go to **Settings**.
2. Find **Skills**. Depending on your version, it's under **Capabilities** or **Customize**.
3. If you don't see Skills, turn on **Code execution and file creation** first, because skills depend on it.
4. Choose the option to add or upload a skill, then pick the zip.
5. Make sure `code-correct` is switched on, then start a new chat.

In a chat, say "use code correct" or just ask a coding question.

The zip has the same rules as your Claude Code version. I only removed the `argument-hint` line, a Claude Code setting that the upload might reject. I haven't tested the upload, so if you get an error, paste it here and I'll fix the file.

The two copies are separate, so changing one won't change the other.

