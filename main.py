import asyncio
import json
import re
import random as r
import time
from pyscript import document, window

TIME_BUDGET = 25       # seconds before giving up
MAX_CLASSES = 120
MAX_NAME = 30
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]

busy = False
cancelled = False
RESULT = {"Class": {}, "Teacher": {}}
DIMS = (0, 0)
LIGHT = ["FFCDD2", "FFE0B2", "FFF9C4", "C8E6C9", "B2EBF2", "BBDEFB",
         "D1C4E9", "F8BBD0", "DCEDC8", "FFECB3", "B3E5FC", "E1BEE7"]
LEVEL_COL = {"Pre-Primary": "D81B60", "Primary": "EF6C00", "Middle": "00897B", "High": "5E35B1"}
SUBJ_COL = {}


class InputError(Exception):
    pass


def el(i):
    return document.getElementById(i)


def status(msg):
    el("status").textContent = msg      # textContent: never interpreted as HTML


def to_int(v, lo, hi, what):
    try:
        n = int(str(v).strip())
    except ValueError:
        raise InputError(f"{what}: please enter a whole number.")
    if not lo <= n <= hi:
        raise InputError(f"{what}: must be between {lo} and {hi}.")
    return n


def clean(s, what):
    s = " ".join(str(s).split())
    if not s:
        raise InputError(f"{what} can't be empty.")
    if len(s) > MAX_NAME:
        raise InputError(f"{what} is longer than {MAX_NAME} characters.")
    return s


# ---------- read + validate everything ----------
GRADES = ["Prep 1", "Prep 2"] + [str(i) for i in range(1, 13)]


DAY_KEYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "thr": 3, "fri": 4, "sat": 5}


def parse_days(text, who):
    """'All' (or blank) -> None. Otherwise a set of day numbers. Only the first 3 letters matter."""
    text = str(text).strip()
    if text.lower() in ("", "all", "all days", "everyday", "every day"):
        return None
    days_set = set()
    for part in text.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        if part.lower()[:3] not in DAY_KEYS:
            raise InputError(f"{who}: '{part[:20]}' is not a day. Use names like Monday, Wednesday, or All.")
        days_set.add(DAY_KEYS[part.lower()[:3]])
    return days_set or None


def parse(cfg):
    """Returns classes [(label, counts, D, P)], assign {(label, subject): teacher}, tcap {teacher: max/day}.
    A teacher name may be used in several subjects and levels: they are then one shared person."""
    classes, assign = [], {}
    canon, load, tcap, tslots, jobs = {}, {}, {}, {}, []
    av = {k.lower(): parse_days(v, f"Teacher '{k[:30]}' availability")
          for k, v in list(cfg.get("avail", {}).items())[:500]}

    for lv in cfg["levels"]:
        if not lv["include"]:
            continue
        name = lv["name"]
        if not lv["built"]:
            raise InputError(f"{name}: click 'Set up' and fill in the details (or untick Include).")
        D = to_int(lv["days"], 1, 6, f"{name}: days per week")
        P = to_int(lv["periods"], 1, 12, f"{name}: periods per day")
        M = to_int(lv["maxDay"], 1, P, f"{name}: max periods per teacher per day")
        cap = min(2, (P + 1) // 2)
        subs, seen_s = {}, set()

        for i, s in enumerate(lv["subjects"], 1):
            sn = clean(s["name"], f"{name}: subject {i} name")
            if sn.lower() in seen_s:
                raise InputError(f"{name}: subject '{sn}' is listed twice.")
            seen_s.add(sn.lower())
            pw = to_int(s["per_week"], 1, D * P, f"{name}/{sn} sessions per week")
            if pw > cap * D:
                raise InputError(f"{name}/{sn}: at most {cap * D} sessions a week fit (max {cap} per day).")
            nt = to_int(s["nteach"], 1, 20, f"{name}/{sn} number of teachers")
            raw = [clean(t, f"{name}/{sn} teacher name") for t in str(s["teachers"]).split(",") if t.strip()]
            if len(raw) != nt:
                raise InputError(f"{name}/{sn}: you said {nt} teacher(s) but listed {len(raw)} name(s).")
            names = [canon.setdefault(t.lower(), t) for t in raw]
            if len(set(names)) != len(names):
                raise InputError(f"{name}/{sn}: a teacher is listed twice in the same subject.")
            for t in names:
                load.setdefault(t, 0)
                tcap[t] = min(tcap.get(t, M), M)
                ok = av.get(t.lower())
                tslots.setdefault(t, set()).update((d, p) for d in range(D) if ok is None or d in ok for p in range(P))
            subs[sn] = (pw, names)

        total = sum(pw for pw, _ in subs.values())
        if total != D * P:
            raise InputError(f"{name}: sessions per week add up to {total}, but each class has {D * P} periods.")

        for g, n in lv["sections"]:
            g = to_int(g, 0, len(GRADES) - 1, f"{name} grade")
            n = to_int(n, 1, 10, f"{name} {GRADES[g]} sections")
            for k in range(n):
                label = f"{name} {GRADES[g]}-{chr(65 + k)}"
                classes.append((label, {sn: pw for sn, (pw, _) in subs.items()}, D, P))
                jobs += [(label, sn, pw, names) for sn, (pw, names) in subs.items()]

    if not classes:
        raise InputError("Include at least one level and set it up.")
    if len(classes) > MAX_CLASSES:
        raise InputError(f"Too many classes ({len(classes)}). The limit is {MAX_CLASSES}.")
    room = {}
    for t in load:
        if not tslots[t]:
            raise InputError(f"Teacher '{t}' isn't available on any day their classes run. Check their availability days.")
        room[t] = min(len(tslots[t]), tcap[t] * len({d for d, _ in tslots[t]}))
    for label, sn, pw, names in sorted(jobs, key=lambda j: -j[2]):
        t = min(names, key=lambda x: (load[x] + pw) / room[x])      # balance by capacity
        assign[(label, sn)] = t
        load[t] += pw
    for t, n in load.items():
        if n > room[t]:
            raise InputError(f"Teacher '{t}' would need {n} periods a week but can only take {room[t]} (days available and daily limit). Add more teachers or days.")
    tavail = {t: (av.get(t.lower()) or set(range(6))) for t in load}
    return classes, assign, tcap, tavail


# ---------- one random attempt (whole school at once) ----------
async def attempt(classes, assign, tcap, tavail):
    info = {l: (D, P) for l, _, D, P in classes}
    labels = list(info)
    maxD = max(D for D, _ in info.values())
    maxP = max(P for _, P in info.values())
    rem = {l: dict(c) for l, c, _, _ in classes}
    grid = {l: [[None] * P for _ in range(D)] for l, (D, P) in info.items()}
    busy_t, per_day = set(), {}

    for d in range(maxD):
        dayc = {l: {} for l in labels}
        for p in range(maxP):
            if cancelled:
                return "cancel"
            order = [l for l in labels if d < info[l][0] and p < info[l][1]]
            r.shuffle(order)
            for l in order:
                D, P = info[l]
                cap = min(2, (P + 1) // 2)
                left = D * P - (d * P + p)
                prev = grid[l][d][p - 1] if p else None
                cands = []
                for s, n in rem[l].items():
                    if n <= 0 or s == prev or dayc[l].get(s, 0) >= cap:
                        continue
                    t = assign[(l, s)]
                    if d not in tavail[t] or (t, d, p) in busy_t or per_day.get((t, d), 0) >= tcap[t]:
                        continue
                    cands.append(s)
                if not cands:
                    return None
                s = max(cands, key=lambda x: rem[l][x] / left + r.random() * 0.4)
                t = assign[(l, s)]
                grid[l][d][p] = s
                rem[l][s] -= 1
                dayc[l][s] = dayc[l].get(s, 0) + 1
                busy_t.add((t, d, p))
                per_day[(t, d)] = per_day.get((t, d), 0) + 1
            el("bar").value = (d * maxP + p + 1) * 100 // (maxD * maxP)
            await asyncio.sleep(0)
    return grid


def verify(grid, classes, assign, tcap, tavail):
    seen, per_day = set(), {}
    for l, counts, D, P in classes:
        cap = min(2, (P + 1) // 2)
        flat = [x for row in grid[l] for x in row]
        if any(flat.count(s) != n for s, n in counts.items()):
            return False
        for d in range(D):
            for p in range(P):
                s = grid[l][d][p]
                if (p and grid[l][d][p - 1] == s) or grid[l][d].count(s) > cap:
                    return False
                t = assign[(l, s)]
                if d not in tavail[t] or (t, d, p) in seen:
                    return False
                seen.add((t, d, p))
                per_day[(t, d)] = per_day.get((t, d), 0) + 1
    return all(n <= tcap[t] for (t, d), n in per_day.items())


def shared_notice(classes, assign):
    roles = {}
    for l, counts, D, P in classes:
        lv = level_of(l) or "?"
        for s in counts:
            roles.setdefault(assign[(l, s)], set()).add(f"{lv} {s}")
    lines = []
    shared = [f"{t}: {', '.join(sorted(v))}" for t, v in sorted(roles.items()) if len(v) > 1]
    if shared:
        lines.append("Shared teachers (one person teaching several subjects or levels):")
        lines += ["  \u2022 " + x for x in shared]
    groups = {}
    for t in roles:
        groups.setdefault(re.sub(r"[^a-z0-9]", "", t.lower()), []).append(t)
    alike = [" / ".join(sorted(g)) for g in groups.values() if len(g) > 1]
    if alike:
        lines.append("Check the spelling: these names look alike but are treated as different people:")
        lines += ["  \u2022 " + x for x in alike]
    return "\n".join(lines)


def set_busy(on):
    global busy
    busy = on
    el("generateBtn").disabled = on
    el("cancelBtn").disabled = not on
    el("bar").hidden = not on


# ---------- buttons ----------
def cancel(event=None):
    global cancelled
    cancelled = True


async def generate(event=None):
    global cancelled, RESULT, SUBJ_COL
    if busy:
        return
    set_busy(True)
    cancelled = False
    el("results").hidden = True
    el("notice").textContent = ""
    el("bar").value = 0
    try:
        window.collect()
        classes, assign, tcap, tavail = parse(json.loads(el("cfg").value))
        deadline = time.perf_counter() + TIME_BUDGET
        n, grid = 0, None
        while grid is None:
            n += 1
            status(f"Building timetables for {len(classes)} classes... attempt {n}")
            await asyncio.sleep(0)
            grid = await attempt(classes, assign, tcap, tavail)
            if grid == "cancel":
                status("Cancelled.")
                return
            if grid is None and time.perf_counter() > deadline:
                status("Couldn't find a timetable in time. Try more teachers, fewer periods per teacher, or fewer sections.")
                return
        if not verify(grid, classes, assign, tcap, tavail):
            status("Internal check failed. Please click Generate again.")
            return

        tdim = {}
        for l, counts, D, P in classes:
            for s in counts:
                t = assign[(l, s)]
                a, b = tdim.get(t, (0, 0))
                tdim[t] = (max(a, D), max(b, P))
        teachers = {t: [[""] * P for _ in range(D)] for t, (D, P) in tdim.items()}
        for l, counts, D, P in classes:
            for d in range(D):
                for p in range(P):
                    s = grid[l][d][p]
                    teachers[assign[(l, s)]][d][p] = f"{l} \u00b7 {s}"

        RESULT = {"Class": grid, "Teacher": teachers}
        SUBJ_COL = {s: LIGHT[i % len(LIGHT)] for i, s in enumerate(sorted({s for _, c, _, _ in classes for s in c}))}
        status(f"Done: {len(grid)} class timetables and {len(teachers)} teacher timetables.")
        el("notice").textContent = shared_notice(classes, assign)
        el("kind").value = "Class"
        on_kind()
        el("results").hidden = False
    except InputError as e:
        status(str(e))
    except Exception as e:
        status(f"Unexpected error: {e}")
    finally:
        set_busy(False)


def on_kind(event=None):
    sel = el("item")
    sel.replaceChildren()
    for name in sorted(RESULT[el("kind").value]):
        o = document.createElement("option")
        o.textContent = name
        sel.appendChild(o)
    show()


def level_of(text):
    label = text.split(" \u00b7 ")[0]
    for k in LEVEL_COL:
        if label.startswith(k + " "):
            return k
    return None


def title_col(name, data):
    lv = level_of(name)
    if not lv:
        lv = level_of(next((c for row in data for c in row if c), ""))
    return LEVEL_COL.get(lv, "4A4A4A")


def fill_of(text):
    return SUBJ_COL.get(text.split(" \u00b7 ")[-1], "F5F5F5")


def show(event=None):
    item = el("item").value
    data = RESULT[el("kind").value].get(item)
    box = el("table")
    box.replaceChildren()
    if not data:
        return
    D, P = len(data), len(data[0])

    def cell(tag, text, bg, fg):
        c = document.createElement(tag)
        c.textContent = text
        c.style.backgroundColor = "#" + bg
        c.style.color = fg
        return c

    tbl = document.createElement("table")
    head = document.createElement("tr")
    head.appendChild(cell("th", item, title_col(item, data), "#fff"))
    for p in range(P):
        head.appendChild(cell("th", f"Period {p + 1}", "263238", "#fff"))
    tbl.appendChild(head)
    for d in range(D):
        row = document.createElement("tr")
        row.appendChild(cell("th", DAY_NAMES[d], "455A64", "#fff"))
        for p in range(P):
            text = data[d][p]
            row.appendChild(cell("td", text or "\u2014", fill_of(text), "#222"))
        tbl.appendChild(row)
    box.appendChild(tbl)


def export_xlsx(event=None):
    if not RESULT["Class"]:
        status("Generate the timetables first, then export.")
        return
    sheets = {}
    for kind, title in (("Class", "Classes"), ("Teacher", "Teachers")):
        blocks = []
        for name in sorted(RESULT[kind]):
            data = RESULT[kind][name]
            D, P = len(data), len(data[0])
            rows = [[[DAY_NAMES[d], "455A64"]] +
                    [[data[d][p] or "\u2014", fill_of(data[d][p])] for p in range(P)] for d in range(D)]
            blocks.append({"name": name, "color": title_col(name, data),
                           "header": [""] + [f"Period {p + 1}" for p in range(P)], "rows": rows})
        sheets[title] = blocks
    window.exportXlsx(json.dumps(sheets))