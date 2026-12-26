import curses
import sys
from pathlib import Path

import vlc

BASE = Path(__file__).resolve().parent
ART = BASE / "arte.txt"
EXT = {".mp3", ".flac", ".ogg", ".wav", ".m4a", ".opus"}


def clock(ms):
    seconds = max(0, ms) // 1000
    return f"{seconds // 60:02}:{seconds % 60:02}"


def choose_folder():
    print("DJ RPH / MEDIOS")
    print("1. Musica")
    print("2. Carpeta personalizada")
    choice = input("> ").strip()
    if choice == "1":
        return Path.home() / "Music"
    if choice == "2":
        return Path(input("Ruta de la carpeta: ").strip()).expanduser()
    sys.exit("Opcion no valida.")


def interface(scr, tracks, player):
    curses.curs_set(0)
    scr.keypad(True)
    scr.timeout(150)
    color = 0
    if curses.has_colors():
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_CYAN, -1)
        color = curses.color_pair(1) | curses.A_BOLD

    art = ART.read_text(encoding="utf-8").splitlines() if ART.exists() else []
    current = selected = 0
    volume = 70

    def play(index):
        nonlocal current, selected
        current = selected = index % len(tracks)
        media = vlc.Media(str(tracks[current]))
        player.set_media(media)
        media.release()
        player.play()

    def put(y, x, text, style=0, limit=None):
        h, w = scr.getmaxyx()
        n = min(w - x - 1, limit if limit is not None else w)
        if 0 <= y < h and 0 <= x < w and n > 0:
            try:
                scr.addnstr(y, x, text, n, style)
            except curses.error:
                pass

    player.audio_set_volume(volume)
    play(0)
    while True:
        if player.get_state() == vlc.State.Ended:
            play(current + 1)

        scr.erase()
        h, w = scr.getmaxyx()
        if h < 14 or w < 48:
            put(0, 1, "Amplia la terminal. Q: salir")
        else:
            split = max(26, int(w * 0.58))
            left = split - 3
            elapsed = max(0, player.get_time())
            duration = max(0, player.get_length())
            filled = min(left, int(left * elapsed / duration)) if duration else 0
            put(0, 1, "DJ RPH / REPRODUCTOR", color)
            put(1, 1, tracks[current].stem, color, left)
            put(2, 1, "#" * filled + "-" * (left - filled), color)
            put(3, 1, f"{clock(elapsed)} / {clock(duration)}  Vol {volume}%", 0, left)
            put(5, 1, "MEDIOS / CANCIONES", color, left)
            rows = h - 9
            start = max(0, selected - rows + 1)
            for row, i in enumerate(range(start, min(len(tracks), start + rows))):
                mark = ">" if i == selected else " "
                playing = "*" if i == current else " "
                put(6 + row, 1, f"{mark}{playing} {tracks[i].stem}",
                    color if i == selected else 0, left)
            for y in range(1, h - 2):
                put(y, split, "|", color)
            put(1, split + 2, "ARTE", color)
            for i, line in enumerate(art[:h - 5]):
                put(i + 3, split + 2, line, color)
            put(h - 2, 1, "Flechas: elegir/salto  Enter: play  Espacio: pausa")
            put(h - 1, 1, "N/P: pista  +/-: volumen  Q: salir", color)
        scr.refresh()
        key = scr.getch()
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
        elif key in (curses.KEY_LEFT, curses.KEY_RIGHT):
            duration = player.get_length()
            if duration > 0:
                delta = 5000 if key == curses.KEY_RIGHT else -5000
                player.set_time(min(duration - 1, max(0, player.get_time() + delta)))
        elif key in (ord("+"), ord("-")):
            volume = max(0, min(100, volume + (5 if key == ord("+") else -5)))
            player.audio_set_volume(volume)


if __name__ == "__main__":
    folder = Path(sys.argv[1]).expanduser() if len(sys.argv) > 1 else choose_folder()
    if not folder.is_dir():
        sys.exit(f"No existe la carpeta: {folder}")
    tracks = sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in EXT)
    if not tracks:
        sys.exit(f"No hay canciones compatibles en {folder}")
    instance = vlc.Instance("--no-video", "--quiet")
    player = instance.media_player_new()
    try:
        curses.wrapper(interface, tracks, player)
    finally:
        player.stop()
        player.release()
        instance.release()
