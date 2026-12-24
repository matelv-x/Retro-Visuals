"""Install marked Silence changes alongside the Retro Visuals overlay."""

import re


ASSETS = (
    "classes/retro_silence.py", "config/retro-silence-alsa.conf",
    "web/retro/js/retro_silence.js", "web/retro/css/retro_silence.css",
)
NAV = "web/retro/js/navigation.js"
ORIGINAL_NAV = "web/js/top_menu.js"
JS_LINK = '<a href="#" class="a-silence-mode"><span class="silence-mode-dot"></span><span>Silence</span></a>'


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
        "import './retro_visuals.js';\nimport { initializeSilence } from './retro_silence.js?v=2'; // RETRO_VISUALS_SILENCE", 1)
    anchor = "            <a ${isActive('/sound_board.htm')}>Sound Board</a>"
    if text.count(anchor) != 1:
        raise ValueError("Missing or ambiguous Silence navigation anchor")
    text = text.replace(anchor, anchor + "\n            " + JS_LINK + " // RETRO_VISUALS_SILENCE", 1)
    # The marker on a line in the HTML template must be an HTML comment.
    text = text.replace(JS_LINK + " // RETRO_VISUALS_SILENCE",
                        JS_LINK + "<!-- RETRO_VISUALS_SILENCE -->")
    return text.rstrip() + "\nqueueMicrotask(initializeSilence); // RETRO_VISUALS_SILENCE\n"



def patch_original_nav(text):
    legacy = (r"(?ms)^function silence_mode_bool_from_config\(configData\) \{.*?"
              r"^\$\(function\(\) \{\n[ \t]*install_silence_mode_menu_button\(\);"
              r"\n\}\);\n?")
    text = re.sub(legacy, "", clean_original_nav(text))
    if "silence_mode_toggle" in text or "silenceModeMenuButton" in text:
        raise ValueError("Unsupported local Silence code in the classic menu")
    return text.rstrip() + """
// RETRO_VISUALS_SILENCE_ORIGINAL_BEGIN
$(function () {
    const admin = document.querySelector('#dropdown01');
    const menu = admin?.parentElement.querySelector('.dropdown-menu');
    if (!menu) return;
    const config = menu.querySelector('a[href="config.htm"], a[href="/config.htm"]');
    const button = document.createElement('a');
    button.id = 'silenceModeMenuButton';
    button.className = 'dropdown-item silence-mode-menu-button';
    button.href = '#';
    button.innerHTML = '<span class="silence-mode-dot" aria-hidden="true"></span>Silence';
    if (config) config.before(button);
    else menu.append(button);
    import('/retro/js/retro_silence.js?v=2').then(({ initializeSilence }) => {
        initializeSilence(button);
    }).catch(() => {
        button.title = 'Silence module unavailable';
    });
});
// RETRO_VISUALS_SILENCE_ORIGINAL_END
"""


def clean_original_nav(text):
    return re.sub(
        r"(?ms)^// RETRO_VISUALS_SILENCE_ORIGINAL_BEGIN\n.*?^// RETRO_VISUALS_SILENCE_ORIGINAL_END\n?",
        "", text,
    )

def candidate(app):
    values = {}

    def read(rel):
        return (app / rel).read_text(encoding="utf-8")

    values[NAV] = patch_nav(read(NAV))
    if (app / ORIGINAL_NAV).is_file():
        values[ORIGINAL_NAV] = patch_original_nav(read(ORIGINAL_NAV))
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
        '            if self.path == "/update/config" and isinstance(data, dict):\n'
        '                from retro_silence import is_legacy_toggle\n'
        '                if is_legacy_toggle(data):\n'
        '                    self.send_response(409, "Reload the gate page for the current Silence switch")\n'
        '                    self.end_headers()\n'
        '                    return\n'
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
    for rel in ("main.py", "classes/web_server.py", "extras_led_watcher.py", NAV, ORIGINAL_NAV):
        path = app / rel
        if path.is_file():
            old = path.read_text(encoding="utf-8")
            cleaned = strip_hooks(old)
            if rel == NAV:
                cleaned = clean_nav(cleaned)
            if rel == ORIGINAL_NAV:
                cleaned = clean_original_nav(cleaned)
            write(path, cleaned)
