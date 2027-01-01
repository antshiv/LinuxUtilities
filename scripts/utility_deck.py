"""Manage the optional LinuxUtilities XL page without touching another page or device."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
from atem_deck import write

APP = 'com.core447.StreamController'
ID = 'com_antshiv_LinuxUtilities'
ROOT = Path(__file__).resolve().parents[1]
DATA = Path.home()/'.var/app'/APP/'data'
PARTS = Path.home()/'.config/linuxutilities/deck-parts.html'
# Fixed arguments only. Never execute commands from page JSON.
PANELS = {
    0: '', 1: 'clock', 2: '--panel calendar', 3: 'network', 4: 'compute',
    5: 'lab', 6: 'gitea', 7: 'folders', 13: '--panel audio', 14: '--panel night-light',
    15: 'displays', 21: 'embedded', 24: 'mouse', 25: '--panel connectivity',
    26: '--panel drives', 27: '--panel shortcuts', 28: 'camera', 29: 'prompter',
    30: 'atem usb switcher'
}
APPS = {16: ('blender',), 17: ('freecad','FreeCAD'), 18: ('prusa-slicer','PrusaSlicer'),
        19: ('kicad',), 22: ('inkscape',), 23: ('krita',)}
LABELS = ('Dashboard|World clock|Calendar|WireGuard|Compute|AI lab|Gitea|Folders|'
          'Light −|Light +|Volume −|Volume +|Mic mute|Audio|Night light|Displays|'
          'Blender|FreeCAD|PrusaSlicer|KiCad|Parts|Embedded|Inkscape|Krita|'
          'Mouse|Bluetooth|Drives|Shortcuts|Camera|Prompter|ATEM|Studio|Utilities').split('|')
HELP = {
    3:'Open WireGuard status and controls. Keeps the current connection.',
    4:'Open the Compute dashboard and AI Engine Manager.',
    8:'Decrease screen brightness using the desktop brightness key.',
    9:'Increase screen brightness using the desktop brightness key.',
    10:'Lower default output volume by 5%.', 11:'Raise default output volume by 5%.',
    12:'Toggle the default microphone. Check Audio to select your input.',
    20:'Open your local electronics component review.',
    25:'Open connectivity settings for Bluetooth and networking.',
    30:'Open the ATEM switcher controls. This key does not cut.',
    31:'Switch to Antshiv Studio. Use Utilities to come back.',
    32:'Return to the LinuxUtilities page.',
}


def command(i):
    if i in PANELS:
        return [str(ROOT/'linuxutilities'), *PANELS[i].split()]
    if i in APPS:
        return next(([path] for name in APPS[i] if (path := shutil.which(name))), [])
    if i == 20:
        return ["xdg-open", str(PARTS.resolve())] if PARTS.is_file() else []
    if i in (8, 9):
        return ['xdotool', 'key', 'XF86MonBrightness' + ('Up' if i == 9 else 'Down')]
    if i in (10, 11):
        return ['wpctl','set-volume','-l','1.0','@DEFAULT_AUDIO_SINK@','5%+' if i==11 else '5%-']
    if i == 12:
        return ['wpctl','set-mute','@DEFAULT_AUDIO_SOURCE@','toggle']
    if i == 31 and not (DATA/'pages/Antshiv Studio.json').is_file():
        return [str(ROOT/'linuxutilities'), 'prompter']
    if i in (31, 32):
        return ['page', 'Antshiv Studio' if i == 31 else 'LinuxUtilities']
    raise ValueError('Unknown key')


def describe(i):
    if i == 31 and command(i)[0] != 'page':
        return 'Open the studio prompter controls.'
    if not command(i):
        return ('No local parts report found.' if i == 20 else
                f'Install {LABELS[i]} first. Looking for {APPS[i][0]} on PATH.')
    return HELP.get(i, 'Open ' + LABELS[i] + '.')


PLUGIN = """
import subprocess
import time
from src.backend.PluginManager.PluginBase import PluginBase
from src.backend.PluginManager.ActionBase import ActionBase
from src.backend.PluginManager.ActionHolder import ActionHolder

class UtilityKey(ActionBase):
    def on_ready(self):
        if self.action_id.endswith("::home") and self.deck_controller.deck.is_visual():
            self.set_background_color([20,70,100,255])
            self.set_center_label("Utilities",font_size=14,color=[255]*4)

    def on_key_down(self):
        self.down = time.monotonic()

    def on_key_up(self):
        start = getattr(self,"down",None)
        self.down = None
        if start is None:
            return
        label,cmd,help_text = ACTIONS[self.action_id.split("::")[-1]]
        prefix = ["flatpak-spawn","--host","--directory=/"]
        def notify(text):
            subprocess.Popen(prefix+["notify-send","-t","2600","Deck · "+label,text])
        if time.monotonic()-start >= 0.65 or not cmd:
            notify(help_text)
            return
        if cmd[0]=="page":
            cmd=["flatpak","run","com.core447.StreamController","--change-page",
                 self.deck_controller.serial_number(),cmd[1]]
        elif cmd[0] not in ("wpctl","xdotool"):
            notify("Opening "+label+"…")
        proc = subprocess.Popen(prefix+cmd)
        try:
            rc = proc.wait(timeout=0.45)
        except subprocess.TimeoutExpired:
            return
        if rc:
            notify("Launch failed. Check linuxutilities deck guide.")
        elif cmd[0]=="wpctl":
            target=cmd[-2]
            result=subprocess.run(prefix+["wpctl","get-volume",target],capture_output=True,text=True)
            notify(result.stdout.strip() or "Updated")

class UtilitiesPlugin(PluginBase):
    def __init__(self):
        super().__init__()
        for name,(label,cmd,_) in ACTIONS.items():
            self.add_action_holder(ActionHolder(plugin_base=self,action_name=label,
                                   action_core=UtilityKey,action_id_suffix=name))
        self.register()
"""


def render(folder, i):
    from PIL import Image, ImageDraw, ImageFont
    color = ['#59cafa','#59f5bc','#cea2ff','#ffaf67'][i//8]
    im = Image.new('RGB',(96,96),'#101826')
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle((2,2,93,93),12,outline=color,width=3)
    action = 'OPEN'
    if not command(i):
        action = 'SETUP'
    elif i in (8,9,10,11):
        action = 'ADJUST'
    elif i == 12:
        action = 'TOGGLE'
    elif i == 31 and command(i)[0] == 'page':
        action = 'PAGE'
    for y, text, size, ink in [(25,action,14,color),(57,LABELS[i],24,'white')]:
        for pt in range(size,7,-1):
            font = ImageFont.truetype(str(ROOT/'assets/antshiv/oswald.ttf'),pt)
            if font.getlength(text) < 85:
                break
        draw.text((48,y),text,fill=ink,font=font,anchor='mm')
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
        im.save(tmp, format='PNG')
    Path(tmp.name).replace(folder/f'{i}.png')


def refresh(data):
    page = data/'pages/LinuxUtilities.json'
    if not (ROOT/'build/bin/linux_control_center').is_file():
        raise ValueError('The XL profile requires the LinuxUtilities desktop control center')
    folder = data/'plugins'/ID
    if not (data/'pages').is_dir():
        raise ValueError('Open StreamController first')
    if folder.is_symlink() or page.is_symlink():
        raise ValueError('Linked page or plugin preserved')
    if folder.exists() and json.loads((folder/'manifest.json').read_text()).get('id') != ID:
        raise ValueError('Existing plugin preserved')
    content = json.loads(page.read_text()) if page.exists() else {'keys':{}}
    actions = {}
    for i,label in enumerate(LABELS):
        name = 'home' if i == 32 else f'key{i}'
        actions[name] = (label, command(i), describe(i))
        if i == 32:
            continue
        pos = f'{i%8}x{i//8}'
        binding = [{'id':ID+'::'+name,'settings':{}}]
        key = content['keys'].setdefault(pos, {'states':{'0':{'actions':binding}}})
        state = key['states']['0']
        if state.get('actions') != binding:
            raise ValueError('Existing binding preserved at '+pos)
        path = str(folder/f'{i}.png')
        media = state.setdefault('media',{})
        if media.get('path') not in (None,'',path):
            raise ValueError('Custom image preserved at '+pos)
        media['path'] = path
    code = 'ACTIONS='+repr(actions)+'\n'+PLUGIN
    compile(code,'main.py','exec')
    backup = Path(tempfile.mkdtemp(prefix='before-xl-', dir=data))
    if page.exists():
        shutil.copy2(page,backup/page.name)
    if folder.exists():
        shutil.copytree(folder,backup/ID)
    print('Backup',backup)
    folder.mkdir(parents=True,exist_ok=True)
    for i in range(32):
        render(folder,i)
    write(folder/'main.py',code)
    write(folder/'manifest.json',json.dumps({'id':ID,'name':'LinuxUtilities XL',
        'github':'https://github.com/antshiv/LinuxUtilities','version':'1.1.0','app-version':'1.5.0'}))
    write(page,json.dumps(content,indent=2))
    print('Restart StreamController and select LinuxUtilities on your XL.')


def show():
    import gi
    gi.require_version('Gtk','3.0')
    from gi.repository import Gtk
    win = Gtk.Window(title='LinuxUtilities · Stream Deck XL')
    win.connect('destroy', Gtk.main_quit)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin=18)
    win.add(box)
    box.add(Gtk.Label(label='Tap a physical key to act. Hold and release for help. Select a key here to preview only.', xalign=0))
    grid = Gtk.Grid(column_spacing=6, row_spacing=6, column_homogeneous=True)
    box.add(grid)
    note = Gtk.Label(label='Select any of the 32 keys to see what it does.', xalign=0,
                     wrap=True, max_width_chars=85, selectable=True)
    for i, label in enumerate(LABELS[:32]):
        button = Gtk.Button(label=label if command(i) else label+'\nSetup')
        button.set_size_request(108,72)
        button.set_tooltip_text(describe(i))
        button.connect('clicked',lambda _, n=i: note.set_text(LABELS[n]+'  ·  '+describe(n)))
        grid.attach(button, i%8, i//8, 1, 1)
    box.add(note)

    def update(_):
        try:
            refresh(DATA)
        except (ImportError, OSError, ValueError, KeyError) as error:
            note.set_text('Unable to refresh the XL page. '+str(error))
        else:
            note.set_text('Profile saved. Restart StreamController and select LinuxUtilities on the XL.')

    update_button = Gtk.Button(label='Back up and refresh XL profile')
    update_button.connect('clicked',update)
    box.add(update_button)
    win.show_all()
    Gtk.main()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',nargs='?',default='guide',choices=['guide','show','refresh','recover'])
    parser.add_argument('serial',nargs='?')
    args=parser.parse_args()
    if args.action=='guide':
        for i,label in enumerate(LABELS[:32]):
            print(f'{i//8+1},{i%8+1}  {label:14} {describe(i)}')
    elif args.action=='show':
        show()
    elif args.action=='refresh':
        refresh(DATA)
    else:
        if not args.serial or not args.serial.isalnum():
            parser.error('Specify the XL serial number')
        sp.run(['flatpak','run',APP,'--wake',args.serial,'--change-page',args.serial,
                'LinuxUtilities'],check=True)


if __name__=='__main__':
    os.umask(0o077)
    main()
