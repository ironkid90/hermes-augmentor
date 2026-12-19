"""Isolated task directories. Never merge automatically into the user's checkout."""

from .safety import check, manifest, ordinary, read, seed


class Work:
    def inputs(self, t):
        files = seed(self.root, self.p)
        check(manifest(files) == self.s["seed"], "seed_changed")
        deps = set(t["needs"])
        for step in reversed(self.s["tasks"]):
            if step["key"] in deps:
                deps.update(step["needs"])
        for step in self.s["tasks"]:
            k = step["key"]
            if k in deps:
                ordinary(self.work(k).parent, True)
                expected = self.jobs[k]["accepted"]
                check(self.status(k) == "done", "reopened_parent")
                for path in step["writes"]:
                    b = read(self.work(k), path)
                    check(manifest({path: b})[path] == expected[path], "accepted_output_changed")
                    files[path] = b
        manifest(files)
        return files

    def prepare(self, t):
        k = t["key"]
        files = self.inputs(t)
        w = self.work(k)
        ordinary(w.parent, True)
        ordinary(w, True)
        for path, b in files.items():
            dest = w / path
            parent = w
            for part in path.split("/")[:-1]:
                parent = parent / part
                parent.mkdir(exist_ok=True)
                ordinary(parent, True)
            if dest.exists():
                check(read(w, path) == b, "dirty_input")
            else:
                with dest.open("xb") as f:
                    f.write(b)
        self.jobs[k]["inputs"] = manifest(files)
        self.review_files(t, initial=True)

    def review_files(self, t, initial=False, retry=False):
        k = t["key"]
        w = self.work(k)
        ordinary(w.parent, True)
        ordinary(w, True)
        inputs = self.jobs[k]["inputs"]
        paths = inputs.keys() | (set() if initial else set(t["writes"]))
        dirs = {s[:i] for s in paths for i, ch in enumerate(s) if ch == "/"}
        todo = [w]
        while todo:
            here = todo.pop()
            for child in here.iterdir():
                name = child.relative_to(w).as_posix()
                check(name in paths or name in dirs, "unexpected_file")
                ordinary(child, name in dirs)
                if name in dirs:
                    todo.append(child)
        actual = manifest(
            {
                name: read(w, name)
                for name in paths
                if not (retry and name in t["writes"] and not (w / name).exists())
            }
        )
        check(all(actual[f] == v for f, v in inputs.items() if f not in t["writes"]), "changed_input")
        return actual

    def proposal_files(self, t, content):
        import os
        import tempfile

        k = t["key"]
        w = self.work(k)
        self.prepare(t)
        manifest({**self.inputs(t), **content})
        for path, b in content.items():
            dest = w / path
            p = w
            for part in path.split("/")[:-1]:
                p = p / part
                p.mkdir(exist_ok=True)
                ordinary(p, True)
            if os.path.lexists(dest):
                check(path in self.jobs[k]["inputs"], "unexpected_file")
                ordinary(dest)
            with tempfile.NamedTemporaryFile(dir=p, delete=False) as f:
                f.write(b)
            os.replace(f.name, dest)
        self.review_files(t)
