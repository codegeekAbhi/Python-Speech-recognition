"""Speech Recognition Toolkit for macOS and Windows."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import sys
from threading import Event

from audio import Whisper, play, read_wav, record, speak, write_wav
from coach import delivery, pronunciation
from handoff import Board, save_reminder
from live import captions

DEMO = (
    "Freezer two is back online.",
    "Freezer three is still down.",
    "Maya called the vendor.",
    "Check back at four.",
    "Actually, make that five.",
)


def engine(args):
    glossary = Path(args.glossary).read_text(encoding="utf-8").strip() if args.glossary else ""
    return Whisper(args.binary, Path(args.model).expanduser() if args.model else None,
                   args.language, glossary[:1500],
                   Path(args.vad_model).expanduser() if args.vad_model else None)


def get_pcm(args):
    if args.file:
        return read_wav(args.file)
    print(f"Speak now · {args.seconds:g} seconds", file=sys.stderr, flush=True)
    return record(args.seconds, args.device)


def timestamp(milliseconds):
    seconds, fraction = divmod(milliseconds, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02},{fraction:03}"


def transcript_output(lines, output):
    print("\n".join(text for _, _, text in lines) or "No speech detected.")
    if output:
        target = Path(output)
        with target.open("x", encoding="utf-8") as file:
            for index, (start, end, text) in enumerate(lines, 1):
                if target.suffix.lower() == ".srt":
                    file.write(f"{index}\n{timestamp(start)} --> {timestamp(end)}\n{text}\n\n")
                else:
                    file.write(f"[{timestamp(start)}] {text}\n")


def run_handoff(args):
    board = Board()
    lines = DEMO if args.demo else sys.stdin if not args.file else Path(args.file).read_text(encoding="utf-8").splitlines()
    for line in lines:
        board.ingest(line.strip())
    for row in board.rows.values():
        print(f"{row.item} | {row.status or '—'} | Owner: {row.owner or '—'} | Follow-up: {row.follow_up or '—'}")
        for line in row.evidence:
            print(f"  “{line}”")
    if args.output and board.rows:
        if input("Type SAVE to confirm these handoff rows: ") == "SAVE":
            board.save(args.output)


def add_engine(command):
    command.add_argument("--binary", default=os.environ.get("SPEECH_WHISPER_BIN", "whisper-cli"))
    command.add_argument("--model", default=os.environ.get("SPEECH_MODEL"))
    command.add_argument("--language", default="auto", help="Whisper language code, or auto")
    command.add_argument("--glossary", help="Text file with names, jargon, and example phrases")
    command.add_argument("--vad-model", default=os.environ.get("SPEECH_VAD_MODEL"))


def add_input(command):
    command.add_argument("file", nargs="?")
    command.add_argument("--seconds", type=float, default=8)
    command.add_argument("--device", type=int)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("devices")
    rec = commands.add_parser("record")
    rec.add_argument("output", nargs="?")
    rec.add_argument("--seconds", type=float, default=8)
    rec.add_argument("--device", type=int)
    tts = commands.add_parser("speak")
    tts.add_argument("text", nargs="?")
    transcribe = commands.add_parser("transcribe")
    add_engine(transcribe)
    add_input(transcribe)
    transcribe.add_argument("--output")
    transcribe.add_argument("--save-audio")
    live = commands.add_parser("live")
    add_engine(live)
    live.add_argument("--device", type=int)
    live.add_argument("--noisy", action="store_true")
    live.add_argument("--flag", default="")
    app = commands.add_parser("app")
    add_engine(app)
    app.add_argument("--device", type=int)
    app.add_argument("--demo", action="store_true")
    app.add_argument("--jarvis", type=Path, help="Path to Jarvis Today jarvis.py")
    handoff = commands.add_parser("handoff")
    handoff.add_argument("--demo", action="store_true")
    handoff.add_argument("--file")
    handoff.add_argument("--output")
    coach = commands.add_parser("coach")
    add_input(coach)
    add_engine(coach)
    coach.add_argument("--reference", default="")
    coach.add_argument("--replay", action="store_true")
    coach.add_argument("--hear-reference", action="store_true")
    coach.add_argument("--azure", action="store_true", help="Send this take to Azure for phoneme assessment")
    coach.add_argument("--locale", default="en-US")
    args = parser.parse_args(argv)
    if args.command == "devices":
        import sounddevice
        print(sounddevice.query_devices())
    elif args.command == "record":
        path = args.output or f"recording-{datetime.now():%Y%m%d-%H%M%S}.wav"
        if Path(path).exists():
            raise FileExistsError(path)
        write_wav(path, get_pcm(argparse.Namespace(file=None, seconds=args.seconds, device=args.device)))
        print(path)
    elif args.command == "speak":
        text = args.text if args.text is not None else input("Text to speak: ")
        speak(text)
    elif args.command == "handoff":
        run_handoff(args)
    elif args.command == "app":
        from desktop import run
        run(args, engine)
    elif args.command == "live":
        stop = Event()
        def emit(kind, text):
            if kind == "caption":
                flag = "FLAG · " if args.flag and args.flag.casefold() in text.casefold() else ""
                print(flag + text, flush=True)
            elif text:
                print(text, file=sys.stderr, flush=True)
        captions(engine(args), stop, emit, args.device, args.noisy)
    elif args.command in {"transcribe", "coach"}:
        recognizer = engine(args)
        if args.command == "coach" and args.hear_reference and args.reference:
            speak(args.reference)
        pcm = get_pcm(args)
        if args.command == "transcribe" and args.save_audio:
            write_wav(args.save_audio, pcm)
        lines = recognizer.transcribe(pcm)
        if args.command == "transcribe":
            transcript_output(lines, args.output)
        else:
            result = delivery(pcm, " ".join(text for _, _, text in lines), args.reference)
            if args.azure:
                result["acoustic_assessment"] = pronunciation(pcm, args.reference, args.locale)
            print(json.dumps(result, indent=2, ensure_ascii=False))
            if args.replay:
                play(pcm)


def entry(argv=None):
    try:
        main(argv)
    except KeyboardInterrupt:
        pass
    except Exception as error:
        print(f"Speech: {error}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    entry()
