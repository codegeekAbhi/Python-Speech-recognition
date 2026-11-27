# Python Speech Recognition

A local speech toolkit with live captions, structured shift handoffs, and speaking practice. The original recording, recognition, and text-to-speech filenames still work as command entry points.

## Try the handoff demo

Use Python 3.10 or later. A current Python installation with Tk is needed for the desktop window. No microphone, cloud account, or model is needed for the demo.

```sh
python3 speech.py app --demo
python3 speech.py handoff --demo
```

The demo restores Freezer 2, leaves Freezer 3 down, records that Maya called the vendor, and changes the proposed follow-up from 4:00 to 5:00. The owner remains blank because nobody takes responsibility for that follow-up. Select Freezer 3 and use **Show source captions** to see both times. Edit the row if needed, then confirm it before saving JSON.

## Microphone and offline transcription

On Windows, substitute `py` for `python3` if appropriate.

1. Run `python3 -m pip install -r requirements.txt`.
2. Install a recent [whisper.cpp](https://github.com/ggml-org/whisper.cpp) build with `whisper-cli` and download a multilingual model such as `ggml-base.bin`. Pass the executable path with `--binary` if it is outside PATH.
3. Allow microphone access for your terminal or Python when your OS asks. Use `python3 speech.py devices` and pass `--device INDEX` if you need a different microphone. Use an input device that supports 16 kHz mono capture.

```sh
python3 speech.py app --model /path/to/ggml-base.bin --glossary glossary.example.txt
python3 speech.py live --model /path/to/ggml-base.bin --noisy --flag freezer
python3 speech.py transcribe sample.wav --model /path/to/ggml-base.bin --output sample.srt
```

Live captions arrive in short speech segments. Capture and inference run separately. If the engine falls behind, the app reports dropped segments. The Noisy room toggle uses a one-second room calibration, a high-pass filter, and attenuation of quieter frames. Optionally use `--vad-model /path/to/ggml-silero.bin` for whisper.cpp's speech detection too.

Use a multilingual model with `--language auto` or choose a language explicitly. The glossary conditions the decoder on names and phrases you provide. Add repeated transcription corrections to a copy of the example glossary. This is vocabulary biasing, and it does not retrain the model for an accent. Recognition can still struggle with heavy noise, cross-talk, and language switches within an utterance. The app does not separate multiple overlapping speakers.

**Catch me up** shows the last five captions. A watch phrase highlights matching captions. The desktop keeps the last 30 captions in memory and retains phrases associated with handoff rows for review. Live audio is handled in bounded chunks and temporary WAV inputs are removed after each inference. There is no automatic transcript archive. WAV inputs should be 16 kHz, mono, PCM 16-bit.

## Save a handoff and set a reminder

Try phrases like these, one update per sentence:

- “Freezer three is still down.”
- “Maya called the vendor.”
- “Jordan will follow up.”
- “Check back at four.”
- “Actually, make that five.”

The built-in handoff rules handle equipment items such as freezers, fridges, ovens, and registers followed by an ID. Review the row and source captions before saving. For Jarvis Today integration, launch with `--jarvis /path/to/Jarvis/jarvis.py`. Select a row, use **Save to Jarvis**, and specify the full date and the 24-hour time. Jarvis schedules it through its existing task command. Keep the Jarvis reminder runner active for notifications.

## Pronunciation and presentation practice

Start **Practice**, enter a reference phrase, and record a take. Use **Hear reference** to hear it spoken and **Replay take** to listen to yourself. The local review estimates pace and pauses and highlights differences from the reference transcript. These are delivery cues and can be affected by recognition mistakes.

For acoustic phoneme scoring, install the optional [Azure Speech SDK](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/how-to-pronunciation-assessment), set `AZURE_SPEECH_KEY` and `AZURE_SPEECH_REGION`, then press **Assess phonemes with Azure** after recording. That action asks before uploading the take and the reference phrase. Use a reference phrase and a take of 30 seconds or less. The app requests prosody for en-US. Available scores vary with the locale and service response.

```sh
python3 -m pip install -r requirements-azure.txt
python3 speech.py coach --model /path/to/ggml-base.bin --reference "Order sixty is ready." --hear-reference --replay
```

Add `--azure --locale en-US` to the CLI command to send the take for acoustic scoring. Ordinary captions and the base coaching workflow run without cloud calls after model setup.

## Original scripts

```sh
python3 "recording the audio" handoff.wav --seconds 8
python3 "Voice recognition.py" handoff.wav --model /path/to/ggml-base.bin
python3 "text to speech convert" "The follow-up is at five."
```

Recording defaults to a timestamped filename and refuses to overwrite a file. Transcribing the microphone only saves the source recording if you pass `--save-audio`. Text-to-speech uses installed system voices on Mac and Windows. Use `python3 speech.py --help` for the consolidated interface.
