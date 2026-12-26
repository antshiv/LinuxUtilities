#!/usr/bin/python3
"""Install the live pane bridge for future Terminator processes."""
import os
from pathlib import Path
import shutil
import tempfile
import time
from configobj import ConfigObj

root = Path(os.getenv("XDG_CONFIG_HOME", Path.home()/".config"))/"terminator"
plugins = root/"plugins"
plugins.mkdir(parents=True, exist_ok=True)
config = root/"config"
cfg = ConfigObj(str(config), interpolation=False, raise_errors=True)
if "global_config" not in cfg:
    cfg["global_config"] = {}
section = cfg["global_config"]
enabled = section.get("enabled_plugins", ["LaunchpadBugURLHandler", "LaunchpadCodeURLHandler", "APTURLHandler"])
if isinstance(enabled, str):
    enabled = [enabled] if enabled else []
source = Path(__file__).resolve().parents[1]/"terminator_plugins/linuxutilities_live.py"
with tempfile.NamedTemporaryFile(dir=plugins, delete=False) as f:
    f.write(source.read_bytes())
os.replace(f.name, plugins/source.name)
if "LinuxUtilitiesLive" not in enabled:
    if config.exists():
        shutil.copy2(config, root/f"config.backup-{time.time_ns()}")
    section["enabled_plugins"] = enabled + ["LinuxUtilitiesLive"]
    with tempfile.NamedTemporaryFile(dir=root, delete=False) as f:
        cfg.write(f)
    os.replace(f.name, config)
print("Live pane navigation starts in the next Terminator process.")
