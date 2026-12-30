"""Find who speaks each field text by decoding FF9 PC event scripts (.eb).

Usage: python3 -I eb_speakers.py <p0data7.bin> <memoria src> <hades-workshop/Source> <out dir>

Field maps and the world map (text zone 68) are both read. For every window opcode (WindowSync/Async 0x1F/0x20, WindowSyncEx/AsyncEx 0x95/0x96) we record
the text id and the talker entry; the talker's model (SetModel 0x2F) names the character.
Field map -> script name comes from Memoria FF9DBAll.EventDB, map -> text zone from
EventEngineUtils.eventIDToMESID. Opcode/expression/model tables come from Hades Workshop
(GPL reference; only read at run time, not copied into this repo).
Writes speakers.csv: zone, msg, map, script, entry, model, model_desc, op.
"""
import csv, os, re, struct, sys, collections
import UnityPy

STR = r'L"((?:[^"\\]|\\.)*)"'


def load_hw(src):
    db = open(os.path.join(src, "Database_Script.cpp"), encoding="utf-8", errors="replace").read()
    ops = {}
    pat = re.compile(r'\{\s*(0x[0-9A-Fa-f]+),\s*\{\s*0x[0-9A-Fa-f]+,\s*' + STR + r',\s*L"(?:[^"\\]|\\.)*",\s*'
                     r'(true|false),\s*(-?\d+),\s*(?:new uint8_t\[\d+\]\{([^}]*)\}|NULL)', re.S)
    for m in pat.finditer(db):
        code = int(m.group(1), 16)
        lens = [int(x) for x in m.group(5).split(",")] if m.group(5) else []
        ops[code] = (m.group(2), m.group(3) == "true", int(m.group(4)), lens)
    start = db.index("vector<VariableOperation> VarOpList")
    end = db.index("};", start)
    varops = [int(m.group(1)) for m in re.finditer(r'\{\s*(-?\d+),\s*' + STR + r',\s*' + STR + r'\s*\}', db[start:end])]
    res = open(os.path.join(src, "Database_Resource.cpp"), encoding="utf-8", errors="replace").read()
    models = {}
    for m in re.finditer(r'\{\s*(\d+),\s*\d+,\s*\d+,\s*\d+,\s*' + STR + r',\s*' + STR + r'\s*\}', res):
        models[int(m.group(1))] = (m.group(2), m.group(3))
    return ops, varops, models


def load_memoria(src):
    ev = open(os.path.join(src, "Assembly-CSharp/Global/ff9/FF9DBAll.Events.cs"), encoding="utf-8").read()
    event_db = {int(a): b.lower() for a, b in re.findall(r'\{\s*(\d+),\s*"(EVT_[^"]+)"\s*\}', ev)}
    ut = open(os.path.join(src, "Assembly-CSharp/Global/Event/Engine/EventEngineUtils.cs"), encoding="utf-8").read()
    s = ut.index("eventIDToMESID")
    body = ut[s:ut.index("};", s)]
    mes = {int(a): int(b) for a, b in re.findall(r'\{\s*(\d+),\s*(\d+)\s*\}', body)}
    return event_db, mes


class Decoder:
    def __init__(self, ops, varops):
        self.ops, self.varops = ops, varops

    def read_arg(self, b, p, size, is_var):
        """Return (value or None, new position)."""
        if not is_var:
            v = int.from_bytes(b[p:p + size], "little")
            return v, p + size
        start = p
        code = b[p]; p += 1
        t = self.varops[code] if code < len(self.varops) else -1
        const = None
        while t != -1:
            if t in (3, 5) or 10 <= t < 20:
                if t == 5:
                    const = b[p]
                p += 1
            elif t == 6 or 20 <= t < 30 or t == 55:
                if t == 6:
                    const = struct.unpack_from("<h", b, p)[0]
                p += 2
            elif t == 7:
                p += 4
            elif t == 60:
                p += 3
            code = b[p]; p += 1
            t = self.varops[code] if code < len(self.varops) else -1
        simple = p - start <= 4 and const is not None
        return (const if simple else None), p

    def ops_in(self, b, p, end):
        """Yield (opcode, [arg values]) for the byte range."""
        while p < end:
            op = 0
            while b[p] == 0xFF:
                op += 0x100; p += 1
            op += b[p]; p += 1
            args = []
            if op == 0x06:
                n = b[p]; p += 1 + 2 + n * 4
            elif op == 0x0B:
                n = b[p]; p += 1 + 2 + 2 + n * 2
            elif op == 0x0D:
                n = struct.unpack_from("<H", b, p)[0]; p += 2 + 2 + 2 + n * 2
            elif op == 0x29:
                flag = b[p]; n = b[p + 1]; p += 2
                for i in range(n):
                    _, p = self.read_arg(b, p, 4, bool(flag & (1 << i)))
            else:
                if op not in self.ops:
                    raise ValueError(f"unknown opcode {op:#x} at {p}")
                _, vararg, amount, lens = self.ops[op]
                if vararg:
                    flag = b[p]; p += 1
                    for i in range(amount):
                        v, p = self.read_arg(b, p, lens[i], bool(flag & (1 << i)))
                        args.append(v)
                else:
                    for i in range(amount):
                        v, p = self.read_arg(b, p, lens[i], op == 0x05)
                        args.append(v)
            yield op, args


def parse_eb(b):
    entry_count = b[3]
    base = 128
    entries = []
    for i in range(entry_count):
        off, size = struct.unpack_from("<HH", b, base + i * 8)
        entries.append((off, size))
    out = []
    for i, (off, size) in enumerate(entries):
        if size == 0:
            out.append(None); continue
        p = base + off
        nfunc = b[p + 1]
        fpos = p + 2
        funcs = [struct.unpack_from("<HH", b, fpos + j * 4) for j in range(nfunc)]
        ranges = []
        for j, (ftype, fp) in enumerate(funcs):
            fend = funcs[j + 1][1] if j + 1 < nfunc else size - fp - 2 + fp
            ranges.append((ftype, fpos + fp, fpos + fend))
        out.append(ranges)
    return out


def main(bundle, memsrc, hwsrc, out):
    ops, varops, models = load_hw(hwsrc)
    event_db, mes = load_memoria(memsrc)
    dec = Decoder(ops, varops)
    env = UnityPy.load(bundle)
    scripts = {}
    for path, obj in env.container.items():
        m = re.search(r"/eventbinary/(?:field|world)/us/(evt_[^/]+)\.eb\.bytes$", path)
        if m:
            d = obj.read()
            raw = d.m_Script
            scripts[m.group(1)] = raw.encode("utf-8", "surrogateescape") if isinstance(raw, str) else bytes(raw)
    rows, errors = [], collections.Counter()
    for map_no, name in sorted(event_db.items()):
        if name not in scripts or map_no not in mes:
            errors["missing"] += 1; continue
        b = scripts[name]
        try:
            ents = parse_eb(b)
        except Exception:
            errors["header"] += 1; continue
        model_of, windows = {}, []
        for ei, ranges in enumerate(ents):
            if not ranges:
                continue
            for ftype, s, e in ranges:
                try:
                    for op, args in dec.ops_in(b, s, e):
                        if op == 0x2F and args and args[0] is not None and ei not in model_of:
                            model_of[ei] = args[0]
                        elif op in (0x1F, 0x20) and len(args) == 3:
                            windows.append((ei, args[2], op, ftype))
                        elif op in (0x95, 0x96) and len(args) == 4:
                            talker = args[0]
                            if talker == 255:
                                talker = ei
                            windows.append((talker, args[3], op, ftype))
                except Exception as ex:
                    errors["decode"] += 1
        for talker, text_id, op, ftype in windows:
            if text_id is None:
                errors["dyn_text"] += 1; continue
            model = model_of.get(talker) if talker is not None else None
            mname, mdesc = models.get(model, ("", "")) if model is not None else ("", "")
            if talker == 250:
                mdesc = "(player character)"
            rows.append(dict(zone=mes[map_no], msg=text_id, map=map_no, script=name, entry=talker,
                             model=mname, model_desc=mdesc, op=f"{op:#x}", func=ftype))
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "speakers.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    print("scripts", len(scripts), "maps", len(event_db), "window refs", len(rows), dict(errors))


if __name__ == "__main__":
    main(*sys.argv[1:5])
