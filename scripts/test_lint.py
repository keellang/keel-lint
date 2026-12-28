#!/usr/bin/env python3
"""Standalone regression tests for keel-lint."""
import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parents[1]

def write_bytes(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)

def run_cmd(args, cwd=None, check=False):
    return subprocess.run(args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120, check=check)

LINT_SRC = (
    "record Point(x: Int, y: Int) {\n"
    "  fn total(self) = self.x + self.y\n"
    '  fn label(self) -> String = "p"\n'
    "}\n\n"
    "fn helper(x: Int) = x + 1\n"
    'fn pair() = (1, "é")\n'
    "fn nothing() { }\n"
    "fn origin() = Point(0, 0)\n"
    "fn pts() = [Point(1, 2)]\n"
    "fn tick() / Mut { }\n"
    'fn die() = panic("boom")\n\n'
    "pub fn main() -> Int / {} = helper(1) + pair().0 + origin().total() + pts().len\n"
)
LINT_EXPECT = {
    "total": ("method", "Int", ("fn total(self)", "fn total(self) -> Int")),
    "helper": ("fn", "Int", ("fn helper(x: Int)", "fn helper(x: Int) -> Int")),
    "pair": ("fn", "(Int, String)", ("fn pair()", "fn pair() -> (Int, String)")),
    "nothing": ("fn", "Unit", ("fn nothing()", "fn nothing() -> Unit")),
    "origin": ("fn", "Point", ("fn origin()", "fn origin() -> Point")),
    "pts": ("fn", "List[Point]", ("fn pts()", "fn pts() -> List[Point]")),
    "tick": ("fn", "Unit", ("fn tick()", "fn tick() -> Unit")),
    "die": ("fn", "Never", None),
}
def name_pos(text, name):
    i = text.index(f"fn {name}(") + 3
    line = text.count("\n", 0, i) + 1
    start = text.rfind("\n", 0, i) + 1
    return line, len(text[start:i].encode("utf-8")) + 1
def lint_project(root, src_bytes):
    write_bytes(os.path.join(root, "keel.toml"), b'[package]\nname = "lintapp"\nversion = "0.1.0"\n')
    main_p = os.path.join(root, "src", "main.keel")
    write_bytes(main_p, src_bytes)
    return main_p
def keel_lint(keel, root, *flags):
    return run_cmd([keel, "--project", root, *flags], cwd=root)
def suite_lint(keel):
    keel_tool = os.environ.get("KEEL_BIN") or shutil.which("keel") or shutil.which("keel.exe") or r"D:\projects\keel-lang\target\bootstrap\keel.exe"
    checks = 0
    with tempfile.TemporaryDirectory(prefix="keel_lint_") as tmp:
        root = os.path.realpath(tmp)
        proj = os.path.join(root, "p")
        main_p = lint_project(proj, LINT_SRC.encode("utf-8"))

        # help, and no rules enabled by default
        res = run_cmd([keel, "--help"], check=True)
        assert b"--strict-sigs" in res.stdout
        res = keel_lint(keel, proj)
        assert res.returncode == 0 and b"no rules enabled" in res.stdout, res.stdout
        res = keel_lint(keel, proj, "--fix")
        assert res.returncode != 0 and b"--strict-sigs" in res.stderr + res.stdout
        checks += 3

        # text diagnostics: file:line:col with the inferred type
        res = keel_lint(keel, proj, "--strict-sigs")
        out = res.stdout.decode("utf-8")
        assert res.returncode == 1, (res.returncode, out, res.stderr)
        for name, (kind, inferred, fix) in LINT_EXPECT.items():
            line, col = name_pos(LINT_SRC, name)
            want = f"src/main.keel:{line}:{col}: warning[W_STRICT_SIG]: {kind} '{name}' has no explicit return type (inferred: {inferred}"
            assert want in out, (want, out)
            assert ("; fixable with --fix)" in out.split(want)[1].split("\n")[0]) == (fix is not None), name
        assert "'main'" not in out and "'label'" not in out
        assert "lint: 8 finding(s), 7 fixable with --fix" in out, out
        checks += 1

        # JSON report
        res = keel_lint(keel, proj, "--strict-sigs", "--json")
        rep = json.loads(res.stdout.decode("utf-8"))
        assert res.returncode == 1 and rep["version"] == 1 and rep["rules"] == ["strict-sigs"]
        assert rep["fixed"] == 0 and rep["fixable"] == 7 and len(rep["diagnostics"]) == 8
        by_name = {d["name"]: d for d in rep["diagnostics"]}
        for name, (kind, inferred, fix) in LINT_EXPECT.items():
            d = by_name[name]
            line, col = name_pos(LINT_SRC, name)
            assert (d["file"], d["line"], d["column"]) == ("src/main.keel", line, col), d
            assert d["code"] == "W_STRICT_SIG" and d["severity"] == "warning" and d["kind"] == kind
            assert d["inferred"] == inferred and d["fixable"] == (fix is not None), d
        assert json.loads(keel_lint(keel, proj, "--json").stdout)["rules"] == []
        checks += 2
        before = open(main_p, "rb").read()
        assert before == LINT_SRC.encode("utf-8")  # reporting never writes

        # semantic baseline for --fix
        base = run_cmd([keel_tool, "run", "--eval", "--project", proj], cwd=proj, check=False)

        # --fix on LF and CRLF copies
        for eol in (b"\n", b"\r\n"):
            fx = os.path.join(root, "fix_" + ("lf" if eol == b"\n" else "crlf"))
            fx_main = lint_project(fx, LINT_SRC.encode("utf-8").replace(b"\n", eol))
            res = keel_lint(keel, fx, "--strict-sigs", "--fix")
            out = res.stdout.decode("utf-8")
            assert res.returncode == 1, (res.returncode, out, res.stderr)  # `die` cannot be fixed
            assert "fixed 7 signature(s)" in out, out
            assert "'die'" in out and out.count("warning[W_STRICT_SIG]") == 1, out
            after = open(fx_main, "rb").read()
            want = LINT_SRC
            for _, _, fix in LINT_EXPECT.values():
                if fix:
                    want = want.replace(fix[0], fix[1], 1)
            assert after == want.encode("utf-8").replace(b"\n", eol), after.decode("utf-8")
            if eol == b"\r\n":
                assert after.count(b"\n") == after.count(b"\r\n")
            assert os.listdir(os.path.join(fx, "src")) == ["main.keel"]
            # idempotent: nothing left to fix, file untouched, project still checks
            res = keel_lint(keel, fx, "--strict-sigs", "--fix")
            assert b"fixed" not in res.stdout and open(fx_main, "rb").read() == after
            res = keel_lint(keel, fx, "--strict-sigs", "--json")
            rep = json.loads(res.stdout.decode("utf-8"))
            assert [d["name"] for d in rep["diagnostics"]] == ["die"] and rep["fixable"] == 0
            run_cmd([keel_tool, "check", "--project", fx], cwd=fx, check=True)
            post = run_cmd([keel_tool, "run", "--eval", "--project", fx], cwd=fx, check=False)
            assert (post.returncode, post.stdout) == (base.returncode, base.stdout), (post.returncode, base.returncode)
            checks += 7

        # clean project passes
        clean = os.path.join(root, "clean")
        lint_project(clean, b"fn helper(x: Int) -> Int = x + 1\npub fn main() -> Int / {} = helper(1)\n")
        res = keel_lint(keel, clean, "--strict-sigs")
        assert res.returncode == 0 and b"strict-sigs clean" in res.stdout, res.stdout
        checks += 1

        # a project that does not check is an error, never linted or edited
        broken = os.path.join(root, "broken")
        broken_src = b"fn helper(x: Int) = x + 1\npub fn main() -> Int / {} = helper(\"s\")\n"
        broken_main = lint_project(broken, broken_src)
        res = keel_lint(keel, broken, "--strict-sigs", "--fix")
        assert res.returncode not in (0, 1) or b"E_" in res.stderr + res.stdout
        assert b"E_" in res.stderr + res.stdout and open(broken_main, "rb").read() == broken_src
        checks += 2

        # --fix never follows a symlink out of the project: nothing is written anywhere
        link = os.path.join(root, "link")
        outside = os.path.join(root, "outside_extra.keel")
        outside_src = b"fn helper() = 1\npub fn get() -> Int / {} = helper()\n"
        main_src = b"import module extra\nfn local() = 2\npub fn main() -> Int / {} = extra.get() + local()\n"
        link_main = lint_project(link, main_src)
        write_bytes(outside, outside_src)
        try:
            os.symlink(outside, os.path.join(link, "src", "extra.keel"))
        except (OSError, NotImplementedError):
            pass  # symlinks unavailable (unprivileged Windows): covered by unit tests
        else:
            res = keel_lint(keel, link, "--strict-sigs", "--fix")
            msg = (res.stdout + res.stderr).decode("utf-8", "replace")
            assert res.returncode not in (0,) and "refusing to edit" in msg, msg
            assert open(outside, "rb").read() == outside_src and open(link_main, "rb").read() == main_src
            checks += 2
    return checks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lint", required=True)
    ns = ap.parse_args()
    n = suite_lint(os.path.abspath(ns.lint))
    print(f"test_lint: {n} checks passed")

if __name__ == "__main__":
    main()
