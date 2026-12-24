"""Install marked Silence changes alongside the Retro Visuals overlay."""

import re


ASSETS = (
    "classes/retro_silence.py", "config/retro-silence-alsa.conf",
    "web/retro/js/retro_silence.js",
)
NAV = "web/retro/js/navigation.js"
JS_LINK = '<a href="#" class="a-silence-mode silence-mode-off"><span class="silence-mode-dot"></span><span>Silence</span></a>'


def block(text, anchor, body, marker, before=True):
    label = f"RETRO_VISUALS_SILENCE_{marker}"
    pattern = rf"(?m)^[ \t]*# {label}_BEGIN\n[\s\S]*?^[ \t]*# {label}_END\n"
    text = re.sub(pattern, "", text)
    if text.count(anchor) != 1:
        raise ValueError(f"Missing or ambiguous Silence anchor: {marker}")
    indent = re.match(r" *", body if not before else anchor).group()
    wrapped = f"{indent}# {label}_BEGIN\n{body}{indent}# {label}_END\n"
    return text.replace(anchor, wrapped + anchor if before else anchor + wrapped, 1)


def clean_nav(text):
    return re.sub(r"(?m)^.*(?:\/\/ RETRO_VISUALS_SILENCE|<!-- RETRO_VISUALS_SILENCE -->)\n", "", text)


def patch_nav(text):
    text = clean_nav(text)
    text = re.sub(r'(?m)^ *<a [^\n]*onclick="silenceModeToggle\(event\)"[^\n]*\n', "", text)
    legacy = r"(?ms)^async function silenceModeReadConfig\(\) \{.*?^setTimeout\(silenceModeRefresh, 0\);\n?"
    text = re.sub(legacy, "", text)
    if "silenceModeToggle" in text:
        raise ValueError("Unsupported local Silence code in navigation.js")
    text = text.replace("import './retro_visuals.js';",
        "import './retro_visuals.js';\nimport { initializeSilence } from './retro_silence.js?v=1'; // RETRO_VISUALS_SILENCE", 1)
    anchor = "            <a ${isActive('/sound_board.htm')}>Sound Board</a>"
    if text.count(anchor) != 1:
        raise ValueError("Missing or ambiguous Silence navigation anchor")
    text = text.replace(anchor, anchor + "\n            " + JS_LINK + " // RETRO_VISUALS_SILENCE", 1)
    # The marker on a line in the HTML template must be an HTML comment.
    text = text.replace(JS_LINK + " // RETRO_VISUALS_SILENCE",
                        JS_LINK + "<!-- RETRO_VISUALS_SILENCE -->")
    return text.rstrip() + "\nqueueMicrotask(initializeSilence); // RETRO_VISUALS_SILENCE\n"


def candidate(app):
    values = {}

    def read(rel):
        return (app / rel).read_text(encoding="utf-8")

    values[NAV] = patch_nav(read(NAV))
    main = "main.py"
    values[main] = block(strip_hooks(read(main)), "        self.electronics = Electronics(self)\n",
        "        from retro_silence import configure\n"
        "        silence_electronics = configure(self)\n", "STARTUP")
    values[main] = values[main].replace(
        "        self.electronics = Electronics(self)\n",
        "        self.electronics = silence_electronics or Electronics(self)\n", 1)
    web = "classes/web_server.py"
    text = read(web)
    get_anchor = "            request_path, get_vars = self.parse_get_vars()\n"
    post_anchor = re.search(r"""(?m)^            if self.path == [\"']/do/shutdown[\"']:\n""", text)
    if not post_anchor:
        raise ValueError("Unsupported SG1 server routes for Silence")
    text = block(text, get_anchor,
        '            if request_path == "/get/retro_silence":\n'
        '                from retro_silence import status\n'
        '                self.send_json_response(status(self.stargate))\n'
        '                return\n', "GET", before=False)
    values[web] = block(text, post_anchor.group(),
        '            if self.path == "/update/retro_silence":\n'
        '                from retro_silence import update_request\n'
        '                self.send_json_response(update_request(self, data))\n'
        '                return\n', "POST")

    watcher = "extras_led_watcher.py"
    if (app / watcher).is_file() and 'def white_on(reason=""):\n' in read(watcher):
        values[watcher] = block(read(watcher), 'def white_on(reason=""):\n',
            '    if (Path(__file__).resolve().parent / "config" / ".retro-silence").is_file():\n'
            '        white_off("(Silence)")\n'
            '        return\n', "WHITE", before=False)
    for rel, value in values.items():
        if rel.endswith(".py"):
            compile(value, rel, "exec")
    return values


def strip_hooks(text):
    text = re.sub(r"(?m)^[ \t]*# RETRO_VISUALS_SILENCE_(\w+)_BEGIN\n[\s\S]*?^[ \t]*# RETRO_VISUALS_SILENCE_\1_END\n", "", text)
    return text.replace("self.electronics = silence_electronics or Electronics(self)",
                        "self.electronics = Electronics(self)")


def remove(app, write):
    for rel in ("main.py", "classes/web_server.py", "extras_led_watcher.py", NAV):
        path = app / rel
        if path.is_file():
            old = path.read_text(encoding="utf-8")
            cleaned = strip_hooks(old)
            if rel == NAV:
                cleaned = clean_nav(cleaned)
            write(path, cleaned)
