"""Newer official releases of the apps install.sh builds or downloads itself, which dnf can't see.

Used by Settings → Apps. Each source is asked over the network (GitHub's API, Anthropic's apt index, telegram.org's
download redirect), so callers run check() in the background; a source that fails is named, never taken for "no update".

  python3 -m fw13.upstream        list: name, installed, version in install.sh, latest release
  python3 -m fw13.upstream test   self-check (offline)
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

HOME = os.path.expanduser("~")
# install.sh's pins: chezmoi's source is the whole repo and `chezmoi update` keeps it newest; install.sh's own clone next
INSTALL_SH = (os.path.join(HOME, ".local/share/chezmoi/install.sh"), os.path.join(HOME, ".local/share/fw13-hypr/install.sh"))
TIMEOUT = 15
CLAUDE_APT = "https://downloads.claude.ai/claude-desktop/apt/stable/dists/stable/main/binary-amd64/Packages"
TELEGRAM_DL = "https://telegram.org/dl/desktop/linux"
WINBOX_PAGE = "https://mikrotik.com/download/winbox"


def vkey(v):
    return tuple(int(n) for n in re.findall(r"\d+", v or ""))


def gh_token():
    """The GitHub CLI's token when you're logged in (`gh auth login`): 5000 API calls an hour instead of 60 per IP,
    which one Check now (9 calls) and a few Update… presses use up. Read from gh's output, never put in argv."""
    if not shutil.which("gh"):
        return None
    try:
        p = subprocess.run(["gh", "auth", "token", "--hostname", "github.com"], capture_output=True, text=True, timeout=5)
    except subprocess.TimeoutExpired:  # a locked keyring: go without
        return None
    return (p.stdout.strip() or None) if p.returncode == 0 else None


def _get(url, method="GET"):
    headers = {"User-Agent": "fw13-hypr"}
    token = gh_token() if url.startswith("https://api.github.com/") else None  # only GitHub's API gets it
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        return urllib.request.urlopen(urllib.request.Request(url, method=method, headers=headers), timeout=TIMEOUT)
    except urllib.error.HTTPError as e:
        if e.code in (403, 429) and e.headers.get("X-RateLimit-Remaining") == "0":
            reset = time.strftime("%H:%M", time.localtime(int(e.headers.get("X-RateLimit-Reset", "0"))))
            raise RuntimeError(f"GitHub's hourly limit is used up until {reset}"
                               + ("" if token else "; `gh auth login` raises it")) from None
        raise


def gh_release(repo):
    with _get(f"https://api.github.com/repos/{repo}/releases/latest") as r:
        return json.load(r)["tag_name"].lstrip("v")


def gh_tag(repo):
    """Newest x.y.z tag (Ghostty publishes tags, no GitHub releases)."""
    with _get(f"https://api.github.com/repos/{repo}/tags?per_page=30") as r:
        tags = [t["name"].lstrip("v") for t in json.load(r)]
    return max((t for t in tags if re.fullmatch(r"\d+(\.\d+)+", t)), key=vkey)


def apt_entry(text, package):
    """{field: value} of the highest Version of `package` in an apt Packages index."""
    entries = [dict(ln.split(": ", 1) for ln in block.splitlines() if ": " in ln) for block in text.split("\n\n")]
    return max((e for e in entries if e.get("Package") == package), key=lambda e: vkey(e.get("Version")))


def apt_version(text, package):
    return apt_entry(text, package)["Version"]


def update_argv(app, ver, sha, script):
    """install.sh run that updates one pinned app; version and sha256 come off the network, so check them. sha None:
    Ghostty, whose signature install.sh checks itself."""
    if not re.fullmatch(r"\d+(\.\d+)+", ver or "") or not (sha is None and app == "ghostty"
                                                           or re.fullmatch(r"[0-9a-f]{64}", sha or "")):
        raise ValueError(f"unexpected version or checksum for {app}")
    var = app.replace("-", "_").upper()
    return ["env", f"{var}_VERSION={ver}", *([f"{var}_SHA256={sha}"] if sha else []), "bash", script, f"--update={app}"]


def claude_desktop_entry():
    with _get(CLAUDE_APT) as r:
        e = apt_entry(r.read().decode(), "claude-desktop")
    return e.get("Version"), e.get("SHA256")


def gh_asset(repo, asset):
    """(version, sha256) of the latest release of `repo`, sha256 = GitHub's digest of asset `asset.format(v=version)`."""
    with _get(f"https://api.github.com/repos/{repo}/releases/latest") as r:
        rel = json.load(r)
    ver = rel["tag_name"].lstrip("v")
    digest = next(a.get("digest") or "" for a in rel["assets"] if a["name"] == asset.format(v=ver))
    return ver, digest.removeprefix("sha256:")


# package → (install.sh --update=<app>, () → (version, sha256)); Settings → Apps shows Update… for these
UPDATES = {
    "claude-desktop-official": ("claude-desktop", claude_desktop_entry),
    "obsidian-official": ("obsidian", lambda: gh_asset("obsidianmd/obsidian-releases", "obsidian_{v}_amd64.deb")),
    "ghostty-official": ("ghostty", lambda: (gh_tag("ghostty-org/ghostty"), None)),
    "dbeaver-ce": ("dbeaver", lambda: gh_asset("dbeaver/dbeaver", "dbeaver-ce-{v}-linux-x86_64.rpm")),
    **{a: (a, lambda a=a: gh_asset(f"storytold/{a}", a + "-{v}-linux-x86_64.rpm"))
       for a in ("deckcraft", "wordcraft", "gridcraft", "figcraft")},
}


def update(package):
    """argv for Settings → Apps → <app> → Update…; needs the network."""
    script = next((p for p in INSTALL_SH if os.path.exists(p)), None)
    if not script:
        raise FileNotFoundError("install.sh not found")
    app, latest = UPDATES[package]
    return update_argv(app, *latest(), script)


def claude_desktop():
    with _get(CLAUDE_APT) as r:
        return apt_version(r.read().decode(), "claude-desktop")


def telegram():
    """The version in telegram.org's download redirect, which is also what install.sh builds."""
    with _get(TELEGRAM_DL, "HEAD") as r:
        return re.search(r"-x64-([\d.]+)\.tar\.xz$", r.geturl()).group(1)


def winbox_version(html):
    return max(re.findall(r"/routeros/winbox/([\d.]+)/WinBox_Linux\.zip", html), key=vkey)


def winbox():
    """The newest WinBox_Linux.zip linked from MikroTik's download page."""
    with _get(WINBOX_PAGE) as r:
        return winbox_version(r.read().decode("utf-8", "replace"))


# (package or file that shows it's installed, name, install.sh pin variable or None = the installer takes the latest,
#  latest release)
SOURCES = (
    ("claude-desktop-official", "Claude Desktop", "CLAUDE_DESKTOP_VERSION", claude_desktop),
    ("telegram-desktop-official", "Telegram", None, telegram),
    ("ghostty-official", "Ghostty", "GHOSTTY_VERSION", lambda: gh_tag("ghostty-org/ghostty")),
    ("dbeaver-ce", "DBeaver", "DBEAVER_VERSION", lambda: gh_release("dbeaver/dbeaver")),
    ("deckcraft", "DeckCraft", "DECKCRAFT_VERSION", lambda: gh_release("storytold/deckcraft")),
    ("wordcraft", "WordCraft", "WORDCRAFT_VERSION", lambda: gh_release("storytold/wordcraft")),
    ("gridcraft", "GridCraft", "GRIDCRAFT_VERSION", lambda: gh_release("storytold/gridcraft")),
    ("figcraft", "FigCraft", "FIGCRAFT_VERSION", lambda: gh_release("storytold/figcraft")),
    ("obsidian-official", "Obsidian", "OBSIDIAN_VERSION", lambda: gh_release("obsidianmd/obsidian-releases")),
    ("/usr/local/bin/framework_tool", "framework_tool", "FWTOOL_VERSION",
     lambda: gh_release("FrameworkComputer/framework-system")),
    ("/opt/scrcpy", "scrcpy", "SCRCPY_VERSION", lambda: gh_release("Genymobile/scrcpy")),
    ("/opt/winbox", "WinBox", "WINBOX_VERSION", winbox),
)


def pins(text):
    """{VAR: version} from install.sh's `VAR="${VAR:-x}"` lines."""
    return {m[0]: m[2].lstrip("v") for m in re.findall(r'^(\w+)="\$\{(\w+):-([^}]*)\}"', text, re.M) if m[0] == m[1]}


def read_pins():
    for path in INSTALL_SH:
        try:
            with open(path) as f:
                return pins(f.read())
        except OSError:
            continue
    return {}


def installed(what, pin):
    """Installed version, None when not installed. shortcut: files outside rpm are taken to be at install.sh's pin
    (the installer re-downloads them whenever they don't match it); read their --version if that ever drifts."""
    if what.startswith("/"):
        return pin if os.path.exists(what) else None
    if not shutil.which("rpm"):
        return None
    p = subprocess.run(["rpm", "-q", "--qf", "%{VERSION}", what], capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else None


def verdict(name, have, pin, latest):
    """{name, installed, latest, target, note} when there is something newer than `have`, else None."""
    target = latest if pin is None else pin
    newer = vkey(latest) > vkey(have)
    if not newer and vkey(target) <= vkey(have):
        return None
    if vkey(target) > vkey(have):
        note = f"re-run the installer to update to {target}"
        if vkey(latest) > vkey(target):
            note += f" ({latest} is out, not in fw13-hypr yet)"
    else:
        note = f"{latest} is out; fw13-hypr still installs {target}, the installer will update it once it's bumped"
    return {"name": name, "installed": have, "latest": latest, "target": target, "note": note}


def still_newer(ups):
    """check()'s result without the apps installed at their latest since (Update… done); local, no network."""
    return {w: v for w, v in ups.items() if vkey(installed(w, v["target"]) or "") < vkey(v["latest"])}


def check():
    """({package or path: verdict} for every installed app with a newer release, [names that couldn't be checked]);
    needs the network."""
    pinned, out, failed = read_pins(), {}, []
    for what, name, var, latest in SOURCES:
        pin = pinned.get(var) if var else None
        have = installed(what, pin)
        if not have:
            continue
        try:
            v = verdict(name, have, pin, latest())
        except Exception:  # noqa: BLE001 — offline, rate-limited or a changed page
            failed.append(name)
            continue
        if v:
            out[what] = v
    return out, failed


def headline(n, pending, failed):
    """The Apps page's first line: "up to date" only when every check has finished and worked."""
    if n:
        return f"{n} app update{'s' if n != 1 else ''}"
    if pending:
        return "Checking for updates…"
    return "Couldn't check everything" if failed else "Apps are up to date"


def test():
    assert vkey("v1.10.2") > vkey("1.9.9") and vkey("2.37337.1") > vkey("1.17377.0")
    assert apt_version("Package: x\nVersion: 9\n\nPackage: claude-desktop\nVersion: 1.2.0\n\n"
                       "Package: claude-desktop\nVersion: 1.10.0\n", "claude-desktop") == "1.10.0"
    sha = "a" * 64
    argv = update_argv("claude-desktop", "3.1.0", sha, "/i.sh")
    assert argv[1:3] == ["CLAUDE_DESKTOP_VERSION=3.1.0", f"CLAUDE_DESKTOP_SHA256={sha}"] and argv[-2:] == ["/i.sh", "--update=claude-desktop"]
    assert update_argv("ghostty", "1.4.0", None, "/i.sh") == ["env", "GHOSTTY_VERSION=1.4.0", "bash", "/i.sh", "--update=ghostty"]
    for bad in (("dbeaver", "3.1.0; rm -rf ~", sha), ("dbeaver", "3.1.0", "zz"), ("dbeaver", "3.1.0", None), ("x", None, None)):
        try:
            update_argv(*bad, "/i.sh")
            raise AssertionError(bad)
        except ValueError:
            pass
    checkout_sh = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../../install.sh")
    if os.path.exists(checkout_sh):  # every app with a button is one install.sh's --update accepts
        allowed = re.search(r"^\s+(claude-desktop\|[\w|-]+)\) ;;$", open(checkout_sh).read(), re.M).group(1).split("|")
        assert sorted(a for a, _ in UPDATES.values()) == sorted(allowed), allowed
    assert pins('A="${A:-v0.6.6}"\nB="${C:-1}"\nGHOSTTY_VERSION="${GHOSTTY_VERSION:-1.3.1}"\n') == \
        {"A": "0.6.6", "GHOSTTY_VERSION": "1.3.1"}
    assert winbox_version('<a href="https://download.mikrotik.com/routeros/winbox/4.5/WinBox_Linux.zip">'
                          '<a href="/routeros/winbox/4.10/WinBox_Linux.zip"><a href="/winbox/9.9/WinBox.dmg">') == "4.10"
    assert verdict("x", "1.0", "1.0", "1.0") is None
    assert "re-run the installer to update to 7.3" in verdict("t", "7.2", None, "7.3")["note"]
    assert "not in fw13-hypr yet" in verdict("x", "1.0", "1.1", "1.2")["note"]
    assert "once it's bumped" in verdict("x", "1.1", "1.1", "1.2")["note"]
    assert verdict("x", "1.2", "1.1", "1.1") is None  # installed newer than the pin: nothing to do
    assert headline(0, False, []) == "Apps are up to date" and headline(2, True, ["x"]) == "2 app updates"
    assert headline(0, True, []) == "Checking for updates…" and headline(0, False, ["x"]) == "Couldn't check everything"
    global SOURCES
    real = SOURCES
    try:  # a source that fails is reported, not dropped
        SOURCES = (("/", "Broken", None, lambda: 1 / 0),)
        globals()["installed"], keep = (lambda _w, _p: "1.0"), installed
        assert check() == ({}, ["Broken"])
    finally:
        SOURCES, globals()["installed"] = real, keep
    gone = {"/nonexistent/fw13": {"target": "1.0", "latest": "1.1"}}
    assert still_newer(gone) == gone and still_newer({}) == {}
    checkout = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../../install.sh")  # run from the repo
    have = pins(open(checkout).read()) if os.path.exists(checkout) else read_pins()
    assert {v for _, _, v, _ in SOURCES if v} <= set(have) or not have, "a pin variable is gone"
    print("ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["test"]:
        test()
    else:
        ups, missed = check()
        for v in ups.values():
            print(f"{v['name']}: {v['installed']} → {v['latest']} ({v['note']})")
        if missed:
            print(f"Couldn't check: {', '.join(missed)}")
