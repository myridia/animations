# animation - Agents7 notes

2D animation as code. SVG drawings are moved by `animate.py`, drawn with `resvg`, encoded with FFmpeg.

## Structure
- `scenes.yaml` - size, fps, scenes: actors, walk, wave, blink, doors, camera
- `art/boy.svg` - side view, facing right, feet at y=0; every limb is a group with an id and `data-pivot`
- `art/street.svg` - direct child groups are layers; `data-depth` is the parallax factor, `data-drift` is px/s
- `art/condo_street.svg` - street, 8-floor condominium with open apartment on floor 3, sky, sun, moon, stars; `child_place`, `santa_place`, `trail_place` are empty groups filled by the script
- `art/santa.svg` - sleigh, two reindeer, Santa; facing right
- `rig.py` - walking, sitting, writing, carrying; leg and arm angles
- `animate.py` - `sheet`, `preview`, `render`
- `out/` - generated, not in git

## Rules
- Exception agreed by Master on 2026-12-25: Agent7 may run `animate.py` in this project to look at its own frames.
- Agent7 checks still images (`sheet`); Master judges the motion in the preview.
- Keep group ids and `data-pivot` when editing in Inkscape; the script finds the parts by them.
- Actors are drawn just before `layer_front`.
- Feet are planned as fixed ground positions, legs follow from them, so planted feet do not slide. A `stride` above about 84 or a steep `ground` slope puts the foot out of reach.
- Two scene kinds: street scene (`walk`, camera `follow`) and acted scene (`actions`, `tracks`, camera `keys` = time, x, y, zoom).
- `tracks` move any SVG id: `path`, `x`, `y`, `scale`, `flip`, `rotate`, `swing`, `bob`, `opacity`, `twinkle`, `width`, `tint` (0 day, 1 night).
- `tint` changes only `#rrggbb` fills and strokes, not gradients.
- Handwriting uses the font Z003 (package `fonts-urw-base35`).
