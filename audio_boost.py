#!/usr/bin/env python3
"""
Bass Boost & Volume Boost - PC Audio Enhancer

Loads a WAV file, applies a low-shelf bass boost and overall volume gain,
then saves the result to a new WAV file.

Requires: numpy
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import numpy as np


def read_wav(path):
    """Read a WAV file using the standard library wave module."""
    import wave

    with wave.open(path, "rb") as wf:
        n_channels = wf.getnchannels()
        sample_width = wf.getsampwidth()
        framerate = wf.getframerate()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)

    if sample_width == 2:
        dtype = np.int16
    elif sample_width == 4:
        dtype = np.int32
    elif sample_width == 1:
        dtype = np.uint8
    else:
        raise ValueError(f"Unsupported sample width: {sample_width} bytes")

    data = np.frombuffer(raw, dtype=dtype)

    if dtype == np.uint8:
        # unsigned 8-bit -> center around 0
        data = (data.astype(np.int32) - 128).astype(np.int16)

    if n_channels > 1:
        data = data.reshape(-1, n_channels)

    return data, framerate


def write_wav(path, data, framerate):
    """Write a WAV file using the standard library wave module."""
    import wave

    data = np.clip(data, -32768, 32767).astype(np.int16)

    if data.ndim == 1:
        n_channels = 1
    else:
        n_channels = data.shape[1]

    with wave.open(path, "wb") as wf:
        wf.setnchannels(n_channels)
        wf.setsampwidth(2)
        wf.setframerate(framerate)
        wf.writeframes(data.tobytes())


def db_to_linear(db):
    return 10.0 ** (db / 20.0)


def apply_bass_and_volume(samples, framerate, bass_db, volume_db, bass_cutoff=300.0):
    """
    Apply bass boost (low-shelf) and volume boost using FFT.

    samples: numpy array, shape (n,) or (n, channels), int16
    framerate: sample rate in Hz
    bass_db: bass boost in dB (positive = boost)
    volume_db: overall volume in dB
    bass_cutoff: frequency (Hz) below which bass is boosted
    """
    is_mono = samples.ndim == 1
    if is_mono:
        samples = samples[:, None]

    n_channels = samples.shape[1]
    processed = np.zeros_like(samples, dtype=np.float64)

    volume_factor = db_to_linear(volume_db)
    bass_factor = db_to_linear(bass_db)

    for ch in range(n_channels):
        channel = samples[:, ch].astype(np.float64)
        n = len(channel)

        # FFT
        spectrum = np.fft.rfft(channel)
        freqs = np.fft.rfftfreq(n, d=1.0 / framerate)

        # Build a smooth low-shelf shelf: full bass gain below cutoff,
        # tapering to unity between cutoff and cutoff * 2.
        shelf = np.ones_like(freqs)
        below = freqs <= bass_cutoff
        above = freqs > bass_cutoff * 2.0
        mid = ~(below | above)

        shelf[below] = bass_factor
        # smooth cosine taper in the transition band
        if np.any(mid):
            t = (freqs[mid] - bass_cutoff) / (bass_cutoff * 2.0 - bass_cutoff)
            # 1 at cutoff, bass_factor at cutoff*2; we invert so low freqs get bass_factor
            blend = 0.5 * (1.0 - np.cos(np.pi * t))  # 0 -> 1
            shelf[mid] = 1.0 + (bass_factor - 1.0) * (1.0 - blend)

        spectrum *= shelf * volume_factor

        processed[:, ch] = np.fft.irfft(spectrum, n=n)

    if is_mono:
        processed = processed[:, 0]

    return processed


class AudioBoostApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Bass Boost & Volume Boost")
        self.geometry("420x320")
        self.resizable(False, False)

        self.input_path = tk.StringVar()
        self.output_path = tk.StringVar()
        self.bass_db = tk.DoubleVar(value=6.0)
        self.volume_db = tk.DoubleVar(value=6.0)
        self.sample_rate = None

        self._build_ui()

    def _build_ui(self):
        pad = {"padx": 12, "pady": 8}

        # File selection
        frame = ttk.Frame(self)
        frame.pack(fill="x", **pad)

        ttk.Label(frame, text="Input WAV:").pack(anchor="w")
        row = ttk.Frame(frame)
        row.pack(fill="x", pady=(0, 8))
        ttk.Entry(row, textvariable=self.input_path).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Browse", command=self.browse_input).pack(side="left", padx=(6, 0))

        # Controls
        ctrl = ttk.LabelFrame(self, text="Controls")
        ctrl.pack(fill="x", **pad)

        self._add_slider(ctrl, "Bass Boost (dB)", self.bass_db, -24, 24)
        self._add_slider(ctrl, "Volume Boost (dB)", self.volume_db, -24, 24)

        # Output
        out_frame = ttk.Frame(self)
        out_frame.pack(fill="x", **pad)

        ttk.Label(out_frame, text="Output WAV:").pack(anchor="w")
        out_row = ttk.Frame(out_frame)
        out_row.pack(fill="x", pady=(0, 8))
        ttk.Entry(out_row, textvariable=self.output_path).pack(side="left", fill="x", expand=True)
        ttk.Button(out_row, text="Browse", command=self.browse_output).pack(side="left", padx=(6, 0))

        # Process button + status
        btn_frame = ttk.Frame(self)
        btn_frame.pack(fill="x", **pad)
        ttk.Button(btn_frame, text="Process & Save", command=self.process).pack(side="left")

        self.status = ttk.Label(self, text="", foreground="green")
        self.status.pack(anchor="w", padx=12, pady=(0, 8))

    def _add_slider(self, parent, label, var, vmin, vmax):
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text=label, width=18).pack(side="left")
        scale = ttk.Scale(row, from_=vmin, to=vmax, variable=var, orient="horizontal")
        scale.pack(side="left", fill="x", expand=True, padx=(0, 6))
        val_label = ttk.Label(row, textvariable=var, width=5)
        val_label.pack(side="left")
        # keep label synced
        var.trace_add("write", lambda *_: val_label.config(text=f"{var.get():.1f}"))

    def browse_input(self):
        path = filedialog.askopenfilename(
            title="Select input WAV",
            filetypes=[("WAV files", "*.wav"), ("All files", "*.*")],
        )
        if path:
            self.input_path.set(path)
            if not self.output_path.get():
                self.output_path.set(path.replace(".wav", "_boosted.wav"))

    def browse_output(self):
        path = filedialog.asksaveasfilename(
            title="Save boosted WAV",
            defaultextension=".wav",
            filetypes=[("WAV files", "*.wav"), ("All files", "*.*")],
        )
        if path:
            self.output_path.set(path)

    def process(self):
        inp = self.input_path.get()
        out = self.output_path.get()
        if not inp or not out:
            messagebox.showerror("Error", "Please select both input and output files.")
            return

        try:
            samples, framerate = read_wav(inp)
        except Exception as exc:
            messagebox.showerror("Error", f"Failed to read WAV:\n{exc}")
            return

        self.sample_rate = framerate

        try:
            boosted = apply_bass_and_volume(
                samples,
                framerate,
                self.bass_db.get(),
                self.volume_db.get(),
            )
            write_wav(out, boosted, framerate)
        except Exception as exc:
            messagebox.showerror("Error", f"Failed to process:\n{exc}")
            return

        self.status.config(text=f"Saved: {out}", foreground="green")
        messagebox.showinfo("Done", f"Boosted audio saved to:\n{out}")


def main():
    app = AudioBoostApp()
    app.mainloop()


if __name__ == "__main__":
    main()
