import math
from functools import lru_cache

HIP = (0, -112)
THIGH = 50
SHIN = 48
ANKLE = 14
BALL = (16, 14)
HEEL = (-11, 14)
STANCE = 0.6
HEEL_STRIKE = -18
TOE_OFF = 38
SPREAD = 15
SEAT_DROP = 48
MAX_REACH = 39.5


def ease(u):
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u)


def mix(a, b, u):
    return a + (b - a) * u


def turn(point, degrees):
    r = math.radians(degrees)
    x, y = point
    return x * math.cos(r) - y * math.sin(r), x * math.sin(r) + y * math.cos(r)


def curve(points, x):
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            return mix(y0, y1, ease((x - x0) / (x1 - x0)))
    return points[-1][1]


class Walk:
    def __init__(self, start, cycle, reach, steps, x0=0.0, scale=1.0, ground=((0, 0),), moving=False, first="far"):
        self.start, self.cycle, self.reach = start, cycle, reach
        self.x0, self.scale, self.ground, self.moving = x0, scale, ground, moving
        self.speed = 2 * reach / (STANCE * cycle)
        half = cycle / 2
        self.last = start + steps * half
        self.end = self.last + 2 * reach / self.speed
        self.lead = reach if moving else 0
        self.stop_x = x0 + self.speed * steps * half + self.lead
        second = "near" if first == "far" else "far"
        self.plants = {"near": [], "far": []}
        for n in range(-2 if moving else -1, steps + 1):
            x, strike, toe = x0 + self.speed * n * half + self.lead, HEEL_STRIKE, TOE_OFF
            if not moving and n <= 0:
                strike = 0
                x = x0
                if n < 0:
                    x, toe = x0 - SPREAD * scale, 0
            self.plants[first if n % 2 else second].append((start + n * half, x, strike, toe))
        self.trailing = second if steps % 2 else first
        self.plants[self.trailing].append((self.last + half, self.stop_x - SPREAD * scale, HEEL_STRIKE * 0.3, 0))

    def hip_x(self, t):
        if t < self.last:
            ramp = 2 * self.reach / self.speed
            if not self.moving and t < self.start + ramp:
                return self.x0 + self.reach * (max(0, t - self.start) / ramp) ** 2
            return self.x0 + self.lead - self.reach + self.speed * (t - self.start) if not self.moving else self.x0 + self.speed * (t - self.start)
        u = min(1.0, (t - self.last) / (self.end - self.last))
        return self.stop_x - self.reach * (1 - u) ** 2

    def phase(self, t):
        return (min(t, self.last + self.cycle / 2) - self.start) / self.cycle

    def activity(self, t):
        a = 1 - ease((t - self.last) / (self.end - self.last))
        return a if self.moving else a * ease((t - self.start) / (STANCE * self.cycle))

    def ankle(self, x, pitch, contact):
        cx, cy = turn(contact, pitch)
        return x + (contact[0] - cx) * self.scale, curve(self.ground, x) - cy * self.scale

    def foot(self, name, t):
        plants = self.plants[name]
        i = max([k for k, p in enumerate(plants) if p[0] <= t], default=0)
        t0, x, strike, toe = plants[i]
        p = (t - t0) / self.cycle
        if p < 0.12:
            pitch = strike * (1 - ease(p / 0.12))
            return (*self.ankle(x, pitch, HEEL), pitch)
        if i + 1 == len(plants) or p < 0.38:
            return (*self.ankle(x, 0, HEEL), 0)
        if p < STANCE:
            pitch = toe * ((p - 0.38) / (STANCE - 0.38)) ** 1.5
            return (*self.ankle(x, pitch, BALL), pitch)
        u = (p - STANCE) / (1 - STANCE)
        _, nx, strike, _ = plants[i + 1]
        ax, ay = self.ankle(x, toe, BALL)
        bx, by = self.ankle(nx, strike, HEEL)
        v = ease(u)
        lift = 11 * self.scale * math.sin(math.pi * u)
        return mix(ax, bx, v), mix(ay, by, v) - lift, mix(toe, strike, ease(u * 1.1))


def leg_angles(hip, ankle, pitch):
    dx, dy = ankle[0] - hip[0], ankle[1] - hip[1]
    d = min(math.hypot(dx, dy), THIGH + SHIN - 0.05)
    base = math.degrees(math.atan2(-dx, dy))
    bend = math.degrees(math.acos((THIGH**2 + d**2 - SHIN**2) / (2 * THIGH * d)))
    knee = math.degrees(math.acos((THIGH**2 + SHIN**2 - d**2) / (2 * THIGH * SHIN)))
    thigh = base - bend
    shin = 180 - knee
    return thigh, shin, pitch - thigh - shin


def set_legs(angles, feet, back, drop):
    for side, (fx, fy, pitch) in feet.items():
        angles["leg_" + side], angles["shin_" + side], angles["foot_" + side] = leg_angles(HIP, (fx + back, fy - drop), pitch)


def swing_arms(angles, walk, t):
    a, phase = walk.activity(t), walk.phase(t)
    swing = math.cos(2 * math.pi * phase)
    breath = (1 - a) * math.sin(t * 2.6)
    angles["arm_near"] = 30 * swing * a + 2 * breath
    angles["arm_far"] = -30 * swing * a - 2 * breath
    angles["forearm_near"] = -10 - a * (16 - 14 * swing)
    angles["forearm_far"] = -10 - a * (16 + 14 * swing)
    angles["head"] = a * 1.8 * math.cos(4 * math.pi * phase + 0.8) + breath
    return mix(0.4, 6.5 + 3 * math.cos(4 * math.pi * phase), a)


def is_blinking(actor, t):
    return any(b <= t < b + 0.13 for b in actor.get("blink", []))


def street_walk(actor):
    w, s = actor["walk"], actor["scale"]
    reach = w["stride"] * s / 2
    speed = 2 * reach / (STANCE * w["cycle"])
    steps = round((w["to"] - w["from"] - reach) / (speed * w["cycle"] / 2))
    return Walk(w["start"], w["cycle"], reach, steps, w["from"], s, actor["ground"], moving=True)


def street_pose(actor, t):
    walk, s, angles = street_walk(actor), actor["scale"], {}
    x = walk.hip_x(t)
    y = curve(actor["ground"], x)
    drop = swing_arms(angles, walk, t)
    feet = {}
    for side in ("near", "far"):
        fx, fy, pitch = walk.foot(side, t)
        feet[side] = ((fx - x) / s, (fy - y) / s, pitch)
    set_legs(angles, feet, 0, drop)
    if "wave" in actor:
        w = actor["wave"]
        up = ease((t - w["start"]) / 0.45) * ease((w["end"] - t) / 0.45)
        angles["arm_near"] = mix(angles["arm_near"], -84, up)
        angles["forearm_near"] = mix(angles["forearm_near"], -60 + 24 * math.sin((t - w["start"]) * 11), up)
        angles["head"] = mix(angles["head"], -5, up)
    return {"x": x, "y": y, "drop": drop, "back": 0, "face": 1, "lean": 0, "angles": angles,
            "closed": is_blinking(actor, t), "show": []}


@lru_cache
def indoor_walk(start, cycle, distance, first):
    steps = math.ceil(distance / (MAX_REACH * 2 / STANCE / 2))
    return Walk(start, cycle, distance * STANCE / steps, steps, first=first)


def acted_pose(actor, t):
    x, face, sit, trailing = actor["x"], -1 if actor["face"] == "left" else 1, 1.0 if actor.get("sitting") else 0.0, "far"
    current, lean, closed, show, moves = None, 0.0, is_blinking(actor, t), [], []
    for action in actor["actions"]:
        start = action["start"]
        kind = action["do"]
        if t < start and kind != "walk":
            continue
        u = ease((t - start) / action.get("duration", 1))
        if kind == "walk":
            distance = abs(action["to"] - x)
            walk = indoor_walk(start, action["cycle"], distance, trailing)
            if t < start:
                break
            current = (walk, x, 1 if action["to"] > x else -1) if t < walk.last + walk.cycle else None
            if current is None:
                x = action["to"]
                trailing = walk.trailing
        elif kind == "turn":
            face = mix(face, -face, u)
        elif kind == "stand":
            sit = 1 - u
        elif kind == "sit":
            sit = u
        else:
            moves.append((kind, action, t - start))
    angles = {}
    if current:
        walk, x0, direction = current
        d = walk.hip_x(t)
        x = x0 + direction * d
        drop = swing_arms(angles, walk, t)
        feet = {}
        for side in ("near", "far"):
            fx, fy, pitch = walk.foot(side, t)
            feet[side] = (fx - d, fy, pitch)
    else:
        breath = math.sin(t * 2.6)
        angles.update(arm_near=2 * breath, arm_far=-2 * breath, forearm_near=-10, forearm_far=-10, head=breath)
        drop = 0.4
        feet = {side: (-SPREAD if side == trailing else 0, -ANKLE, 0) for side in ("near", "far")}
    lean += 26 * math.sin(math.pi * sit)
    if sit > 0:
        rest = {"arm_near": -38, "forearm_near": -42, "arm_far": -34, "forearm_far": -40}
        for part, value in rest.items():
            angles[part] = mix(angles[part], value, sit)
    for kind, action, age in moves:
        left = action["end"] - t if "end" in action else 1e9
        u = ease(age / 0.4) * ease(left / 0.4)
        if left <= 0:
            continue
        if kind == "write":
            angles["arm_near"] = mix(angles["arm_near"], -38 + 3 * math.sin(age * 2.1), u)
            angles["forearm_near"] = mix(angles["forearm_near"], -44 + 5 * math.sin(age * 13), u)
            angles["head"] = mix(angles["head"], 9 + 2 * math.sin(age * 1.3), u)
            show.append("hand_pencil")
        elif kind == "carry":
            angles["arm_near"] = mix(angles["arm_near"], -24 + 0.25 * angles["arm_near"], u)
            angles["forearm_near"] = mix(angles["forearm_near"], -72, u)
            show.append("hand_letter")
        elif kind == "reach":
            angles["arm_near"] = mix(angles["arm_near"], -72, u)
            angles["forearm_near"] = mix(angles["forearm_near"], -6, u)
            lean += 7 * u
            angles["head"] = mix(angles["head"], 6, u)
        elif kind == "look_up":
            angles["head"] = mix(angles["head"], -14, u)
        elif kind == "sleep":
            angles["head"] = mix(angles["head"], 15 + 1.5 * math.sin(t * 1.6), ease(age / 1.5))
            closed = True
    set_legs(angles, feet, 50 * sit, drop + (SEAT_DROP - drop) * sit)
    return {"x": x, "y": 0, "drop": drop + (SEAT_DROP - drop) * sit, "back": -50 * sit, "face": face, "lean": lean,
            "angles": angles, "closed": closed, "show": show}


def pose(actor, t):
    return acted_pose(actor, t) if "actions" in actor else street_pose(actor, t)
