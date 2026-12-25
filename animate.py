import argparse
import copy
import io
import math
import os
import random
import subprocess
import xml.etree.ElementTree as ET
from functools import lru_cache
from multiprocessing import Pool
from pathlib import Path

import resvg_py
import yaml
from PIL import Image, ImageDraw

from rig import curve, ease, mix, pose, street_walk

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
NS = "http://www.w3.org/2000/svg"
G = f"{{{NS}}}g"
NIGHT = (0.26, 0.32, 0.56)
WORKERS = max(1, (os.cpu_count() or 2) - 2)
ET.register_namespace("", NS)


@lru_cache
def art(name):
    return ET.parse(ROOT / "art" / f"{name}.svg").getroot()


def by_id(node, name):
    return next(e for e in node.iter() if e.get("id") == name)


def spline(keys, t):
    if t <= keys[0][0]:
        return keys[0][1:]
    if t >= keys[-1][0]:
        return keys[-1][1:]
    i = next(k for k in range(len(keys) - 1) if t <= keys[k + 1][0])
    a, b = keys[i], keys[i + 1]
    span = b[0] - a[0]
    u = (t - a[0]) / span

    def slope(k, d):
        if k == 0 or k == len(keys) - 1 or keys[k][1:] in (keys[k - 1][1:], keys[k + 1][1:]):
            return 0
        return (keys[k + 1][d] - keys[k - 1][d]) / (keys[k + 1][0] - keys[k - 1][0])

    h = (2 * u**3 - 3 * u**2 + 1, u**3 - 2 * u**2 + u, 3 * u**2 - 2 * u**3, u**3 - u**2)
    return [h[0] * a[d] + h[1] * span * slope(i, d) + h[2] * b[d] + h[3] * span * slope(i + 1, d) for d in range(1, len(a))]


def tint(node, amount):
    if amount <= 0:
        return
    factor = [mix(1, n, amount) for n in NIGHT]
    for e in node.iter():
        for key in ("fill", "stroke"):
            value = e.get(key, "")
            if value.startswith("#") and len(value) == 7:
                rgb = (int(int(value[1 + 2 * i:3 + 2 * i], 16) * factor[i]) for i in range(3))
                e.set(key, "#%02x%02x%02x" % tuple(rgb))


def visible_flip(f):
    return math.copysign(max(abs(f), 0.3), f)


def apply_track(node, track, t):
    x = y = 0.0
    scale = 1.0
    if "path" in track:
        x, y, *rest = spline(track["path"], t)
        scale = rest[0] if rest else 1.0
    x += curve(track["x"], t) if "x" in track else 0
    y += curve(track["y"], t) if "y" in track else 0
    if "bob" in track:
        y += track["bob"][0] * scale * math.sin(2 * math.pi * t / track["bob"][1])
    scale *= curve(track["scale"], t) if "scale" in track else 1
    flip = visible_flip(curve(track["flip"], t)) if "flip" in track else 1
    angle = curve(track["rotate"], t) if "rotate" in track else 0
    if "swing" in track:
        size, period, shift = track["swing"]
        angle += size * math.sin(2 * math.pi * (t / period + shift))
    if any(k in track for k in ("path", "x", "y", "bob", "scale", "flip", "rotate", "swing")):
        px, py = (float(v) for v in node.get("data-pivot", "0,0").split(","))
        node.set("transform", f"{node.get('transform', '')} translate({x + px:.3f} {y + py:.3f}) "
                 f"scale({scale * flip:.5f} {scale:.5f}) rotate({angle:.3f}) translate({-px} {-py})")
    if "opacity" in track:
        node.set("opacity", f"{curve(track['opacity'], t):.4f}")
    if "twinkle" in track:
        period, shift = track["twinkle"]
        node.set("opacity", f"{0.7 + 0.3 * math.sin(2 * math.pi * (t / period + shift)):.4f}")
    if "width" in track:
        node.set("width", f"{curve(track['width'], t):.2f}")
    if "tint" in track:
        tint(node, curve(track["tint"], t))


def draw_actor(actor, t):
    p = pose(actor, t)
    p["face"] = visible_flip(p["face"])
    node = copy.deepcopy(by_id(art(actor["art"]), actor["art"]))
    parts = {e.get("id"): e for e in node.iter() if e.get("id")}
    for name in ("arm_far", "body", "torso", "head", "arm_near"):
        parts[name].set("transform", f"rotate({p['lean']:.3f} 0 -112)")
    for name, angle in p["angles"].items():
        part = parts[name]
        px, py = part.get("data-pivot").split(",")
        part.set("transform", f"{part.get('transform', '')} rotate({angle:.3f} {px} {py})")
    parts["eye_open"].set("opacity", "0" if p["closed"] else "1")
    parts["eye_closed"].set("opacity", "1" if p["closed"] else "0")
    for name in p["show"]:
        parts[name].set("opacity", "1")
    for name in actor.get("hide", []):
        parts[name].set("opacity", "0")
    s = actor["scale"]
    node.set("transform", f"translate({p['x'] + p['back'] * p['face'] * s:.3f} {p['y'] + p['drop'] * s:.3f}) scale({s * p['face']:.4f} {s})")
    group = ET.Element(G)
    if "clip_left" in actor:
        group.set("clip-path", f"url(#clip_{actor['name']})")
    ET.SubElement(group, f"{{{NS}}}ellipse", {
        "cx": f"{p['x']:.2f}", "cy": f"{p['y'] + 3:.2f}", "rx": str(52 * s), "ry": str(8 * s),
        "fill": "#2b2320", "opacity": "0.18"})
    group.append(node)
    return group


def draw_trail(trail, path, t):
    group = ET.Element(G)
    first = math.ceil(max(trail["start"], t - trail["life"]) * trail["rate"])
    last = math.floor(min(trail["end"], t) * trail["rate"])
    for n in range(first, last + 1):
        born = n / trail["rate"]
        age = (t - born) / trail["life"]
        x, y, s = spline(path, born)
        dice = random.Random(n)
        size = (0.5 + dice.random()) * mix(1.5, 3.2, min(1, s / 0.24)) * (1 - age)
        x += (dice.random() - 0.5) * 130 * s
        y += (dice.random() - 0.5) * 60 * s + 26 * age * age
        spark = 0.55 + 0.45 * math.sin(t * 14 + n)
        ET.SubElement(group, f"{{{NS}}}circle", {
            "cx": f"{x:.2f}", "cy": f"{y:.2f}", "r": f"{size:.2f}",
            "fill": dice.choice(["#ffe9a3", "#ffffff", "#ffd257"]), "opacity": f"{(1 - age) * spark:.3f}"})
    return group


def camera_path(scene, fps):
    c = scene["camera"]
    count = round(scene["duration"] * fps)
    if "keys" in c:
        keys = [[k[0], k[1], k[2], math.log(k[3])] for k in c["keys"]]
        return [(x, y, math.exp(z)) for x, y, z in (spline(keys, i / fps) for i in range(count))]
    walk = street_walk(next(a for a in scene["actors"] if a["name"] == c["follow"]))
    x, v, path = float(c["min"]), 0.0, []
    w, sub = 2 / c["delay"], 8
    dt = 1 / fps / sub
    for i in range(count):
        path.append(x)
        for k in range(sub):
            goal = min(c["max"], max(c["min"], walk.hip_x(i / fps + k * dt) - c["screen_x"]))
            v += (w * w * (goal - x) - 2 * w * v) * dt
            x += v * dt
    return path


def open_doors(scene, layer, t):
    for door in scene.get("doors", []):
        part = next((e for e in layer.iter() if e.get("id") == door["part"]), None)
        if part is not None:
            u = ease((t - door["start"]) / door["duration"])
            px, py = part.get("data-pivot").split(",")
            part.set("transform", f"translate({px} {py}) skewY({6 * u:.3f}) scale({mix(1, 0.15, u):.4f} 1) translate(-{px} -{py})")


def frame_svg(scene, size, t, camera):
    source = copy.deepcopy(art(scene["background"]))
    out = ET.Element(f"{{{NS}}}svg", {"viewBox": f"0 0 {size[0]} {size[1]}", "width": str(size[0]), "height": str(size[1])})
    defs = source.find(f"{{{NS}}}defs")
    out.append(defs)
    for actor in scene["actors"]:
        if "clip_left" in actor:
            clip = ET.SubElement(defs, f"{{{NS}}}clipPath", {"id": f"clip_{actor['name']}"})
            ET.SubElement(clip, f"{{{NS}}}rect", {"x": str(actor["clip_left"]), "y": "-500", "width": "20000", "height": "3000"})
    for prop in scene.get("props", []):
        extra = art(prop["art"])
        for e in extra.findall(f"{{{NS}}}defs"):
            defs.extend(copy.deepcopy(list(e)))
        by_id(source, prop["place"]).append(copy.deepcopy(by_id(extra, prop["art"])))
    for actor in scene["actors"]:
        if "place" in actor:
            by_id(source, actor["place"]).append(draw_actor(actor, t))
    tracks = scene.get("tracks", {})
    for trail in scene.get("trails", []):
        by_id(source, trail["place"]).append(draw_trail(trail, tracks[trail["follow"]]["path"], t))
    if tracks:
        parts = {e.get("id"): e for e in source.iter() if e.get("id")}
        for name, track in tracks.items():
            apply_track(parts[name], track, t)
    if isinstance(camera, tuple):
        cx, cy, zoom = camera
        world = ET.SubElement(out, G, {"transform": f"translate({size[0] / 2} {size[1] / 2}) scale({zoom:.5f}) translate({-cx:.4f} {-cy:.4f})"})
        for layer in source.findall(G):
            (out if layer.get("data-fixed") else world).append(layer)
        return ET.tostring(out, encoding="unicode")
    for layer in source.findall(G):
        if layer.get("id") == "layer_front":
            for actor in scene["actors"]:
                holder = ET.SubElement(out, G, {"transform": f"translate({-camera:.3f} 0)"})
                holder.append(draw_actor(actor, t))
        open_doors(scene, layer, t)
        shift = -camera * float(layer.get("data-depth")) + float(layer.get("data-drift", 0)) * t
        layer.set("transform", f"translate({shift:.3f} 0)")
        out.append(layer)
    return ET.tostring(out, encoding="unicode")


def draw(job):
    scene, size, t, camera, width = job
    return bytes(resvg_py.svg_to_bytes(svg_string=frame_svg(scene, size, t, camera), width=width))


def jobs(movie, scene, width):
    path = camera_path(scene, movie["fps"])
    return [(scene, movie["size"], i / movie["fps"], c, width) for i, c in enumerate(path)]


def video(movie, scene, width, name, crf, step=1):
    target = OUT / name
    encoder = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-c:v", "png", "-framerate", str(movie["fps"] / step),
         "-i", "-", "-c:v", "libx264", "-crf", str(crf), "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(target)],
        stdin=subprocess.PIPE)
    with Pool(WORKERS) as pool:
        for png in pool.imap(draw, jobs(movie, scene, width)[::step], chunksize=4):
            encoder.stdin.write(png)
    encoder.stdin.close()
    if encoder.wait():
        raise SystemExit("FAIL ffmpeg")
    print("ok", target)


def sheet(movie, scene, times, columns, name):
    every = jobs(movie, scene, 640)
    picks = [every[min(len(every) - 1, round(t * movie["fps"]))] for t in times]
    with Pool(WORKERS) as pool:
        images = [Image.open(io.BytesIO(p)).convert("RGB") for p in pool.map(draw, picks)]
    w, h = images[0].size
    page = Image.new("RGB", (w * columns, h * math.ceil(len(images) / columns)))
    for i, image in enumerate(images):
        ImageDraw.Draw(image).text((10, 8), f"{picks[i][2]:.2f}s", fill="white", stroke_fill="black", stroke_width=2, font_size=22)
        page.paste(image, (i % columns * w, i // columns * h))
    page.save(OUT / name)
    print("ok", OUT / name)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["preview", "sheet", "render"])
    parser.add_argument("--scene")
    parser.add_argument("--start", type=float, default=0)
    parser.add_argument("--end", type=float)
    parser.add_argument("--count", type=int, default=12)
    parser.add_argument("--times", help="comma separated seconds for sheet")
    args = parser.parse_args()
    movie = yaml.safe_load((ROOT / "scenes.yaml").read_text())
    OUT.mkdir(exist_ok=True)
    for scene in movie["scenes"]:
        if args.scene and scene["name"] != args.scene:
            continue
        if args.command == "sheet":
            end = args.end or scene["duration"]
            times = [float(v) for v in args.times.split(",")] if args.times else [
                mix(args.start, end, i / (args.count - 1)) for i in range(args.count)]
            sheet(movie, scene, times, 3, f"{scene['name']}_sheet.png")
        elif args.command == "preview":
            video(movie, scene, 960, f"{scene['name']}_preview.mp4", 23, 2)
        else:
            video(movie, scene, movie["size"][0], f"{scene['name']}.mp4", 17)


if __name__ == "__main__":
    main()
