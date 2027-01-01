"""Install ATEM controls on unused StreamController XL keys without replacing other actions."""

import json
import shutil
import tempfile
from pathlib import Path

PLUGIN = "com_antshiv_ATEM"
ACTIONS = {
    **{f"{i}x2": (f"preview-{i + 1}", f"PVW {i + 1}") for i in range(8)},
    "0x3": ("switcher", "USB"),
    "1x3": ("audio", "Mixer"),
    "6x3": ("cut", "CUT"),
    "7x3": ("auto", "AUTO"),
}
CODE = """
import subprocess
from src.backend.PluginManager.PluginBase import PluginBase
from src.backend.PluginManager.ActionBase import ActionBase
from src.backend.PluginManager.ActionHolder import ActionHolder

class ATEMKey(ActionBase):
    def on_ready(self):
        if not self.deck_controller.deck.is_visual():return
        name=self.action_id.split("::")[-1]
        color=[160,32,38,255] if name in ("cut","auto") else [14,102,67,255] if name.startswith("preview") else [25,67,113,255]
        self.set_background_color(color)
        self.set_center_label(LABELS[name],font_size=15,color=[255,255,255,255])

    def on_key_down(self):
        name=self.action_id.split("::")[-1]
        if name in LABELS:
            subprocess.Popen(["flatpak-spawn","--host","--directory=/",LAUNCHER,"atem","usb",name])

class ATEMPlugin(PluginBase):
    def __init__(self):
        super().__init__()
        for name,label in LABELS.items():
            self.add_action_holder(ActionHolder(plugin_base=self,action_name=label,action_core=ATEMKey,action_id_suffix=name))
        self.register()
"""


def write(path, content):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        f.write(content)
    Path(f.name).replace(path)


def install(root, launcher):
    folder = root / "plugins" / PLUGIN
    page = root / "pages" / "Antshiv Studio.json"
    if not page.exists():
        page = root / "pages" / "ATEM USB.json"
    data = json.loads(page.read_text()) if page.exists() else {"keys": {}}
    keys = data["keys"]
    for pos, (name, _) in ACTIONS.items():
        value = {
            "states": {"0": {"actions": [{"id": PLUGIN + "::" + name, "settings": {}}]}}
        }
        if pos in keys and keys[pos] != value:
            raise ValueError("Existing key preserved at " + pos)
        keys[pos] = value
    if folder.exists() and not (folder / ".linuxutilities").exists():
        raise ValueError("Existing plugin preserved")
    if page.exists():
        backup = Path(tempfile.mkdtemp(prefix="before-atem-", dir=root))
        shutil.copy2(page, backup / page.name)
        print("Previous layout saved in", backup)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / ".linuxutilities").touch()
    labels = dict(ACTIONS.values())
    code = f"LAUNCHER={str(launcher)!r}\nLABELS={labels!r}\n" + CODE
    compile(code, "main.py", "exec")
    write(folder / "main.py", code)
    write(
        folder / "manifest.json",
        json.dumps(
            {
                "id": PLUGIN,
                "name": "Antshiv ATEM USB",
                "github": "https://github.com/antshiv/LinuxUtilities",
                "version": "1.0.0",
                "app-version": "1.5.0",
            },
            indent=2,
        ),
    )
    write(page, json.dumps(data, indent=2))
    print("Installed on", page.stem, "· restart StreamController to load the keys")


if __name__ == "__main__":
    root = Path.home() / ".var/app/com.core447.StreamController/data"
    if not (root / "pages").is_dir():
        raise SystemExit("Open StreamController once before installing ATEM keys")
    launcher = Path(__file__).resolve().parents[1] / "linuxutilities"
    install(root, launcher)
