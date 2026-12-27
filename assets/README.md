# Assets

Everything drawn for Palamedes: each object, each background, each headline, the finished scenes, the design canvas and the code that draws them. The rules for using them are in the [design system](../docs/DESIGN_SYSTEM.md).

<img src="previews/storyboard.jpg" alt="All eleven website scenes and two phone screens on one sheet" width="100%">

| Folder | What is in it |
|---|---|
| [`objects/`](objects) | 25 cutouts with a clear background, as WebP |
| [`objects/svg/`](objects/svg) | SVG originals of the 13 objects that began as vector drawings |
| [`logo/`](logo) | The Palamedes logo in every version, as SVG and PNG |
| [`elements/`](elements) | Wordmark, logo, red disc, drafting lines, crop marks, barcode and grain |
| [`words/`](words) | The headline of each scene on a clear background |
| [`backgrounds/`](backgrounds) | The empty ground of each scene, 2880 x 1800 |
| [`scenes/`](scenes) | Finished scenes, phone screens, console page and plates, at double size |
| [`scenes/html/`](scenes/html) | The same scenes as web pages. Open one in a browser. Every layer is a separate element, ready to animate. |
| [`previews/`](previews) | Smaller pictures used in the documents, and the catalogue sheets below |
| [`canvas/`](canvas) | Copy of the design canvas |
| [`web/`](web) | Smaller copies of the objects for the public website, made by `source/web_images.py` |
| [`fonts/`](fonts) | Anton, STIX Two Text and Grenze Gotisch, each with its licence |
| [`source/`](source) | The Python scripts that draw everything |
| [`film/`](film), [`first-draft/`](first-draft) | Earlier directions, kept for reference. Not the current look. |

## Logo

<img src="logo/social-preview.png" alt="Palamedes logo: a red circle and a blue circle overlap and form an eye, beside the name" width="100%">

The logo is called "the second look". Red is the first look: something is wrong. Blue is the second look, the replay. Where the two overlap, an eye opens.

| File | Use it for |
|---|---|
| `logo-light`, `logo-dark` | Symbol and name on a light or a dark ground |
| `logo-stacked-light`, `logo-stacked-dark` | The same with the name below, for narrow spaces |
| `mark-light`, `mark-dark` | The symbol alone |
| `...-mono-ink`, `...-mono-bone` | One colour only, for print, or on a red or blue ground |
| `favicon.svg`, `favicon.ico`, `apple-touch-icon.png` | Browser tab and phone icon. The pupil is larger here so it stays clear at 16 px. |
| `avatar.png` | Square profile picture |
| `social-preview.png` | 1280 x 640 banner for shared links |

- Leave empty space around it, at least as wide as the pupil.
- Red stays on top and blue below. Do not turn it, stretch it, add a shadow or change the colours.
- Under 48 px, use the favicon files.
- On a red or blue ground, use a one-colour version.

## Objects

<img src="previews/catalogue-objects.jpg" alt="Sheet of 25 objects with their file names" width="100%">

| File | What it is | Scene |
|---|---|---|
| `head`, `blind`, `ribbon` | Wrapped head, the blindfold as its own layer, and its loose end | 1, 11 |
| `coinA`, `coinB` | Coin with the blindfolded head, coin with a Greek pi. The Greek reads "Palamedes" and "look twice". | 2 |
| `mountain`, `flag` | The spike | 3 |
| `clock`, `hand` | Clock stopped at 10:14, and a spare red hand | 4 |
| `king`, `pawn` | The target and the accounts around it | 5 |
| `door`, `box1`, `box2` | Doorway with stairs, and two parcels | 6 |
| `tv`, `plug`, `eye` | Broken television, its cable, and the eye on its screen | 7 |
| `dominoes` | A run that has started to fall | 8 |
| `clapper`, `film` | Clapperboard, and a film strip with the earlier scenes in it | 9 |
| `kingred`, `caseback`, `casefront` | The caught king. Put it between the two halves of the glass case. | 10 |
| `eyes`, `die` | Paper strip with open eyes, and a die | 11 |

## Elements

<img src="previews/catalogue-elements.jpg" alt="Sheet of small graphic elements with their file names" width="100%">

The letters in the wordmark, logo and blackletter files are outlines, so no font is needed. `grain.png` is a tile: repeat it over a scene with `mix-blend-mode: overlay`.

## Words and backgrounds

<img src="previews/catalogue-words.jpg" alt="Sheet of eleven headlines" width="100%">

<img src="previews/catalogue-backgrounds.jpg" alt="Sheet of eleven empty backgrounds" width="100%">

The words are saved for mock-ups and video. On a web page, use real text with the font.

## Canvas

`canvas/` is a copy of the [design canvas](https://claude.ai/artifact/KydHkmSHHCLLdSzZD2cB7n) from 26 December 2026. The link is private until its owner shares it.

- `canvas.json` holds the layout and the motion notes for each scene.
- `S01` to `S11`, `P01`, `P05` and `C01` are the current scenes. `Main`, `Incidents`, `Incident`, `Repair`, `System` and `Phone` are the first draft.
- These pages need the canvas to run. To look at a scene without it, use `scenes/html/`. Pictures of the first draft are in `first-draft/screens/`.
- `files.json` says which file here stands behind each picture id on the canvas.

## Drawing it again

Needs Python 3 with `numpy`, `scipy`, `opencv-python`, `playwright` (with Chromium), `fonttools`, `brotli` and `pillow`.

```bash
python3 assets/source/boards.py       # scenes, backgrounds and words
python3 assets/source/boards.py S05   # one scene
python3 assets/source/elements.py     # small elements
python3 assets/source/obj.py          # objects that start as SVG
python3 assets/source/coin.py         # coins
python3 assets/source/logo.py         # logo
```

To move something in a scene, edit `source/scenes.py` and run `boards.py`.

**Be careful with `cut.py`.** It draws the head, cloth, chess pieces, mountain and eye, and it overwrites the files in `objects/`. A new run gives a slightly different head, king, mountain and grain. `kingred` and `eyes` were made from `king` and `eye` in one-off steps that were not saved, so no script draws them. For all of these, the picture file is the original.

## Licences

| What | Licence |
|---|---|
| Artwork, scenes and scripts | Made for this project, same [licence](../LICENSE.md) as the repository |
| Anton, STIX Two Text, Grenze Gotisch, Commissioner | SIL Open Font Licence 1.1. The licence text is beside each font. |
| `objects/archive/` | Nine early coins cut from a [Brooklyn Museum photo](https://www.brooklynmuseum.org/opencollection/archives/image/51611), listed with no known copyright restrictions. The current scenes do not use them. |
| GSAP | Not stored here. `first-draft/website/` loads it from a public server, under [its own licence](https://gsap.com/standard-license). |
