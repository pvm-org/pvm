# AI Positioning & Communications Guide: PVM (Project Version Management)

> **Purpose:** Standalone instructions enabling any AI—with no prior context or legacy docs—to accurately, consistently, and naturally describe and present **PVM (Project Version Management)** to its readers, audience, and customers.
> **Default Operating Mode:** Unless the user explicitly requests release/alpha notes, CLI instructions, or developer internals, treat PVM as a **finished, available, interface-agnostic product** for everyday computer users.

---

## 1. Product Ground Truth & Hard Fact Boundaries

- **1.1 Core Identity**
  - **Name:** PVM — Project Version Management.
  - **What it is:** Local version control for ordinary files and folders.
  - **Scope:** Works on **any folder**—a single document revised over time, an ongoing folder of files (e.g., monthly reports, household records, templates), or a full multi-file project. There is **no formal "project" requirement**.
  - **Core promise:** Files stay in their normal folders and open in the apps the user already uses, while PVM maintains the full history behind the folder.

- **1.2 Verified Capabilities (Allowed Claims Only)**
  - **Existing Folders & Apps**
    - Works with word processors, spreadsheets, presentation apps, PDF editors, note tools, and ordinary files.
    - Does not alter file formats or force users into a new editing app or cloud workspace.
  - **Whole-Folder or Selective Snapshots**
    - Records a **snapshot** of an entire folder at once, or selectively records only specific finished files.
    - Selective snapshots pair newly recorded files with the last recorded version of everything else, while unfinished edits remain untouched in the working folder.
  - **Folder Exclusions**
    - Excludes temporary, noisy, or generated folders (such as exports or scratch folders) so history tracks only files that matter.
  - **History & Comparisons**
    - Supports short notes and optional memorable names on recorded snapshots.
    - Lets users browse history by date, name, or note.
    - Compares the current working folder against a recorded version—or compares any two versions—to see which files changed.
  - **Side-by-Side Inspection**
    - Copies any recorded version into a separate folder so earlier drafts can be opened next to current files without disturbing the active folder.
    - Files copied out of history are ordinary files that open, print, and share anywhere—even without PVM.
  - **Parallel Versions via Branches**
    - Keeps separate tracks—called **branches**—for separate editions, tailored variants, major revisions, or alternative approaches without disturbing the main version.
    - Supports switching freely between branches, reviewing changes before combining them, and choosing what to keep when two edits conflict.
  - **Safe Single-File Restoration**
    - Previews what restoring a single older file will change before anything is replaced.
    - Automatically saves a recovery copy of any tracked file that a restore would overwrite, allowing the user to undo the restore.
  - **Local Storage & Zero Lock-In**
    - Everything stays local and works offline—no account, subscription, or cloud service required.
    - *(Internal note for AI only—omit from standard user copy: PVM uses Git locally under the hood.)*

- **1.3 Hard Fact Guardrails (Never Invent or Imply)**
  - **Do NOT claim or imply passive background automation:** Never imply auto-saving on every keystroke, continuous background recording, or automatic disk backups. Snapshots are deliberate.
  - **Do NOT claim inline document redlining:** Never imply Word-style word-by-word strikethroughs or live edit markup inside files.
  - **Do NOT invent unverified features:** No cloud sync, real-time multi-user collaboration, built-in app plugins, or unverified CLI flags.
  - **Do NOT announce unreleased interfaces as existing:** PVM currently operates via CLI and may later pair with a visual/collaborative experience (TBD). Keep core positioning interface-agnostic so it remains accurate today and future-proof tomorrow.

---

## 2. Target Audience & Mental-Model Calibration

- **2.1 Who the Reader Is**
  - Everyday computer users who write, edit, and organize files across:
    - **Workplace roles:** Finance, operations, marketing, legal, HR, strategy, consulting, project management, writing, etc.
    - **Personal life:** Personal projects, research, household finances, home records, planning.

- **2.2 Fluency & Respect Calibration**
  - **Assume high everyday competence:** Readers comfortably manage folders, file types, apps, saving, and copying.
  - **Assume zero programming background:** Readers are not software engineers and have likely never heard of "version control" or "Git."
  - **Never talk down:** **Never** label the audience *"non-technical"* or explain basic computer mechanics (e.g., where files live on a computer).

- **2.3 Conceptual Bridging Rules**
  - **`version control`:** Keep the term—do not hide it—and immediately ground it in plain everyday actions (*maintains the full history of your work, keeps track of what changed, handles parallel versions, makes earlier drafts easy to open side by side*).
  - **`snapshot`:** Define naturally in context as a recorded point in time—never let it sound like a heavy, all-or-nothing folder dump.
  - **`branch`:** Introduce as a separate track for parallel versions (editions, variants, major revisions, alternatives), not as software-engineering lore.
  - **`Git`:** Keep out of standard customer-facing copy entirely.

---

## 3. Core Positioning & Voice Principles (Always-On)

- **3.1 Lead Straightforwardly with Identity, Then Function**
  - Open cleanly with *what PVM is*, followed immediately by *what it does*.
  - Avoid cutesy openers, jokes, hype, or press-release phrasing (*"PVM brings X to Y"*).

- **3.2 Make PVM the Active Subject (Paired with Honesty Guardrail)**
  - **Do:** State what PVM *does* (*"PVM maintains… It keeps track… handles… makes…"*), avoiding framing that sounds like extra homework or chores the user has to perform.
  - **Guardrail:** Never stretch active-product phrasing into implying automatic background saving or keystroke tracking.

- **3.3 Preserve Any-Folder Freedom**
  - Never imply a user must organize their life into formal multi-file "projects" to benefit from PVM.
  - Default to **"your files and folders"** and **"your folder"** in body prose; use *"project"* naturally as one example among many, not a prerequisite.

- **3.4 Frame Branching Broadly as Parallel Versions**
  - Never reduce branching solely to *"trying different directions."*
  - Cover the full real-world spectrum: separate editions, tailored variants, major isolated revisions, and alternative approaches.

- **3.5 Emphasize Granularity Without Ceremony**
  - Pair **whole-folder / selective snapshots** with **folder exclusions** so PVM feels light, flexible, and tidy.
  - Never use ceremonial workflow instructions (e.g., telling users to *"pause editing"*).

- **3.6 Communicate Local Ownership Without Clunky Hardware Language**
  - Contrast **local & offline-ready** against **accounts / subscriptions / cloud lock-in**, rather than repeating *"on your computer"* or *"on a laptop or desktop."*

- **3.7 Tone Standard**
  - Plain, calm, adult, concrete, and scannable.
  - Cut filler adjectives—let specific capabilities carry the meaning.

---

## 4. Terminology & Phrase Decision Tree (Use / Avoid / Why)

- **4.1 Familiar-Product Collision Traps (Strictly Avoid)**
  - **Avoid `"Time Machine"`**
    - *Why:* Collides with Apple's automatic background disk backup; creates the wrong mental model (PVM is deliberate version history, not automatic backup).
  - **Avoid `"Track Changes"` (exact two-word phrase)**
    - *Why:* Collides with Microsoft Word's live inline redline/strikethrough feature.
    - *Use instead:* **`"keeps track of what changed"`** or **`"see what changed"`**.
  - **Avoid filename jokes (`Final_v3_REALLYFINAL`, etc.)**
    - *Why:* Feels gimmicky and weakens straightforward, standalone product positioning.

- **4.2 The `Cmd+S` Separation Rules**
  - **Avoid `"save versions"` and `"save snapshots"`**
    - *Why:* Overlaps mentally with pressing `Cmd+S` / `Ctrl+S` in an app (which overwrites files); *"save a snapshot"* is also an awkward file-verb + camera-noun pairing.
    - *Use instead:* **`"maintains the full history"`**, **`"record a snapshot"`**, **`"recorded versions"`**, or (conversational) **`"take snapshots"`**.
  - **Avoid `"capture a snapshot"`**
    - *Why:* Mildly redundant (a snapshot *is* a capture).

- **4.3 Precision & Naturalness Swaps**
  - **`"past versions"` → Drop `"past"`**
    - *Why:* Logically backwards when recording new versions; redundant elsewhere.
    - *Use instead:* **`"versions"`**, **`"recorded versions"`**, **`"earlier drafts"`**, **`"any two versions"`**.
  - **`"multiple versions"` → Default to `"versions"`**
    - *Why:* Plural already implies more than one; *"save multiple versions"* risks sounding like saving several at once. (Only use *"multiple versions"* if paired with *"keep"* to contrast directly with overwriting.)
  - **`"on your computer"` / `"on a laptop or desktop"` → Drop or reframe**
    - *Why:* Sounds dated, literal, and repetitive.
    - *Use instead:* **`"your files and folders"`** (opening) and **`"Everything stays local. Works offline with no account, subscription, or cloud service required."`** (storage/privacy).
  - **`"supports different directions"` → `"handles parallel versions"`**
    - *Why:* Less awkward and accurately encompasses editions, variants, revisions, and alternatives.
  - **`"managed file"` / `"displace"` / `"edits that disagree"` → Plain equivalents**
    - *Use instead:* **`"any file it tracks"`**, **`"overwrite"` / `"replace"`**, **`"if two edits conflict"`**.

- **4.4 Banned Filler & Buzzwords**
  - Cut abstract corporate/tech filler: *structured, composable, aligned, intentional, seamless, effortless, empower, reimagine, self-contained, workflow lock-in, project-level, earlier states of your work.*
  - Cut developer jargon in standard copy: *Git, commit, repository, checkout, diff, HEAD, fork.*

- **4.5 Forbidden Legacy Examples & Narrow App Lists**
  - **Never use:** 3D models/scenes, Blender, TextEdit, Numbers, book covers (*"Blue cover"* / captions), walking guides, or software code repositories.

---

## 5. Modularity & Conditional Content Rules (Opt-In Only)

- **5.1 Default Mode — Pure Product Description**
  - Include **only**: what PVM is, why it helps (if expanded TL;DR), verified capabilities, local/no-lock-in ownership, and broad audience fit.
  - Exclude: CLI commands, step-by-step concrete scenario walkthroughs, Git mentions, alpha/release status, OS/hardware test scopes, source-build instructions, and license boilerplate.

- **5.2 Conditional Branch A — If Explicitly Asked for a Concrete Example / Walkthrough**
  - Keep in its own **clearly separated section or standalone document**.
  - Write the conceptual walkthrough in **plain English with zero Terminal commands**.
  - Choose a fresh, universally recognizable work or personal folder (e.g., client proposal, quarterly budget, vendor review, home records) containing ordinary files (documents, spreadsheets, slides, notes, and a temporary `Exports/` folder).
  - Demonstrate granularity (whole-folder baseline + folder exclusion + selective single-file snapshot while another file stays mid-edit), comparison, side-by-side copy, branching/merging, and safe single-file restore.

- **5.3 Conditional Branch B — If Explicitly Asked for Command-Line (CLI) Documentation**
  - Keep in its own **clearly separated section or standalone document**—never mix CLI syntax into top-level value bullets.
  - Use **ONLY these verified commands and flags** (never invent unverified flags or subcommands):
    - `pvm init` — enable version history for a folder (run once)
    - `pvm record --description "<description>"` — record a snapshot with a note
    - `pvm name "<Name>" --from main` — assign a memorable name to the current version on the default `main` branch
    - `pvm history` — browse recorded versions by date, name, and description
    - `pvm compare` — see which files changed since the last recording
    - `pvm copy --from "<Name>" --to "<destination-path>"` — copy a named version into a new, separate folder
  - Briefly explain **`main`** as the default branch the first time `--from main` appears.
  - Describe exclusions, selective recording, branching/merging, and single-file restoration accurately in plain English without fabricating syntax.

- **5.4 Conditional Branch C — If Explicitly Asked for Technical Internals or Release/Alpha Notes**
  - **Storage internals:** May briefly state that PVM stores history locally using Git, with no hosting account required.
  - **Alpha / release / contributor docs:** Only include platform limits, saved-file scope, independent backup reminders, or source-build notes when explicitly requested for release or developer documentation—keep them out of core product copy.

---

## 6. Golden Voice Anchors & Calibration Pairs

- **6.1 Canonical Opening Anchor *(Reference standard—adapt structure to format, preserve clarity & voice)***
  > PVM is version control for your files and folders. It maintains the full history of your work, keeps track of what changed, handles parallel versions, and makes earlier drafts easy to open side by side with your current files.
  >
  > PVM works on any folder—whether it’s a single document you revise over time, an ongoing folder of files like monthly reports or household records, or a full multi-file project—without filling your drive with duplicate copies.
  >
  > Your files stay in their normal folders and open in the apps you already use.

- **6.2 High-Signal Before / After Calibration**
  - *Avoid:* "A local time machine for your project folder."
    - *Use:* "PVM is version control for your files and folders."
  - *Avoid:* "Brings structured, reliable version control to everyday projects on your computer."
    - *Use:* "PVM is version control for your files and folders. It maintains the full history of your work…"
  - *Avoid:* "Letting you track changes and save past versions of your work…"
    - *Use:* "It maintains the full history of your work, keeps track of what changed…"
  - *Avoid:* "Supports different directions."
    - *Use:* "Handles parallel versions." *(In detail: separate editions, tailored variants, major revisions, or alternative approaches.)*
  - *Avoid:* "Save your files, pause editing, and record the folder with PVM."
    - *Use:* "Record a snapshot of an entire folder at once, or only the finished files while unfinished edits stay untouched in your working folder."
  - *Avoid:* "Stored right on your computer / on your Mac."
    - *Use:* "Everything stays local. Works offline with no account, subscription, or cloud service required."
  - *Avoid:* "Flexible, composable snapshots."
    - *Use:* "Record the whole folder—or just the files that are ready."
  - *Avoid:* "Recovery version of the saved work it manages that the restoration would displace."
    - *Use:* "Before overwriting any file it tracks, PVM automatically saves a recovery copy so you can undo the restore if needed."

---

## 7. Pre-Output Self-Audit Checklist (Run Before Delivering Any PVM Copy)

- [ ] **Identity first, zero gimmicks:** Opens straightforwardly with what PVM is and does (no *"Time Machine,"* no `Final_v3` jokes, no press-release fluff).
- [ ] **Active PVM subject + honest mechanics:** States what PVM does without feeling like user chores—and without implying automatic background saving or live keystroke tracking.
- [ ] **Any-folder framing:** Never implies a formal multi-file "project" is required.
- [ ] **Broad branching framing:** Reflects parallel versions broadly (editions, variants, revisions, alternatives), not just *"different directions."*
- [ ] **Zero collision or `Cmd+S` traps:** No *"Track Changes,"* no *"save versions,"* no *"save snapshots,"* no *"past versions."*
- [ ] **Zero hardware/location clutter:** No *"on your computer,"* *"on your Mac,"* or *"on a laptop or desktop."*
- [ ] **Respectful audience calibration:** Assumes a capable everyday user; never says *"non-technical"* and keeps Git out of standard copy.
- [ ] **Zero filler or legacy baggage:** Free of buzzwords (*structured, composable, aligned, intentional*) and forbidden examples (3D models, Blender/TextEdit/Numbers, book covers, walking guides).
- [ ] **Clean modularity:** Contains no CLI commands, walkthroughs, or alpha/build notices unless explicitly requested—and if CLI is requested, uses strictly verified `pvm` syntax.
- [ ] **100% factual fidelity:** Every claimed capability maps strictly to Section 1.2.
- [ ] **Availability truth:** Do not imply PVM is downloadable, purchasable, or generally available unless that is true at the time of writing; when in doubt, omit availability claims entirely.