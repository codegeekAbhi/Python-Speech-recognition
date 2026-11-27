"""Microphone audio, local transcription, and playback."""
from array import array
from dataclasses import dataclass
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import wave

RATE = 16000


def microphone(device=None):
    import sounddevice
    return sounddevice.RawInputStream(samplerate=RATE, blocksize=320,
                                     channels=1, dtype="int16", device=device)


def record(seconds, device=None):
    if not 0 < seconds <= 300:
        raise ValueError("Recording length must be between 0 and 300 seconds.")
    chunks = []
    with microphone(device) as stream:
        remaining = round(seconds * RATE)
        while remaining:
            count = min(320, remaining)
            block, overflow = stream.read(count)
            if overflow:
                raise RuntimeError("Microphone lost audio. Try again.")
            chunks.append(bytes(block))
            remaining -= count
    return b"".join(chunks)


def write_wav(target, pcm, overwrite=False):
    with Path(target).open("wb" if overwrite else "xb") as output:
        with wave.open(output, "wb") as wav:
            wav.setparams((1, 2, RATE, 0, "NONE", ""))
            wav.writeframes(pcm)


def read_wav(path):
    with wave.open(str(path), "rb") as wav:
        if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, RATE):
            raise ValueError("Use a 16 kHz mono PCM 16-bit WAV file.")
        return wav.readframes(wav.getnframes())


def play(pcm):
    import sounddevice
    with sounddevice.RawOutputStream(samplerate=RATE, channels=1, dtype="int16") as stream:
        stream.write(pcm)


def speak(text):
    if sys.platform == "darwin":
        command = ["say", "-f", "-"]
    elif sys.platform == "win32":
        script = ("Add-Type -AssemblyName System.Speech; "
                  "$v = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                  "$v.Speak([Console]::In.ReadToEnd()); $v.Dispose()")
        command = ["powershell.exe", "-NoProfile", "-Command", script]
    else:
        command = ["espeak", "--stdin"]
    subprocess.run(command, input=text, text=True, check=True)


@dataclass
class Whisper:
    binary: str
    model: Path
    language: str = "auto"
    glossary: str = ""
    vad_model: Path = None

    def __post_init__(self):
        if not shutil.which(self.binary) and not Path(self.binary).is_file():
            raise ValueError("Install whisper.cpp or provide --binary.")
        self.binary = shutil.which(self.binary) or str(Path(self.binary).resolve())
        if not self.model or not self.model.is_file():
            raise ValueError("Provide a downloaded Whisper model with --model or SPEECH_MODEL.")
        if self.vad_model and not self.vad_model.is_file():
            raise ValueError("The VAD model file was not found.")

    def transcribe(self, pcm):
        with tempfile.TemporaryDirectory(prefix="speech-") as directory:
            base = Path(directory) / "clip"
            wav = base.with_suffix(".wav")
            write_wav(wav, pcm)
            command = [self.binary, "-m", str(self.model), "-f", str(wav),
                       "-l", self.language, "-oj", "-of", str(base), "-np"]
            if self.glossary:
                command.extend(["--prompt", self.glossary])
            if self.vad_model:
                command.extend(["--vad", "--vad-model", str(self.vad_model)])
            process = subprocess.run(command, capture_output=True, text=True, timeout=120)
            if process.returncode:
                raise RuntimeError(process.stderr.strip()[-1200:] or "Whisper failed.")
            data = json.loads(base.with_suffix(".json").read_text(encoding="utf-8"))
            return [(item["offsets"]["from"], item["offsets"]["to"], item["text"].strip())
                    for item in data["transcription"] if item["text"].strip()]


def rms(pcm):
    samples = array("h", pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    return (sum(sample * sample for sample in samples) / max(1, len(samples))) ** 0.5


def filtered(pcm, noise_floor):
    """High-pass and smoothly attenuate quiet frames relative to calibration."""
    samples = array("h", pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    prev_input = prev_output = 0
    gain = 1.0
    for index, value in enumerate(samples):
        high = 0.97 * (prev_output + value - prev_input)
        prev_input, prev_output = value, high
        if index % 320 == 0:
            frame = samples[index:index + 320]
            power = (sum(item * item for item in frame) / len(frame)) ** 0.5
            target = min(1.0, max(0.3, (power / max(1, noise_floor) - 0.7) / 1.3))
            gain = 0.55 * gain + 0.45 * target
        samples[index] = max(-32768, min(32767, round(high * gain)))
    if sys.byteorder != "little":
        samples.byteswap()
    return samples.tobytes()
