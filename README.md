<img src="animation.svg" alt="Boy with a backpack" width="120">

# animation

2D animation as code: SVG drawings moved by a Python script.

Needs `uv` and `ffmpeg`. Start `./ask.sh`, or:

```sh
uv run animate.py preview
uv run animate.py sheet
uv run animate.py sheet --start 1 --end 3 --count 12
uv run animate.py render
```

Results are written to `out/`. Scenes are described in `scenes.yaml`, drawings are in `art/` and can be edited in Inkscape.
