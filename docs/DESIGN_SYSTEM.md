# Design system

<img src="../assets/previews/01-blindfold.jpg" alt="The word PALAMEDES in tall black letters on bone paper. A wrapped head stands in front of it, blindfolded with red cloth." width="100%">

**Look twice.** Fraud alerts are blindfolded: they count a spike, but they cannot see its cause. Palamedes takes the blindfold off. Everything on this page comes from that one picture.

| | Covers | Status |
|---|---|---|
| **Console** | Incidents, incident detail, system | Planned, task 10.1. Rules in [section 8](#8-console). |
| **Website** | Eleven scenes moved by scrolling | Built. `make site` writes the public version to `dist/`, and Vercel serves it. Scenes in [section 9](#9-website-scenes). |

Every object, background and scene on this page is a file you can use. See the [asset guide](../assets/README.md).

Contents: [idea](#1-idea), [colour](#2-colour), [type](#3-type), [tokens](#4-tokens), [building a picture](#5-building-a-picture), [components](#6-components), [motion](#7-motion), [console](#8-console), [website scenes](#9-website-scenes), [checks](#10-checks-before-design-work-is-finished)

## 1. Idea

The design is a story in two acts.

| Act one: red | Act two: blue |
|---|---|
| <img src="../assets/previews/05-attack.jpg" alt="Attack scene in red, black and bone" width="100%"> | <img src="../assets/previews/09-play-it-again.jpg" alt="Play it again scene in blue and bone" width="100%"> |
| **Something is wrong.** Paper, ink and red. Big blunt words. One object that explains the problem. | **We looked again.** The clapper snaps shut and the world turns blue. Blackletter appears and the film runs backwards. |

The name decides the objects. In the myth, Palamedes saw through the lie of Odysseus, and he is often credited with inventing dice. So the pictures use eyes, blindfolds, dice, chess pieces and old coins.

### Logo

<img src="../assets/logo/logo-light.png" alt="Palamedes logo: overlapping red and blue circles that form an eye, beside the name" width="420">

A red look and a blue look overlap, and an eye opens. Files and rules are in the [asset guide](../assets/README.md#logo). When it moves, red appears first, blue slides up over it, and the pupil opens last.

### Five rules

1. **One word, one object.** Each screen has one huge word and one large object. If a second idea appears, it needs its own screen.
2. **Red means wrong, blue means checked.** Neither is ever decoration. Blue may not appear before a replay, except for keyboard focus and the button that opens a replay.
3. **The object explains the word.** Falling dominoes explain a bad release. A pretty picture that explains nothing is removed.
4. **Flat pictures, real shadows.** Everything is a cutout on paper, moved by sliding, turning and scaling. No 3D models.
5. **The console stays calm.** It shares the colours, type and objects, and none of the effects.

### What it must not look like

- No gradients used as decoration, glass panels, glowing edges or rows of identical rounded cards.
- No small capital labels above headings, and no arrows added to button text.
- No stock photos and no real people.
- Nothing taken from the reference images or from another person's site. They set the mood only.

## 2. Colour

<img src="../assets/previews/palette.jpg" alt="Four colour panels: bone, ink, red and blue, each with one object from the scenes" width="100%">

| Name | Hex | Meaning | Share of a screen |
|---|---|---|---|
| Bone | `#EFE6DA` | Paper. The default ground, and text on dark | Large |
| Ink | `#0E0C0C` | Words, frames, night scenes | Large |
| Red | `#C8151C` | Something is wrong | One shape, or the whole screen |
| Blue | `#1C22E6` | Replayed and checked | The whole screen in act two, one button in the console |
| Soft ink | `#5A524A` | Secondary text on bone, console only | Small |
| Rule | `#CFC4B4` | Table lines, and the ground for "undetermined" | Small |

Deep blue `#10137E` is allowed only as the dark side of the blue light in scene 10.

### Checked contrast

Measured with the WCAG formula on the flat colours. AA asks for 4.5 to 1 for normal text and 3 to 1 for large text (24 px, or 18.66 px bold).

| Text and ground | Ratio | Allowed for |
|---|---|---|
| Bone and ink | 15.79 | Everything |
| Ink on rule | 11.34 | Everything |
| Bone and blue | 7.02 | Everything |
| Soft ink on bone | 6.20 | Everything |
| Bone and red | 4.75 | Everything, but only just. Keep grain away from small text. |
| Ink on red | 3.33 | Large words only |
| Ink on blue | 2.25 | **Never** |
| Red on blue | 1.48 | **Never for text.** Pictures only. |

A pair that is not in this table needs a check first. Soft ink on rule is 4.45, so it fails.

### One picture for each verdict

<img src="../assets/previews/verdicts.jpg" alt="Five panels: attack with a chess king, sales rush with a parcel, pipeline fault with a broken television, bad release with dominoes, undetermined with a grey die" width="100%">

Colour is never the only signal. Each verdict has its own word and its own object, so it still works in greyscale and for people who see colour differently.

| Verdict | Object | Ground | Why this object |
|---|---|---|---|
| Attack | Chess king | Red | Many pieces close in on one |
| Sales rush | Parcel | Bone | More of everything, all of it normal |
| Pipeline fault | Broken television | Ink | The picture is wrong, the world is not |
| Bad release | Dominoes | Bone | One change pushed over the rest |
| Undetermined | Grey die | Rule | We do not know, and we say so |

If an attack is possible, a red panel with the king and the words "Possible attack" **always stands beside the verdict**. It may not be hidden behind a tab, a tooltip or a "more" button.

## 3. Type

<img src="../assets/previews/type.jpg" alt="Type specimen: LOUD in Anton, a sentence in STIX Two Text, and the word twice in Grenze Gotisch" width="100%">

| Voice | Font | Use | Never |
|---|---|---|---|
| **Loud** | Anton 400 | One to three words: headlines, verdicts, large numbers | Sentences, or under 28 px |
| **Quiet** | STIX Two Text 400 | Everything else: captions, tables, labels, buttons | Capital letters for emphasis |
| **Twice** | Grenze Gotisch 800 | One word in act two of the website | The console, or act one |

The size difference is the style. A headline is at least **six times** the size of the caption beside it on a wide screen. Do not add a middle size to fill the gap.

| Token | Size | Line height | Notes |
|---|---|---|---|
| `poster` | `clamp(7rem, 24vw, 26rem)` | 1.0 | Loud, spacing -0.012em. Website only. May be stretched taller, up to 1.5 times on wide screens and 2.1 on phones. |
| `verdict` | `clamp(3.5rem, 10vw, 9.25rem)` | 0.98 | Loud. Console verdict. |
| `figure` | 2.375rem | 1.0 | Loud. Measured values in tables. |
| `caption` | `clamp(1.5rem, 2.4vw, 2.5rem)` | 1.12 | Quiet. One sentence, up to 9 words a line. |
| `body` | 1.25rem | 1.4 | Quiet |
| `small` | 1rem | 1.35 | Quiet. The smallest size allowed. |

- Loud text is typed in sentence case in the HTML and set to capitals with CSS, so screen readers read words.
- Quiet text uses sentence case.
- Numbers in tables use `font-variant-numeric: tabular-nums`.
- All three fonts are free under the SIL Open Font Licence 1.1. Host them with the site as WOFF2 and keep each licence file beside them.

## 4. Tokens

```css
:root {
  --bone: #EFE6DA;
  --ink: #0E0C0C;
  --red: #C8151C;
  --blue: #1C22E6;
  --blue-deep: #10137E;   /* scene 10 only */
  --ink-soft: #5A524A;    /* on bone only */
  --rule: #CFC4B4;

  --loud: "Anton", Impact, sans-serif;
  --quiet: "STIX Two Text", "Times New Roman", serif;
  --twice: "Grenze Gotisch", serif;

  --s1: 4px;  --s2: 8px;  --s3: 16px;  --s4: 24px;
  --s5: 44px; --s6: 72px; --s7: 120px;

  --line: 1px solid var(--rule);
  --line-strong: 2px solid var(--ink);
  --shadow-cut: drop-shadow(26px 34px 26px rgb(0 0 0 / .42));

  --quick: 160ms;
  --snap: 240ms;
  --settle: 700ms;
  --ease-out: cubic-bezier(.16, 1, .3, 1);
  --ease-hit: cubic-bezier(.7, 0, .84, 0);
}

body { font: 400 1.25rem/1.4 var(--quiet); color: var(--ink); background: var(--bone); }
.loud { font-family: var(--loud); font-weight: 400; text-transform: uppercase; letter-spacing: -.012em; }
:focus-visible { outline: 3px solid var(--blue); outline-offset: 3px; }
.on-dark :focus-visible, .on-red :focus-visible, .on-blue :focus-visible { outline-color: var(--bone); }
```

Corners are square. Components use tokens only, and a raw hex value outside this block fails review.

## 5. Building a picture

<img src="../assets/previews/layers.jpg" alt="The attack scene built in five steps: paper with drafting lines, a red disc, the word ATTACK, a chess king with pawns, then blurred pawns close to the camera and grain" width="100%">

Every scene uses the same five layers, in this order. They are also the layers that move at different speeds later.

| Layer | What it is | Rules |
|---|---|---|
| 1. Paper | One flat colour, soft light from one corner, thin drafting lines | Lines are 1.5 px at 18 to 35% strength |
| 2. Shape | One disc, door or block | At most one |
| 3. Word | The loud headline | It may pass behind the object, but it must stay readable |
| 4. Object | A black and white cutout with a strong shadow | Hard edges, high contrast, red or blue on one part only |
| 5. Close | One blurred piece near the camera, then grain over everything | Blur 8 to 10 px. Grain at 50 to 75%, blended as overlay. |

**Captions** sit in a corner on empty ground, never on top of an object. Keep 44 px of margin on wide screens and 20 px on phones.

**Making new objects.** Draw them as SVG or with code, turn them black and white, push the contrast and add grain. Light always comes from the upper left. Export as WebP with a clear background at twice the display size. Every object in the scenes was made for this project, so there are no photo licences to track. The files and the scripts are listed in the [asset guide](../assets/README.md).

**On phones** the word is stacked or stretched taller, the object stays in the middle, and the caption moves to the top.

<img src="../assets/previews/phone.jpg" alt="Two phone screens: the blindfolded head with PALA MEDES stacked, and the chess king with ATTACK stretched tall" width="100%">

## 6. Components

| Component | Rules |
|---|---|
| Button | At least 44 px high, square corners, quiet type. Main: ink ground, bone text. Second: 2 px ink border. Blue is only for opening a replay. One main button per screen. |
| Link | Ink with an underline. The text says where it goes: "Open logs in Kibana". |
| Verdict panel | Loud word on the ground of its verdict, with its object on the right |
| Possible attack panel | Red, king on the right, one sentence with the measured reason |
| Stage line | One sentence under the verdict: "Preliminary since 10:20" or "Final since 10:34", then the reason |
| Evidence row | Name and source, line chart, value now, normal value |
| First mover | The row that changed first has a thicker line and a red tag: "First, 10:14" |
| Missing value | The word "Missing" and the reason, in soft ink. Never 0, never a dash. |
| Status | A word. Never a coloured dot alone. |
| Empty state | Says what would appear here and what to do next |
| Error | Says what failed, what still works and what to try |

Each component needs these states before it is finished: normal, hover, keyboard focus, pressed, disabled, loading, empty and error.

### Words

| Use | Do not use |
|---|---|
| Mark verdict wrong | Submit feedback |
| Missing: Elasticsearch did not answer | N/A |
| Undetermined. No cause passed its limit. | Something went wrong |
| Review the fix on GitHub | Learn more |

## 7. Motion

**Scrolling is the clock.** Scroll down and time moves forward. Scroll fast and everything rushes. Stop, and it stops.

### Match cuts

One scene never fades into the next. A shape in the old scene becomes a shape in the new one.

```mermaid
flowchart LR
  A[Red cloth] --> B[Red screen]
  B --> C[Last coin becomes the sun]
  C --> D[Sun becomes the clock]
  D --> E[Clock becomes the disc]
  E --> F[Disc becomes the door]
  F --> G[Door light becomes the TV]
  G --> H[TV cuts to white, B falls]
  H --> I[Clapper: red turns blue]
  I --> J[Glass case drops on the king]
  J --> K[Blindfold is pulled away]
```

### Scroll speed

Read the scroll speed, smooth it, and turn it into one number from 0 (still) to 1 (fast). Every effect uses that number. These are starting values to tune on a real phone.

| Thing | Still | Fast |
|---|---|---|
| Coins | Turn slowly | Spin 6 times faster, with up to 10 px of blur |
| Parcels | Hang in the air | Tumble down the stairs |
| Huge words | Straight | Lean up to 6 degrees, then settle in 700 ms |
| Layers 1 to 5 | In place | Move at 0.2, 0.4, 0.6, 1.0 and 1.6 times the scroll |
| Clock hand | Stops at 10:14 | Stops at 10:14. In scene 4 speed has no effect, and that is the point. |

### Timing

| Use | Time | Feel |
|---|---|---|
| Hover and press | 160 ms | `--ease-out` |
| Clapper, falling B, glass case | 240 ms | `--ease-hit`, stops dead with no bounce |
| Words settle after a fast scroll | 700 ms | `--ease-out` |

- Animate `transform` and `opacity`. Blur changes in three fixed steps, because changing it every frame is slow.
- Nothing flashes more than three times a second. The TV cuts to white once.
- Never take over the scroll. The page moves as far as the finger moves.
- With `prefers-reduced-motion: reduce`, the scenes are still pictures in a normal page. Nothing is lost.

## 8. Console

<img src="../assets/previews/console.jpg" alt="Incident page: a black panel with the verdict Pipeline fault, a red panel with Possible attack, then five rows of evidence on one time axis" width="100%">

The console is for someone who has just been called about a possible attack. It must be calm and fast, so nothing here moves except new data. Values in the picture are sample data.

1. **Verdict and possible attack come first**, side by side. On a phone they stack, and both fit without scrolling.
2. **All charts share one time axis**, so you can see what moved first. The first mover carries the red tag.
3. **Red numbers point to the attack.** In the picture, alert rate and top ten accounts are red because they are the evidence for it. The other rows stay ink.
4. **Missing is not zero.** The row stays, says "Missing" and gives the reason.
5. **There is no approve button.** Approval happens in GitHub. "Review the replay" appears only when a replay exists (version 3).
6. **Show event time and say so.** Real time appears only for the alert.
7. **New data must not move a button** while someone is about to press it.
8. Evidence is a real `table`. The verdict picture has an empty `alt`, because the word already says it.
9. Important elements have a `data-testid`: `verdict`, `stage`, `possible-attack`, `alert-status`, `evidence-table`.
10. Grain stays under 35% and never covers small text. Turn it off if it slows the page.

| Width | Behaviour |
|---|---|
| Under 640 px | One column. In each evidence row the chart moves under the name and value. The page never scrolls sideways. |
| 640 to 1023 px | The two panels sit side by side, and the evidence uses the full width |
| 1024 px and up | As in the picture, up to 1440 px wide |

The other pages use the same parts. The incident list is the evidence table with one verdict word per row, and the system page is the same table with one row per service. They have not been drawn in this style yet.

## 9. Website scenes

Built for F32. Wide screens use a 1440 x 900 artboard. Phones use a tall 780 x 1400 one, laid out again in `website.css`.

### Act one: something is wrong

| | |
|---|---|
| <img src="../assets/previews/01-blindfold.jpg" alt="Scene 1, the blindfold" width="100%"><br>**1. The blindfold.** The cloth moves in the wind. The first scroll tugs its loose end, and the name slides sideways behind the head. | <img src="../assets/previews/02-money.jpg" alt="Scene 2, money never stops" width="100%"><br>**2. Money never stops.** The cloth fills the screen and becomes this red. Coins fly past, and scroll speed spins them. |
| <img src="../assets/previews/03-spike.jpg" alt="Scene 3, the spike" width="100%"><br>**3. The spike.** The last coin becomes the sun. The mountain shoots up in front of the 5X, and the flag snaps open. | <img src="../assets/previews/04-clock.jpg" alt="Scene 4, stop the clock" width="100%"><br>**4. Stop the clock.** The sun becomes the clock. The red hand sweeps across the screen and stops dead at 10:14. |
| <img src="../assets/previews/05-attack.jpg" alt="Scene 5, attack" width="100%"><br>**5. Attack.** The clock becomes the red disc. Pawns slide in from both sides and close around the king. | <img src="../assets/previews/06-sales-rush.jpg" alt="Scene 6, sales rush" width="100%"><br>**6. Sales rush.** The disc shrinks into a door. It opens, and parcels tumble down the stairs. |
| <img src="../assets/previews/07-data-fault.jpg" alt="Scene 7, data fault" width="100%"><br>**7. Data fault.** The door light becomes the TV. The picture and the letters slice apart, then the plug drops out. | <img src="../assets/previews/08-bad-release.jpg" alt="Scene 8, bad release" width="100%"><br>**8. Bad release.** The TV cuts to white. The red B falls against the A, and the dominoes go over one by one. |

### Act two: look again

| | |
|---|---|
| <img src="../assets/previews/09-play-it-again.jpg" alt="Scene 9, play it again" width="100%"><br>**9. Play it again.** The clapper snaps shut and red becomes blue. The film runs backwards with every earlier scene in its frames. | <img src="../assets/previews/10-still-caught.jpg" alt="Scene 10, still caught" width="100%"><br>**10. Still caught.** Pawns, parcels and dominoes fall away. Only the red king stays, and the glass case drops over it. |
| <img src="../assets/previews/11-look-twice.jpg" alt="Scene 11, look twice" width="100%"><br>**11. Look twice.** The blindfold is pulled away. A strip of open eyes is there instead, and the dice roll to a stop. | **After scene 11** comes one ordinary page: what the project does, the measured results with their limits, and links to the console demo and the code. No result appears until it has been measured. |

Scene 7 says "Data fault" because it is shorter on a poster. The product and the console always say "Pipeline fault".

### Limits for the build

- The text can be read without JavaScript, in the right order.
- Scene 1 is ready to see before anything else loads. Later scenes load as they come closer.
- The current artwork is about 4.9 MB in total at full size. Load no more than two scenes ahead, and send phones smaller files.
- Scrolling stays at 60 frames a second on a mid-range phone, tested on a real one.
- [GSAP](https://gsap.com) with ScrollTrigger is a good fit, because it can read scroll speed. It is free but has [its own licence](https://gsap.com/standard-license), which is not MIT. Record it as third-party software if it is added.

## 10. Checks before design work is finished

- [ ] It works with the keyboard alone, and focus is always visible
- [ ] Every text pair is in the contrast table
- [ ] It still makes sense in greyscale
- [ ] It works at 360 px wide and at 200% zoom
- [ ] It works with reduced motion
- [ ] Missing, empty, loading and error states have been looked at
- [ ] No raw hex values outside the tokens
- [ ] A possible attack can be seen without scrolling or clicking
- [ ] Blue appears only for a replay or keyboard focus
- [ ] Each screen has one loud word and one object. The incident page has two, because a possible attack must stand beside the verdict.
