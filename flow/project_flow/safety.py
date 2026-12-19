"""Deliberately small language: plain text files, single writers, one final sink."""

import hashlib
import json
import re
import stat
import unicodedata
from pathlib import Path


class Refusal(ValueError):
    pass


def check(condition, code="invalid_request"):
    if not condition:
        raise Refusal(code)


def unique(pairs):
    obj = dict(pairs)
    check(len(obj) == len(pairs), "duplicate_field")
    return obj


def text(s, limit=1024, *, file=False):
    check(isinstance(s, str) and (file or s.strip()) and len(s.encode()) <= limit, "bad_text")
    v = unicodedata.normalize("NFKC", s)
    check(
        not any(c not in "\t\n\r" and unicodedata.category(c) in ("Cc", "Cf", "Cs") for c in v)
        and not re.search(
            r"(?i)-----BEGIN .*PRIVATE KEY|(?:basic|bearer)\s+\S{6,}|://\S+@|"
            r"(?:password|passwd|pwd|api[-_ ]?key|token|cookie|authorization|secret|credential|private[-_ ]?key)[\s\x22\x27]*[:=]|"
            r"\b(?:sk-|gh[pousr]_|github_pat_|AKIA|glpat-|xox[baprs]-|AIza)[\w-]{8,}|"
            r"[\w.+-]{1,128}@[\w.-]{1,128}\.[a-z]{2,}|[a-z0-9_+/=-]{64,}",
            v,
        ),
        "sensitive_input",
    )
    return s


def brief(s, limit=320):
    try:
        return text(s, 4096)[:limit] if s else ""
    except ValueError:
        return "[withheld]"


def ident(s):
    check(isinstance(s, str) and re.fullmatch("[a-z][a-z0-9_-]{0,31}", s), "invalid_id")
    return s


def relative(s):
    text(s, 140)
    parts = s.split("/")
    check(len(parts) <= 8, "invalid_path")
    for name in parts:
        check(
            re.fullmatch("[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,63}", name)
            and not name.endswith(".")
            and not re.match(
                r"(?i)(aux|nul|prn|con|com\d|lpt\d|credentials?|auth|secrets?|id_rsa|AGENTS|CLAUDE|node_modules|__pycache__)(\.|$)",
                name,
            )
            and not name.lower().endswith((".pem", ".pfx", ".p12", ".key", ".env")),
            "invalid_path",
        )
    return s


def ordinary(p, directory=False):
    info = p.lstat()
    check(
        not (getattr(info, "st_file_attributes", 0) & 1024)
        and (
            stat.S_ISDIR(info.st_mode)
            if directory
            else stat.S_ISREG(info.st_mode) and info.st_nlink == 1
        ),
        "unsafe_file",
    )
    return info


def folder(s):
    check(isinstance(s, str) and not s.startswith(("//", "\\\\")), "bad_directory")
    p = Path(s)
    check(
        p.is_absolute()
        and p != p.parent
        and ".." not in p.parts
        and p.resolve(strict=True) == p
        and p != Path.home().resolve(),
        "bad_directory",
    )
    ordinary(p, True)
    return p


def policy(data, cwd, project):
    ident(project)
    src = data / "settings.json"
    check(ordinary(src).st_size <= 131072, "invalid_settings")
    config = json.loads(src.read_text("utf-8-sig"), object_pairs_hook=unique)
    check(
        config.keys() == {"version", "projects"}
        and config["version"] == 1
        and project in config["projects"]
        and len(config["projects"]) <= 16,
        "not_configured",
    )
    protected = [data.parent.parent if data.parent.name == "plugin-data" else data]
    for spec in config["projects"].values():
        for where in ("root", "stage"):
            path = folder(spec[where])
            check(
                all(not (path.is_relative_to(p) or p.is_relative_to(path)) for p in protected),
                "overlap",
            )
            protected.append(path)
    p = config["projects"][project]
    check(cwd and Path(cwd) == Path(p["root"]), "wrong_root")
    check(
        not p.keys()
        - {
            "root",
            "stage",
            "board",
            "routes",
            "parallel",
            "tries",
            "seconds",
            "seed",
            "context",
            "advice",
            "controls",
            "codex",
        },
        "invalid_settings",
    )
    ident(p["board"])
    check(all(type(p.get(k, False)) is bool for k in ("context", "advice")), "invalid_settings")
    for f, lo, hi in [("parallel", 1, 4), ("tries", 1, 3), ("seconds", 30, 3600)]:
        check(type(p[f]) is int and lo <= p[f] <= hi, "invalid_limit")
    check(isinstance(p["seed"], list) and len(p["seed"]) <= 96, "seed_limit")
    check(len(set(relative(x).lower() for x in p["seed"])) == len(p["seed"]), "duplicate_seed")
    check(0 < len(p["routes"]) <= 12, "no_routes")
    for name, r in p["routes"].items():
        ident(name)
        ident(r["profile"])
        check(
            r["engine"] in ("hermes", "codex")
            and r.keys() in ({"profile", "engine"}, {"profile", "engine", "provider", "model"}),
            "invalid_route",
        )
        if "provider" in r:
            check(
                r["engine"] == "hermes"
                and all(re.fullmatch("[a-zA-Z0-9_.:/-]{1,96}", r[k]) for k in ("model", "provider")),
                "invalid_model",
            )
    return p


def plan(p, goal, tasks):
    text(goal, 1200)
    check(isinstance(tasks, list) and 0 < len(tasks) <= 24, "task_limit")
    known, deps, writes = set(), set(), []
    for t in tasks:
        check(t.keys() == {"key", "goal", "check", "route", "needs", "writes"}, "task_fields")
        key = ident(t["key"])
        check(key not in known and t["route"] in p["routes"], "duplicate_or_route")
        if p["routes"][t["route"]]["engine"] == "codex":
            spec = p.get("codex")
            check(
                isinstance(spec, dict)
                and spec.keys() == {"binary", "sha256"}
                and Path(spec["binary"]).is_absolute()
                and re.fullmatch("[0-9a-f]{64}", spec["sha256"]),
                "codex_disabled",
            )
        text(t["goal"], 900)
        text(t["check"], 500)
        parents = t["needs"]
        check(
            isinstance(parents, list) and len(set(parents)) == len(parents) and set(parents) <= known,
            "not_topological",
        )
        known.add(key)
        deps.update(parents)
        check(isinstance(t["writes"], list) and len(t["writes"]) <= 16, "write_limit")
        writes.extend(relative(x).lower() for x in t["writes"])
    check(known - deps == {tasks[-1]["key"]}, "need_final_join")
    check(len(writes) <= 96 and len(writes) == len(set(writes)), "single_writer")
    mapping = {}
    for path in p["seed"] + [f for t in tasks for f in t["writes"]]:
        check(mapping.setdefault(path.lower(), path) == path, "path_case")
    check(not any(y.startswith(x + "/") for x in mapping for y in mapping), "file_directory_conflict")


def read(root, name):
    relative(name)
    ordinary(root, True)
    f = root / name
    for p in f.parents:
        if p == root:
            break
        ordinary(p, True)
    check(ordinary(f).st_size <= 131072, "file_limit")
    with f.open("rb") as stream:
        b = stream.read(131073)
    text(b.decode("utf8"), 131072, file=True)
    return b


def manifest(files):
    check(sum(map(len, files.values())) <= 2097152, "workspace_limit")
    return {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}


def seed(root, p):
    return {k: read(root, k) for k in p["seed"]}
