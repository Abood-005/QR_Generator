"""
QR Code Generator - Simple UI

Run:
  python qr_app.py

A small desktop app to make a QR code with your logo in the center.
Type a URL, pick a logo, tweak a couple of sliders, and save.
All the heavy lifting lives in qr_generator.py.
"""

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from qr_generator import generate_qr

PREVIEW_SIZE = 380


class QRApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("QR Code Generator")
        root.minsize(720, 480)
        root.configure(bg="#f4f4f6")

        self.logo_path = tk.StringVar(value="")
        self.url = tk.StringVar(value="https://example.com")
        self.logo_size = tk.IntVar(value=18)
        self.shape = tk.StringVar(value="Auto")
        self.use_badge = tk.BooleanVar(value=True)

        self._preview_img = None          # keeps a ref so Tk won't GC it
        self._last_full_image = None      # last generated full-res PIL image
        self._debounce_id = None

        self._build_layout()
        self._schedule_render()

    # ---------- layout ----------
    def _build_layout(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TLabel", background="#f4f4f6", font=("Segoe UI", 10))
        style.configure("Head.TLabel", background="#f4f4f6", font=("Segoe UI", 15, "bold"))
        style.configure("TButton", font=("Segoe UI", 10), padding=6)
        style.configure("Accent.TButton", font=("Segoe UI", 10, "bold"), padding=8)

        container = tk.Frame(self.root, bg="#f4f4f6")
        container.pack(fill="both", expand=True, padx=16, pady=16)

        # left: controls
        left = tk.Frame(container, bg="#f4f4f6")
        left.pack(side="left", fill="y", padx=(0, 16))

        ttk.Label(left, text="QR Code Generator", style="Head.TLabel").pack(anchor="w", pady=(0, 12))

        ttk.Label(left, text="URL or text").pack(anchor="w")
        url_entry = ttk.Entry(left, textvariable=self.url, width=38, font=("Segoe UI", 10))
        url_entry.pack(anchor="w", pady=(2, 14))
        url_entry.bind("<KeyRelease>", lambda _e: self._schedule_render())

        ttk.Label(left, text="Logo image").pack(anchor="w")
        logo_row = tk.Frame(left, bg="#f4f4f6")
        logo_row.pack(anchor="w", fill="x", pady=(2, 14))
        self.logo_label = ttk.Label(logo_row, text="No logo selected", foreground="#777")
        self.logo_label.pack(side="left")
        ttk.Button(logo_row, text="Browse…", command=self._pick_logo).pack(side="right")

        ttk.Label(left, text="Logo size").pack(anchor="w")
        size_scale = ttk.Scale(
            left, from_=6, to=30, orient="horizontal", length=240,
            command=self._on_size_change,
        )
        size_scale.set(self.logo_size.get())
        size_scale.pack(anchor="w", pady=(2, 4))
        self.size_value_label = ttk.Label(left, text=f"{self.logo_size.get()}%", foreground="#555")
        self.size_value_label.pack(anchor="w", pady=(0, 14))

        ttk.Label(left, text="Logo shape").pack(anchor="w")
        shape_box = ttk.Combobox(
            left, textvariable=self.shape, state="readonly", width=20,
            values=["Auto", "Circle", "Square"],
        )
        shape_box.pack(anchor="w", pady=(2, 14))
        shape_box.bind("<<ComboboxSelected>>", lambda _e: self._schedule_render())

        ttk.Checkbutton(
            left, text="Badge + soft shadow (blend)", variable=self.use_badge,
            command=self._schedule_render,
        ).pack(anchor="w", pady=(0, 18))

        ttk.Button(left, text="Save QR code…", style="Accent.TButton",
                   command=self._save).pack(anchor="w", fill="x")

        self.status = ttk.Label(left, text="", foreground="#2a7", font=("Segoe UI", 9))
        self.status.pack(anchor="w", pady=(10, 0))

        # right: preview
        right = tk.Frame(container, bg="#ffffff", highlightbackground="#ddd",
                         highlightthickness=1)
        right.pack(side="right", fill="both", expand=True)
        self.preview = tk.Label(right, bg="#ffffff", text="Preview", fg="#bbb",
                                font=("Segoe UI", 11))
        self.preview.pack(fill="both", expand=True, padx=20, pady=20)

    # ---------- actions ----------
    def _pick_logo(self):
        path = filedialog.askopenfilename(
            title="Choose a logo",
            filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.bmp"), ("All files", "*.*")],
        )
        if path:
            self.logo_path.set(path)
            name = path.replace("\\", "/").split("/")[-1]
            self.logo_label.config(text=name[:28], foreground="#333")
            self._schedule_render()

    def _on_size_change(self, value):
        # ttk.Scale passes the new value as a string; round to int for the generator
        val = int(round(float(value)))
        self.logo_size.set(val)
        self.size_value_label.config(text=f"{val}%")
        self._schedule_render()

    def _schedule_render(self):
        if self._debounce_id is not None:
            self.root.after_cancel(self._debounce_id)
        self._debounce_id = self.root.after(250, self._render)

    def _render(self):
        self._debounce_id = None
        url = self.url.get().strip()
        logo = self.logo_path.get().strip()
        if not url or not logo:
            self.preview.config(image="", text="Pick a logo and enter a URL")
            self._preview_img = None
            return
        # map the single Shape choice onto the generator's logo/badge options
        shape = self.shape.get()
        if shape == "Circle":
            logo_shape, badge_shape, rounded = "circle", "circle", False
        elif shape == "Square":
            logo_shape, badge_shape, rounded = "square", "rounded", True
        else:  # Auto
            logo_shape, badge_shape, rounded = "auto", "auto", False

        try:
            _, full_img = generate_qr(
                url=url,
                logo_path=logo,
                output="",  # empty => don't write to disk, just return the image
                color="#000000",
                bg="#ffffff",
                logo_size_pct=self.logo_size.get(),
                logo_shape=logo_shape,
                rounded=rounded,
                padding=0,
                quiet_zone=2,
                size=1000,
                trim_logo=True,
                logo_badge=self.use_badge.get(),
                badge_shape=badge_shape,
                logo_padding=10,
                glow=False,
                badge_shadow=True,
            )
        except Exception as exc:
            self.preview.config(image="", text=f"Could not generate:\n{exc}")
            self._preview_img = None
            self._last_full_image = None
            return

        self._last_full_image = full_img
        shown = full_img.copy()
        shown.thumbnail((PREVIEW_SIZE, PREVIEW_SIZE), Image.LANCZOS)
        self._preview_img = ImageTk.PhotoImage(shown)
        self.preview.config(image=self._preview_img, text="")

    def _save(self):
        if self._last_full_image is None:
            messagebox.showwarning("Nothing to save", "Generate a QR code first.")
            return
        path = filedialog.asksaveasfilename(
            title="Save QR code",
            defaultextension=".png",
            initialfile="qr_code.png",
            filetypes=[("PNG image", "*.png")],
        )
        if not path:
            return
        self._last_full_image.save(path, format="PNG", dpi=(300, 300), optimize=True)
        self.status.config(text=f"Saved: {path.replace(chr(92), '/').split('/')[-1]}")


def main():
    root = tk.Tk()
    QRApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
