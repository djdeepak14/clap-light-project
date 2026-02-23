import sounddevice as sd
import numpy as np
import tkinter as tk
from tkinter import ttk
import threading
import time
import queue
import platform
import os
import sys

# ────────────────────────────────────────────────
# CONFIGURATION
# ────────────────────────────────────────────────

SAMPLE_RATE     = 44100
CHANNELS        = 1
BLOCK_SIZE      = 1024
CLAP_THRESHOLD  = 0.45          # adjust live with slider
COOLDOWN        = 0.65
DOUBLE_CLAP_MAX_GAP = 0.42      # time window for double clap detection

BEEP_ENABLED    = True          # master switch for sound feedback

# ────────────────────────────────────────────────
# GLOBALS
# ────────────────────────────────────────────────

q = queue.Queue(maxsize=2)
last_clap_time = 0.0
clap_count_buffer = 0
light_on = False
sound_on = True                 # sound feedback toggle (controlled by double clap)

# ────────────────────────────────────────────────
# CROSS-PLATFORM CLICK FEEDBACK
# ────────────────────────────────────────────────

def play_click():
    if not (sound_on and BEEP_ENABLED):
        return

    sys_name = platform.system()

    if sys_name == "Darwin":           # macOS
        # Ping.aiff is short & crisp – good for clap feedback
        os.system("afplay /System/Library/Sounds/Ping.aiff &")  # & = non-blocking
    elif sys_name == "Windows":
        try:
            import winsound
            winsound.Beep(1800, 60)     # short high beep
        except:
            print("\a", end="", flush=True)
    else:                               # Linux / fallback
        print("\a", end="", flush=True) # terminal bell


# ────────────────────────────────────────────────
# AUDIO CALLBACK (runs in sounddevice thread)
# ────────────────────────────────────────────────

def audio_callback(indata, frames, time_info, status):
    global last_clap_time, clap_count_buffer

    # Simple RMS energy
    volume = np.sqrt(np.mean(indata**2)) * 22
    now = time.time()

    if volume > CLAP_THRESHOLD and (now - last_clap_time) > 0.12:
        if (now - last_clap_time) < DOUBLE_CLAP_MAX_GAP:
            clap_count_buffer = 2
        else:
            clap_count_buffer = 1

        last_clap_time = now

        try:
            q.put_nowait("clap_detected")
        except queue.Full:
            pass


# ────────────────────────────────────────────────
# CLAP PROCESSING (runs in main/GUI thread)
# ────────────────────────────────────────────────

def process_clap_buffer():
    global clap_count_buffer

    if clap_count_buffer == 0:
        return

    count = clap_count_buffer
    clap_count_buffer = 0

    play_click()  # audible feedback for every recognized clap pattern

    if count == 1:
        toggle_light()
        status_label.config(text="Single clap → Light toggled")
    elif count == 2:
        toggle_sound_feedback()
        status_label.config(text="Double clap → Sound feedback toggled")

    root.after(1600, clear_status)


def clear_status():
    txt = "Light ON" if light_on else "Light OFF"
    if not sound_on:
        txt += "  (beep off)"
    status_label.config(text=txt)


def toggle_light():
    global light_on
    light_on = not light_on
    color = "#ffeb3b" if light_on else "#424242"
    canvas.itemconfig(light_circle, fill=color)
    update_background()


def toggle_sound_feedback():
    global sound_on
    sound_on = not sound_on
    update_background()


def update_background():
    if light_on:
        bg = "#1a1a0f"
        fg = "#ffeb3b"
    else:
        bg = "#0d1117"
        fg = "#c9d1d9" if sound_on else "#777"

    root.configure(bg=bg)
    canvas.configure(bg=bg)
    status_label.configure(bg=bg, fg=fg)


# ────────────────────────────────────────────────
# GUI SETUP
# ────────────────────────────────────────────────

root = tk.Tk()
root.title("Clap Light + Sound • macOS")
root.geometry("360x580")
root.configure(bg="#0d1117")
root.resizable(False, False)

tk.Label(root, text="Clap Control", font=("Helvetica", 18, "bold"),
         fg="#e0e0e0", bg="#0d1117").pack(pady=(30, 6))

canvas = tk.Canvas(root, width=240, height=240, bg="#0d1117", highlightthickness=0)
canvas.pack(pady=10)

light_circle = canvas.create_oval(20, 20, 220, 220, fill="#424242", outline="#555", width=4)
canvas.create_oval(50, 50, 190, 190, fill="#2a2a2a", outline="")

status_label = tk.Label(root,
                        text="Light OFF",
                        font=("Helvetica", 14),
                        fg="#c9d1d9", bg="#0d1117")
status_label.pack(pady=(10, 25))

# ── Sensitivity slider ───────────────────────────
frame = tk.Frame(root, bg="#0d1117")
frame.pack(pady=10)

tk.Label(frame, text="Clap threshold:", fg="#aaa", bg="#0d1117").pack(side="left", padx=8)

slider = ttk.Scale(frame, from_=0.15, to=1.0, orient="horizontal", length=180,
                   value=CLAP_THRESHOLD)
slider.pack(side="left")

value_lbl = tk.Label(frame, text=f"{CLAP_THRESHOLD:.2f}", fg="#88ff88", bg="#0d1117",
                     font=("Consolas", 11), width=6)
value_lbl.pack(side="left", padx=8)

def on_slider(v):
    global CLAP_THRESHOLD
    CLAP_THRESHOLD = float(v)
    value_lbl.config(text=f"{float(v):.2f}")

slider.config(command=on_slider)

# ── Legend / help text ───────────────────────────
tk.Label(root,
         text="• Single clap   →  toggle light\n"
              "• Double clap   →  toggle beep sound",
         justify="left", fg="#888", bg="#0d1117", font=("Helvetica", 11)).pack(pady=20)

# ────────────────────────────────────────────────
# AUDIO THREAD
# ────────────────────────────────────────────────

def audio_loop():
    try:
        with sd.InputStream(samplerate=SAMPLE_RATE,
                            channels=CHANNELS,
                            blocksize=BLOCK_SIZE,
                            callback=audio_callback):
            while True:
                time.sleep(0.35)
    except Exception as e:
        q.put(f"Audio error: {str(e)}")


threading.Thread(target=audio_loop, daemon=True).start()

# ── Queue checker (polls for clap events) ────────
def check_queue():
    try:
        msg = q.get_nowait()
        if msg == "clap_detected":
            process_clap_buffer()
        elif isinstance(msg, str) and "error" in msg.lower():
            status_label.config(text=msg, fg="salmon")
    except queue.Empty:
        pass
    root.after(120, check_queue)

root.after(400, check_queue)

# ── Start ────────────────────────────────────────
update_background()     # set initial colors
root.mainloop()