"""Desktop captions, handoff review, and practice."""
from collections import deque
from datetime import datetime, timedelta
from queue import Empty, Queue
from threading import Event, Thread
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from audio import play, record, speak
from coach import delivery, pronunciation
from handoff import Board, save_reminder
from live import captions


def run(args, engine_factory):
    from speech import DEMO

    root = tk.Tk()
    root.title("Speech Recognition · Live Captions")
    root.geometry("920x700")
    root.minsize(690, 520)
    notebook = ttk.Notebook(root)
    notebook.pack(fill="both", expand=True, padx=12, pady=12)
    live = ttk.Frame(notebook, padding=12)
    practice = ttk.Frame(notebook, padding=12)
    notebook.add(live, text="Live captions & handoff")
    notebook.add(practice, text="Practice")

    board = Board()
    history = deque(maxlen=30)
    events = Queue()
    stop = Event()
    status = tk.StringVar(value="Ready")
    noisy = tk.BooleanVar(value=True)
    flag = tk.StringVar()
    last_take = None
    busy = False

    def output_widget(parent, height):
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True, pady=6)
        box = tk.Text(frame, height=height, wrap="word", state="disabled", padx=10, pady=8)
        bar = ttk.Scrollbar(frame, command=box.yview)
        box.configure(yscrollcommand=bar.set)
        box.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        return box

    def show(box, text, tag=None):
        box.configure(state="normal")
        box.delete("1.0", "end")
        box.insert("1.0", text, tag)
        box.configure(state="disabled")
        box.see("end")

    def render_captions():
        caption.configure(state="normal")
        caption.delete("1.0", "end")
        term = flag.get().strip().casefold()
        for line in history:
            marked = term and term in line.casefold()
            caption.insert("end", ("FLAG  " if marked else "") + line + "\n", "flag" if marked else "")
        caption.configure(state="disabled")
        caption.see("end")

    def add_caption(text):
        history.append(text)
        board.ingest(text)
        render_captions()
        render_board()

    def render_board():
        selected = table.selection()
        table.delete(*table.get_children())
        for row in board.rows.values():
            table.insert("", "end", iid=row.item,
                         values=(row.item, row.status or "—", row.owner or "—", row.follow_up or "—"))
        if selected and table.exists(selected[0]):
            table.selection_set(selected[0])

    def launch():
        start.configure(state="disabled")
        stop_button.configure(state="normal")
        practice_record.configure(state="disabled")
        preview.configure(state="disabled")
        stop.clear()
        try:
            recognizer = engine_factory(args)
        except Exception as error:
            events.put(("error", str(error)))
            events.put(("finished", ""))
            return
        Thread(target=captions, args=(recognizer, stop, lambda kind, text: events.put((kind, text)),
                                      args.device, noisy.get()), daemon=True).start()

    def finish():
        stop_button.configure(state="disabled")
        status.set("Finishing current captions…")
        stop.set()

    def catch_up():
        messagebox.showinfo("Catch me up", "\n\n".join(list(history)[-5:]) or "No captions yet.")

    def evidence():
        selected = table.selection()
        if selected:
            row = board.rows[selected[0]]
            messagebox.showinfo(row.item, "\n\n".join(row.evidence))

    def edit_row():
        selected = table.selection()
        if not selected:
            return
        row = board.rows[selected[0]]
        fields = (("status", "Status"), ("owner", "Follow-up owner"), ("follow_up", "Follow-up time"))
        updated = {}
        for field, label in fields:
            value = simpledialog.askstring(row.item, label, initialvalue=getattr(row, field))
            if value is None:
                return
            updated[field] = value.strip()
        for field, value in updated.items():
            setattr(row, field, value)
        render_board()

    def save():
        if not board.rows:
            return
        if not messagebox.askyesno("Confirm handoff", "Save the displayed handoff rows and their source phrases?"):
            return
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("Handoff", "*.json")])
        if path:
            try:
                board.save(path)
                status.set(f"Saved {path}")
            except OSError as error:
                messagebox.showerror("Could not save", str(error))

    def remind():
        selected = table.selection()
        if not selected or not args.jarvis:
            return
        row = board.rows[selected[0]]
        title = simpledialog.askstring("Jarvis reminder", "Reminder title", initialvalue=f"Follow up on {row.item}")
        if not title:
            return
        at = simpledialog.askstring("Jarvis reminder",
                                    f"Confirm the date and time (YYYY-MM-DD HH:MM).\nHeard: {row.follow_up or 'no time'}",
                                    initialvalue=(datetime.now() + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M"))
        if at and messagebox.askyesno("Save to Jarvis", f"{title}\n{at}"):
            try:
                save_reminder(args.jarvis, title, at)
                status.set("Reminder saved to Jarvis.")
            except Exception as error:
                messagebox.showerror("Jarvis reminder", str(error))

    controls = ttk.Frame(live)
    controls.pack(fill="x")
    start = ttk.Button(controls, text="Start microphone", command=launch)
    start.pack(side="left")
    stop_button = ttk.Button(controls, text="Stop", command=finish, state="disabled")
    stop_button.pack(side="left", padx=4)
    ttk.Checkbutton(controls, text="Noisy room", variable=noisy).pack(side="left", padx=8)
    ttk.Button(controls, text="Catch me up", command=catch_up).pack(side="right")
    def show_demo():
        for line in DEMO:
            add_caption(line)
        preview.configure(state="disabled")

    preview = ttk.Button(controls, text="Freezer demo", command=show_demo)
    preview.pack(side="right", padx=4)
    watch = ttk.Frame(live)
    watch.pack(fill="x", pady=(8, 0))
    ttk.Label(watch, text="Flag a word or phrase").pack(side="left")
    ttk.Entry(watch, textvariable=flag, width=30).pack(side="left", padx=6)
    caption = output_widget(live, 9)
    caption.tag_configure("flag", background="#ffe68e", foreground="#202020")
    caption.configure(font=("TkDefaultFont", 16))
    flag.trace_add("write", lambda *_: render_captions())
    table = ttk.Treeview(live, columns=("Item", "Status", "Owner", "Follow-up"),
                         show="headings", selectmode="browse", height=5)
    for column, width in (("Item", 120), ("Status", 290), ("Owner", 130), ("Follow-up", 110)):
        table.heading(column, text=column)
        table.column(column, width=width, minwidth=85)
    table.pack(fill="x")
    table.bind("<Double-1>", lambda _: evidence())
    review = ttk.Frame(live)
    review.pack(fill="x", pady=6)
    ttk.Button(review, text="Show source captions", command=evidence).pack(side="left")
    ttk.Button(review, text="Edit row", command=edit_row).pack(side="left", padx=5)
    ttk.Button(review, text="Confirm and save handoff", command=save).pack(side="left", padx=5)
    ttk.Button(review, text="Save to Jarvis", command=remind,
               state="normal" if args.jarvis else "disabled").pack(side="left")

    reference = tk.StringVar(value="Order sixty is ready for pickup at five.")
    locale = tk.StringVar(value="en-US")
    length = tk.StringVar(value="8")
    ttk.Label(practice, text="Reference phrase or presentation excerpt").pack(anchor="w")
    ttk.Entry(practice, textvariable=reference).pack(fill="x", pady=6)
    options = ttk.Frame(practice)
    options.pack(fill="x")
    ttk.Label(options, text="Seconds").pack(side="left")
    ttk.Entry(options, textvariable=length, width=5).pack(side="left", padx=6)
    ttk.Label(options, text="Assessment locale").pack(side="left")
    ttk.Entry(options, textvariable=locale, width=9).pack(side="left", padx=6)

    def practice_action(action):
        nonlocal busy
        if busy or str(stop_button.cget("state")) != "disabled" or str(start.cget("state")) == "disabled":
            return
        phrase = reference.get()
        chosen_locale = locale.get()
        try:
            seconds = float(length.get())
        except ValueError:
            messagebox.showerror("Practice", "Enter a recording duration in seconds.")
            return
        if action in {"azure", "replay"} and last_take is None:
            return
        if action == "azure" and not messagebox.askyesno(
            "Azure pronunciation assessment", "Send the latest audio take and reference phrase to Microsoft Azure?"):
            return
        if action == "azure" and phrase != last_take[1]:
            messagebox.showerror("Practice", "The reference has changed. Record a fresh take.")
            return
        busy = True
        start.configure(state="disabled")
        status.set("Recording practice take…" if action == "record" else "Working…")

        def work():
            try:
                if action == "record":
                    recognizer = engine_factory(args)
                    pcm = record(seconds, args.device)
                    lines = recognizer.transcribe(pcm)
                    result = delivery(pcm, " ".join(text for _, _, text in lines), phrase)
                    events.put(("take", (pcm, phrase)))
                    events.put(("practice", result))
                elif action == "reference":
                    speak(phrase)
                elif action == "replay":
                    play(last_take[0])
                else:
                    events.put(("practice", pronunciation(last_take[0], phrase, chosen_locale)))
            except Exception as error:
                events.put(("error", str(error)))
            finally:
                events.put(("practice_done", ""))

        Thread(target=work, daemon=True).start()

    actions = ttk.Frame(practice)
    actions.pack(fill="x", pady=6)
    ttk.Button(actions, text="Hear reference", command=lambda: practice_action("reference")).pack(side="left")
    practice_record = ttk.Button(actions, text="Record and review", command=lambda: practice_action("record"))
    practice_record.pack(side="left", padx=5)
    replay = ttk.Button(actions, text="Replay take", command=lambda: practice_action("replay"), state="disabled")
    replay.pack(side="left")
    azure = ttk.Button(actions, text="Assess phonemes with Azure",
                       command=lambda: practice_action("azure"), state="disabled")
    azure.pack(side="left", padx=5)
    results = output_widget(practice, 14)
    ttk.Label(root, textvariable=status, padding=(14, 4)).pack(fill="x")

    def practice_report(value):
        if "transcript" in value:
            missing = ", ".join(value["reference_words_to_check"]) or "None identified"
            return (
                f"Transcript\n{value['transcript'] or 'No speech detected.'}\n\n"
                f"Pace: {value['estimated_words_per_minute']} words/minute (estimated)\n"
                f"Pauses of 0.4s or more: {value['pauses_over_400ms']}\n"
                f"Longest pause: {value['longest_pause_seconds']:.2f}s\n"
                f"Reference words to check: {missing}\n\n{value['practice_tip']}"
            )
        overall = "\n".join(f"{name}: {score}" for name, score in value["overall"].items())
        sounds = []
        for word in value["words"]:
            phones = ", ".join(f"{phone['sound']}: {phone['accuracy']}"
                               for phone in word["phonemes"] if phone["accuracy"] is not None)
            if phones:
                sounds.append(f"{word['word']}  {phones}")
        return "Acoustic assessment\n" + overall + "\n\nSounds by word\n" + (
            "\n".join(sounds) or "No phoneme scores were returned for this take."
        )

    def poll():
        nonlocal busy, last_take
        while True:
            try:
                kind, value = events.get_nowait()
            except Empty:
                break
            if kind == "caption":
                add_caption(value)
            elif kind == "error":
                messagebox.showerror("Speech Recognition", value)
            elif kind == "status":
                status.set(value)
            elif kind == "finished":
                start.configure(state="normal")
                stop_button.configure(state="disabled")
                practice_record.configure(state="normal")
                status.set("Ready")
            elif kind == "take":
                last_take = value
                replay.configure(state="normal")
                azure.configure(state="normal")
            elif kind == "practice":
                show(results, practice_report(value))
            elif kind == "practice_done":
                busy = False
                start.configure(state="normal")
                status.set("Ready")
        root.after(100, poll)

    def close():
        stop.set()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", close)
    if args.demo:
        show_demo()
    poll()
    root.mainloop()
