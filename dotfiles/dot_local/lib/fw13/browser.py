"""The web browser SUPER+B and links open: Google Chrome or Chromium, picked in Settings → My Framework (store `browser`).

  fw-browser [url…]                                 → execs the chosen browser
  python3 -m fw13.browser --set chrome|chromium     choose it (install.sh, after you picked one there)
  python3 -m fw13.browser test                      self-check
"""
import os
import shutil
import sys

from . import store

# id → (label, program, desktop id, package)
BROWSERS = {"chromium": ("Chromium", "chromium-browser", "chromium-browser.desktop", "chromium"),
            "chrome": ("Google Chrome", "google-chrome-stable", "google-chrome.desktop", "google-chrome-stable")}
CHECKOUTS = [os.path.expanduser(p) for p in ("~/.local/share/chezmoi", "~/.local/share/fw13-hypr")]


def installed():
    """[(id, label, is_installed)] in a fixed order, for the Settings combo."""
    return [(k, b[0], shutil.which(b[1]) is not None) for k, b in BROWSERS.items()]


def current():
    """The chosen browser if it's installed, else the first installed one (Chromium first: what older setups had),
    else None."""
    have = [k for k, _label, ok in installed() if ok]
    chosen = store.get("browser")
    return chosen if chosen in have else have[0] if have else None


def desktop_ids():
    """Desktop ids for web links, the current browser first."""
    cur = current()
    return [BROWSERS[k][2] for k in sorted(BROWSERS, key=lambda k: k != cur)]


def repoint(text, new, types):
    """mimeapps.list `text` with [Default Applications] lines of `types` that name one of our browsers set to `new`.
    A default naming any other browser is the user's and stays."""
    ours = {b[2] for b in BROWSERS.values()}
    out, group = [], None
    for line in text.splitlines(keepends=True):
        s = line.strip()
        if s.startswith("["):
            group = s
        key, sep, val = s.partition("=")
        if group == "[Default Applications]" and sep and key.strip() in types and val.split(";")[0].strip() in ours:
            line = f"{key.strip()}={new}\n"
        out.append(line)
    return "".join(out)


def choose(bid):
    """Make `bid` the browser for SUPER+B and web links. ValueError if it's unknown or not installed."""
    if bid not in BROWSERS or not shutil.which(BROWSERS[bid][1]):
        raise ValueError(f"{bid} isn't installed")
    from . import defaultapps  # it imports this module
    store.set("browser", bid)
    path = os.path.realpath(defaultapps.USER_MIMEAPPS)  # a link stays a link
    text = defaultapps.read(path)
    if text is not None:
        new = repoint(text, BROWSERS[bid][2], defaultapps.WEB)
        if new != text:
            defaultapps.write(path, new)
    defaultapps.set_defaults()


def install_script(bid):
    """bash for fw-term: install the browser with dnf, which lists it and asks first. None if Chrome's repo file isn't
    in a checkout."""
    pkg = BROWSERS[bid][3]
    cmd = f"sudo dnf install --setopt=install_weak_deps=False {pkg}"
    if bid != "chrome":
        return cmd
    for d in CHECKOUTS:
        repo = os.path.join(d, "repos/google-chrome.repo")
        if os.path.isfile(repo):
            return f"sudo install -m 0644 '{repo}' /etc/yum.repos.d/google-chrome.repo && {cmd}"
    return None


def test():
    web = ["text/html", "x-scheme-handler/http"]
    src = ("[Default Applications]\ntext/html=chromium-browser.desktop\nx-scheme-handler/http=firefox.desktop\n"
           "image/png=chromium-browser.desktop\n[Added Associations]\ntext/html=chromium-browser.desktop;\n")
    want = src.replace("text/html=chromium-browser.desktop\n", "text/html=google-chrome.desktop\n")
    assert repoint(src, "google-chrome.desktop", web) == want
    real_which, real_get = shutil.which, store.get
    try:
        for have, chosen, expect in (({"chromium-browser", "google-chrome-stable"}, "chrome", "chrome"),
                                     ({"chromium-browser", "google-chrome-stable"}, None, "chromium"),
                                     ({"chromium-browser"}, "chrome", "chromium"),
                                     ({"google-chrome-stable"}, None, "chrome"), (set(), "chrome", None)):
            shutil.which = lambda p, have=have: p if p in have else None
            store.get = lambda _k, chosen=chosen: chosen
            assert current() == expect, (have, chosen, current())
        shutil.which, store.get = (lambda p: p), (lambda _k: "chrome")
        assert desktop_ids() == ["google-chrome.desktop", "chromium-browser.desktop"]
    finally:
        shutil.which, store.get = real_which, real_get
    print("ok")


def main(args):
    if args == ["test"]:
        test()
        return 0
    if len(args) == 2 and args[0] == "--set":
        try:
            choose(args[1])
        except (OSError, ValueError) as e:
            print(f"fw-browser: {e}", file=sys.stderr)
            return 1
        return 0
    cur = current()
    if cur is None:
        print("fw-browser: neither Chrome nor Chromium is installed", file=sys.stderr)
        return 1
    os.execvp(BROWSERS[cur][1], [BROWSERS[cur][1], *args])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
