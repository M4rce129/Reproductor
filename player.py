import curses
import sys
from pathlib import Path

import vlc

EXTENSIONS = {".mp3", ".flac", ".ogg", ".wav", ".m4a", ".opus"}
music_dir = Path(sys.argv[1]).expanduser() if len(sys.argv) > 1 else Path.home() / "Music"


def timestamp(ms):
    seconds = max(0, ms // 1000)
    return f"{seconds // 60:02}:{seconds % 60:02}"


def interface(screen, tracks, player):
    curses.curs_set(0)
    screen.timeout(200)
    if curses.has_colors():
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_CYAN, -1)
        curses.init_pair(2, curses.COLOR_BLUE, -1)
    cyan = curses.color_pair(1) | curses.A_BOLD
    blue = curses.color_pair(2)
    selected = 0
    current = -1

    def play(index):
        nonlocal current, selected
        current = selected = index % len(tracks)
        player.set_media(vlc.Media(str(tracks[current])))
        player.play()

    def put(y, text, style=0):
        height, width = screen.getmaxyx()
        if 0 <= y < height and width > 1:
            try:
                screen.addnstr(y, 1, text, width - 2, style)
            except curses.error:
                pass

    player.audio_set_volume(70)
    play(0)
    while True:
        if player.get_state() == vlc.State.Ended:
            play(current + 1)

        screen.erase()
        height, width = screen.getmaxyx()
        elapsed = max(0, player.get_time())
        duration = max(0, player.get_length())
        put(0, "  NEON PLAYER  /  Biblioteca", cyan)
        put(1, "─" * max(0, width - 3), blue)
        put(2, f"  {tracks[current].stem}", cyan)
        bar_width = max(1, min(40, width - 4))
        filled = min(bar_width, int(bar_width * elapsed / duration)) if duration else 0
        put(3, "█" * filled + "░" * (bar_width - filled), cyan)
        put(4, f"{timestamp(elapsed)} / {timestamp(duration)}   Vol: {player.audio_get_volume()}%")
        put(6, "  CANCIONES", cyan)

        rows = max(0, height - 10)
        start = max(0, selected - rows + 1)
        for row, i in enumerate(range(start, min(len(tracks), start + rows))):
            marker = ">" if i == selected else " "
            playing = "*" if i == current else " "
            put(7 + row, f"{marker}{playing} {tracks[i].stem}", cyan if i == selected else 0)
        put(height - 2, "↑↓ Lista  Enter: play  Espacio: pausa", blue)
        put(height - 1, "N/P: pista  ←→: salto  +/-: volumen  Q: salir", blue)
        screen.refresh()

        key = screen.getch()
        if key in (ord("q"), ord("Q")):
            break
        elif key == curses.KEY_UP:
            selected = max(0, selected - 1)
        elif key == curses.KEY_DOWN:
            selected = min(len(tracks) - 1, selected + 1)
        elif key in (10, 13, curses.KEY_ENTER):
            play(selected)
        elif key == ord(" "):
            player.pause()
        elif key in (ord("n"), ord("N")):
            play(current + 1)
        elif key in (ord("p"), ord("P")):
            play(current - 1)
        elif key in (curses.KEY_LEFT, curses.KEY_RIGHT) and duration:
            delta = 5000 if key == curses.KEY_RIGHT else -5000
            player.set_time(min(duration - 1, max(0, elapsed + delta)))
        elif key in (ord("+"), ord("-")):
            delta = 5 if key == ord("+") else -5
            player.audio_set_volume(max(0, min(100, player.audio_get_volume() + delta)))


if __name__ == "__main__":
    if not music_dir.is_dir():
        sys.exit(f"No existe la carpeta: {music_dir}")
    tracks = sorted(p for p in music_dir.rglob("*") if p.suffix.lower() in EXTENSIONS and p.is_file())
    if not tracks:
        sys.exit(f"No encontré canciones en {music_dir}")
    instance = vlc.Instance("--no-video", "--quiet")
    player = instance.media_player_new()
    try:
        curses.wrapper(interface, tracks, player)
    finally:
        player.stop()
        player.release()
        instance.release()
