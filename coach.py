"""Local delivery metrics and opt-in Azure acoustic assessment."""
from difflib import SequenceMatcher
import json
import os
from pathlib import Path
import re
import tempfile

from audio import RATE, rms, write_wav


def delivery(pcm, transcript, reference=""):
    duration = len(pcm) / (RATE * 2)
    tokens = re.findall(r"\b[\w’'-]+\b", transcript.lower())
    target = re.findall(r"\b[\w’'-]+\b", reference.lower())
    frames = [rms(pcm[i:i + 640]) for i in range(0, len(pcm), 640)]
    threshold = max(120, max(frames, default=0) * 0.08)
    active = [index for index, level in enumerate(frames) if level >= threshold]
    pauses = [(end - start - 1) * 0.02 for start, end in zip(active, active[1:])
              if end - start >= 21]
    window = (active[-1] - active[0] + 1) * 0.02 if active else duration
    pace = round(60 * len(tokens) / window) if window else 0
    missing = []
    if target:
        for tag, first, last, _, _ in SequenceMatcher(None, target, tokens, autojunk=False).get_opcodes():
            if tag in {"delete", "replace"}:
                missing.extend(target[first:last])
    tip = "Try a short pause between ideas and replay the take."
    if not tokens:
        tip = "Move closer to the mic and try again."
    elif pace > 180:
        tip = "Try a slower take with a pause after the main point."
    elif missing:
        tip = "Replay the take and check the words marked different by transcription."
    return {"transcript": transcript, "duration_seconds": round(duration, 2),
            "estimated_words_per_minute": pace, "pauses_over_400ms": len(pauses),
            "longest_pause_seconds": round(max(pauses, default=0), 2),
            "reference_words_to_check": missing, "practice_tip": tip}


def pronunciation(pcm, reference, locale):
    import azure.cognitiveservices.speech as speech
    if not reference.strip() or len(pcm) > 30 * RATE * 2:
        raise ValueError("Acoustic assessment requires a reference phrase and at most 30 seconds.")
    key = os.environ.get("AZURE_SPEECH_KEY")
    region = os.environ.get("AZURE_SPEECH_REGION")
    if not key or not region:
        raise ValueError("Set AZURE_SPEECH_KEY and AZURE_SPEECH_REGION.")
    with tempfile.TemporaryDirectory(prefix="speech-coach-") as directory:
        path = Path(directory) / "take.wav"
        write_wav(path, pcm)
        config = speech.SpeechConfig(subscription=key, region=region)
        recognizer = speech.SpeechRecognizer(speech_config=config, language=locale,
                                               audio_config=speech.audio.AudioConfig(filename=str(path)))
        assessment = speech.PronunciationAssessmentConfig(
            reference_text=reference, grading_system=speech.PronunciationAssessmentGradingSystem.HundredMark,
            granularity=speech.PronunciationAssessmentGranularity.Phoneme, enable_miscue=True)
        if locale.lower() == "en-us":
            assessment.enable_prosody_assessment()
        assessment.apply_to(recognizer)
        result = recognizer.recognize_once()
        if result.reason != speech.ResultReason.RecognizedSpeech:
            raise RuntimeError("Azure could not assess the recording. Try a short, clear take.")
        detail = json.loads(result.json)["NBest"][0]
        words = []
        for word in detail.get("Words", []):
            words.append({"word": word["Word"], **word.get("PronunciationAssessment", {}),
                          "phonemes": [{"sound": phone.get("Phoneme"),
                                        "accuracy": phone.get("PronunciationAssessment", {}).get("AccuracyScore")}
                                       for phone in word.get("Phonemes", [])]})
        return {"overall": detail.get("PronunciationAssessment", {}), "words": words}
