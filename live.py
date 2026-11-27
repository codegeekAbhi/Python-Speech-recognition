"""Bounded microphone capture for near-real-time captions."""
from collections import deque
from queue import Empty, Full, Queue
from statistics import median
from threading import Thread

from audio import filtered, microphone, rms


def captions(engine, stop, emit, device=None, noisy=False):
    pending = Queue(maxsize=3)

    def capture():
        try:
            with microphone(device) as stream:
                noise = []
                emit("status", "Stay quiet for one second while the mic calibrates.")
                while len(noise) < 50 and not stop.is_set():
                    block, _ = stream.read(320)
                    noise.append(rms(bytes(block)))
                floor = median(noise) if noise else 0
                threshold = max(160, floor * (1.55 if noisy else 1.8))
                emit("status", "Listening")
                pre = deque(maxlen=10)
                segment = []
                trailing = 0
                voiced = 0

                def submit():
                    if voiced >= 8:
                        try:
                            pending.put_nowait((b"".join(segment), floor))
                        except Full:
                            emit("status", "Transcription fell behind. An audio segment was skipped.")

                while not stop.is_set():
                    block, overflow = stream.read(320)
                    if overflow:
                        emit("status", "The microphone dropped audio.")
                    block = bytes(block)
                    is_speech = rms(block) >= threshold
                    if is_speech:
                        if not segment:
                            segment.extend(pre)
                            pre.clear()
                        trailing = 0
                        voiced += 1
                    elif not segment:
                        pre.append(block)
                        continue
                    else:
                        trailing += 1
                    segment.append(block)
                    if trailing >= 23 or len(segment) >= 220:
                        submit()
                        segment = []
                        trailing = voiced = 0
                submit()
        except Exception as error:
            emit("error", str(error))

    reader = Thread(target=capture, daemon=True)
    reader.start()
    try:
        while reader.is_alive() or not pending.empty():
            try:
                pcm, floor = pending.get(timeout=0.1)
            except Empty:
                continue
            try:
                lines = engine.transcribe(filtered(pcm, floor) if noisy else pcm)
                if lines:
                    emit("caption", " ".join(text for _, _, text in lines))
            except Exception as error:
                emit("error", str(error))
                stop.set()
                break
    finally:
        stop.set()
        reader.join(timeout=2)
        emit("finished", "")
