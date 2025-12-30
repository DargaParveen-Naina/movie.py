
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import sqlite3
import os
import uuid
import json
import datetime

# Optional imports
try:
    from PIL import Image, ImageTk, ImageDraw, ImageFont
    PIL_AVAILABLE = True
except Exception:
    PIL_AVAILABLE = False

try:
    import qrcode
    QRCODE_AVAILABLE = True
except Exception:
    QRCODE_AVAILABLE = False

DB_PATH = "movie_booking.db"
ADMIN_PASSWORD = "admin123"  # change as needed

ROWS = 5
COLS = 8
SEAT_ROWS = [chr(65 + r) for r in range(ROWS)]  # A, B, C, ...
SEAT_IDS = [f"{r}{c+1}" for r in SEAT_ROWS for c in range(COLS)]


# -------------------------
# Database utilities
# -------------------------
def get_conn():
    return sqlite3.connect(DB_PATH)


def init_db():
    conn = get_conn()
    c = conn.cursor()
    # movies: id, title, price (int), timings (json list), poster_path (text)
    c.execute("""
        CREATE TABLE IF NOT EXISTS movies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            price INTEGER NOT NULL,
            timings TEXT NOT NULL,
            poster_path TEXT
        )
    """)
    # bookings: id, movie_id, timing, seats (json), total, name, email, created_at, ticket_id, qr_path
    c.execute("""
        CREATE TABLE IF NOT EXISTS bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            movie_id INTEGER,
            timing TEXT,
            seats TEXT,
            total INTEGER,
            name TEXT,
            email TEXT,
            created_at TEXT,
            ticket_id TEXT,
            qr_path TEXT
        )
    """)
    conn.commit()
    conn.close()


def seed_default_movies():
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM movies")
    count = c.fetchone()[0]
    if count == 0:
        # insert example movies
        sample = [
            ("KGF Chapter 2", 180, json.dumps(["10:00 AM", "01:00 PM", "04:00 PM"]), None),
            ("Leo", 200, json.dumps(["11:00 AM", "02:30 PM", "07:30 PM"]), None),
            ("Avengers: Endgame", 250, json.dumps(["12:00 PM", "03:30 PM", "08:00 PM"]), None),
            ("Animal",150,json.dumps(["9:00pm","12:00am","8:00am"]),None),
        ]
        c.executemany("INSERT INTO movies (title, price, timings, poster_path) VALUES (?, ?, ?, ?)", sample)
    conn.commit()
    conn.close()


# -------------------------
# Data helpers
# -------------------------
def list_movies():
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT id, title, price, timings, poster_path FROM movies ORDER BY id")
    rows = c.fetchall()
    conn.close()
    movies = []
    for r in rows:
        timings = json.loads(r[3]) if r[3] else []
        movies.append({
            "id": r[0],
            "title": r[1],
            "price": r[2],
            "timings": timings,
            "poster_path": r[4]
        })
    return movies


def add_movie(title, price, timings_list, poster_path=None):
    conn = get_conn()
    c = conn.cursor()
    c.execute("INSERT INTO movies (title, price, timings, poster_path) VALUES ('Saira Narsimha Reddy', 200, 12:00pm,)",
              (title, int(price), json.dumps(timings_list), poster_path))
    conn.commit()
    conn.close()


def get_movie(movie_id):
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT id, title, price, timings, poster_path FROM movies WHERE id = ?", (movie_id,))
    r = c.fetchone()
    conn.close()
    if not r:
        return None
    return {"id": r[0], "title": r[1], "price": r[2], "timings": json.loads(r[3]), "poster_path": r[4]}


def save_booking(movie_id, timing, seats, total, name, email, ticket_id, qr_path=None):
    conn = get_conn()
    c = conn.cursor()
    created_at = datetime.datetime.utcnow().isoformat()
    c.execute(
        "INSERT INTO bookings (movie_id, timing, seats, total, name, email, created_at, ticket_id, qr_path) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (movie_id, timing, json.dumps(seats), total, name, email, created_at, ticket_id, qr_path)
    )
    conn.commit()
    conn.close()


def get_booked_seats(movie_id, timing):
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT seats FROM bookings WHERE movie_id = ? AND timing = ?", (movie_id, timing))
    rows = c.fetchall()
    conn.close()
    booked = set()
    for r in rows:
        seats = json.loads(r[0])
        booked.update(seats)
    return booked


# -------------------------
# Utility: QR generation
# -------------------------
def generate_qr_image(text, out_path):
    if not QRCODE_AVAILABLE or not PIL_AVAILABLE:
        return None
    qr = qrcode.QRCode(box_size=8, border=2)
    qr.add_data(text)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    # add small label under QR with ticket id (optional)
    # create canvas bigger, paste qr and label
    w, h = img.size
    canvas = Image.new("RGB", (w, h + 40), "white")
    canvas.paste(img, (0, 0))
    draw = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.truetype("arial.ttf", 14)
    except Exception:
        font = ImageFont.load_default()
    # center text
    lines = str(text).split("\n")
    y = h + 6
    for line in lines:
        tw, th = draw.textsize(line, font=font)
        draw.text(((w - tw)//2, y), line, fill="black", font=font)
        y += th + 2
    canvas.save(out_path)
    return out_path


# -------------------------
# GUI
# -------------------------
class MovieApp(tk.Tk):
    def _init_(self):
        super()._init_()
        self.title("Movie Ticket Booking (Full)")
        self.geometry("920x520")
        self.configure(bg="#121212")

        init_db()
        seed_default_movies()

        self.movies = list_movies()
        self.selected_movie_id = tk.IntVar(value=self.movies[0]["id"] if self.movies else 0)
        self.selected_timing = tk.StringVar(value="")
        self.selected_seats = set()
        self.poster_img_ref = None  # keep reference to photo

        self.create_widgets()
        self.refresh_movie_list()

    def create_widgets(self):
        # Left panel: movie list + admin button
        left = tk.Frame(self, bg="#1f1f1f", width=320, padx=10, pady=10)
        left.pack(side=tk.LEFT, fill=tk.Y)

        tk.Label(left, text="Movies", font=("Arial", 18, "bold"), bg="#1f1f1f", fg="white").pack(anchor="w")

        self.movie_listbox = tk.Listbox(left, height=10, bg="#222", fg="white", selectbackground="#00adb5", bd=0)
        self.movie_listbox.pack(fill=tk.X, pady=8)
        self.movie_listbox.bind("<<ListboxSelect>>", self.on_movie_select)

        tk.Button(left, text="Admin Panel", bg="#393e46", fg="white", command=self.open_admin_login).pack(fill=tk.X, pady=(6, 12))

        # Poster preview
        self.poster_label = tk.Label(left, text="Poster preview", bg="#1f1f1f", fg="white")
        self.poster_label.pack(anchor="w", pady=(6, 4))
        self.poster_canvas = tk.Label(left, bg="#2b2b2b")
        self.poster_canvas.pack(fill=tk.BOTH, expand=False, pady=(0, 8))

        # Right panel: seat map + booking
        right = tk.Frame(self, bg="#121212", padx=12, pady=12)
        right.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        # Movie title + price + timings
        top = tk.Frame(right, bg="#121212")
        top.pack(fill=tk.X, pady=(0,10))

        self.lbl_title = tk.Label(top, text="", font=("Arial", 20, "bold"), bg="#121212", fg="#00ffd5")
        self.lbl_title.pack(anchor="w")

        self.lbl_price = tk.Label(top, text="", font=("Arial", 14), bg="#121212", fg="white")
        self.lbl_price.pack(anchor="w")

        # timings dropdown
        timing_frame = tk.Frame(right, bg="#121212")
        timing_frame.pack(anchor="w", pady=(8, 10))

        tk.Label(timing_frame, text="Select Timing:", bg="#121212", fg="white").grid(row=0, column=0, sticky="w")
        self.timing_combo = ttk.Combobox(timing_frame, textvariable=self.selected_timing, state="readonly", width=20)
        self.timing_combo.grid(row=0, column=1, padx=8)

        self.timing_combo.bind("<<ComboboxSelected>>", lambda e: self.refresh_seats())

        # seats grid
        seat_frame = tk.LabelFrame(right, text="Select Seats (click)", bg="#121212", fg="white", bd=2)
        seat_frame.pack(fill=tk.BOTH, expand=False, pady=(6,10))

        self.seat_buttons = {}
        for r in range(ROWS):
            for c in range(COLS):
                seat = f"{chr(65+r)}{c+1}"
                btn = tk.Button(seat_frame, text=seat, width=4, height=2, bg="#2d2d2d", fg="white",
                                command=lambda s=seat: self.toggle_seat(s))
                btn.grid(row=r, column=c, padx=4, pady=4)
                self.seat_buttons[seat] = btn

        # selection summary and payment button
        summary_frame = tk.Frame(right, bg="#121212")
        summary_frame.pack(fill=tk.X, pady=(10,0))

        self.lbl_selected = tk.Label(summary_frame, text="Selected Seats: 0", bg="#121212", fg="white")
        self.lbl_selected.pack(anchor="w")

        self.lbl_total = tk.Label(summary_frame, text="Total: ₹0", bg="#121212", fg="white", font=("Arial", 12, "bold"))
        self.lbl_total.pack(anchor="w")

        btn_frame = tk.Frame(right, bg="#121212")
        btn_frame.pack(fill=tk.X, pady=(10,0))

        tk.Button(btn_frame, text="Proceed to Payment", bg="#00adb5", fg="black", command=self.open_payment_page, width=20).pack(side=tk.LEFT)
        tk.Button(btn_frame, text="Refresh Seats", bg="#393e46", fg="white", command=self.refresh_seats).pack(side=tk.LEFT, padx=8)

    def refresh_movie_list(self):
        self.movies = list_movies()
        self.movie_listbox.delete(0, tk.END)
        for m in self.movies:
            self.movie_listbox.insert(tk.END, f"{m['title']}  (₹{m['price']})")
        # select first
        if self.movies:
            self.movie_listbox.selection_set(0)
            self.movie_listbox.event_generate("<<ListboxSelect>>")

    def on_movie_select(self, event=None):
        sel = self.movie_listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        movie = self.movies[idx]
        self.selected_movie_id.set(movie["id"])
        self.lbl_title.config(text=movie["title"])
        self.lbl_price.config(text=f"Ticket: ₹{movie['price']}")
        # fill timings
        timings = movie["timings"]
        self.timing_combo['values'] = timings
        # set first timing if not set
        if timings:
            self.timing_combo.set(timings[0])
            self.selected_timing.set(timings[0])
        else:
            self.timing_combo.set("")
            self.selected_timing.set("")
        # load poster
        self.load_poster(movie.get("poster_path"))
        # refresh seats
        self.refresh_seats()

    def load_poster(self, path):
        # clear first
        self.poster_canvas.config(image="", text="")
        self.poster_img_ref = None
        if path and os.path.exists(path) and PIL_AVAILABLE:
            try:
                img = Image.open(path)
                img = img.resize((280, 360), Image.ANTIALIAS)
                tkimg = ImageTk.PhotoImage(img)
                self.poster_canvas.config(image=tkimg)
                self.poster_img_ref = tkimg
            except Exception as e:
                self.poster_canvas.config(text="Poster load error", fg="white")
        else:
            if path:
                self.poster_canvas.config(text="Poster not found", fg="white")
            else:
                self.poster_canvas.config(text="No poster", fg="white")

    def refresh_seats(self):
        # clear selected seats
        self.selected_seats.clear()
        self.update_selection_display()

        movie_id = self.selected_movie_id.get()
        timing = self.selected_timing.get()
        if not movie_id or not timing:
            # enable all seats as neutral
            for s, btn in self.seat_buttons.items():
                btn.config(state="normal", bg="#2d2d2d")
            return

        booked = get_booked_seats(movie_id, timing)
        for seat, btn in self.seat_buttons.items():
            if seat in booked:
                btn.config(state="disabled", bg="#8b0000")  # booked = dark red
            else:
                btn.config(state="normal", bg="#2d2d2d")

    def toggle_seat(self, seat):
        # toggle only if seat not disabled
        btn = self.seat_buttons[seat]
        if str(btn['state']) == "disabled":
            return
        if seat in self.selected_seats:
            self.selected_seats.remove(seat)
            btn.config(bg="#2d2d2d")
        else:
            self.selected_seats.add(seat)
            btn.config(bg="#00adb5")
        self.update_selection_display()

    def update_selection_display(self):
        count = len(self.selected_seats)
        movie = get_movie(self.selected_movie_id.get())
        price = movie['price'] if movie else 0
        total = count * price
        self.lbl_selected.config(text=f"Selected Seats: {count} ({', '.join(sorted(self.selected_seats))})")
        self.lbl_total.config(text=f"Total: ₹{total}")

    # -------------------------
    # Payment / Booking flow
    # -------------------------
    def open_payment_page(self):
        if not self.selected_seats:
            messagebox.showwarning("No seats", "Select one or more seats first.")
            return
        movie = get_movie(self.selected_movie_id.get())
        timing = self.selected_timing.get()
        if not movie or not timing:
            messagebox.showwarning("Missing timing", "Choose a showtime.")
            return

        self.pay_win = tk.Toplevel(self)
        self.pay_win.title("Payment")
        self.pay_win.geometry("420x380")
        self.pay_win.config(bg="#1b1b1b")

        tk.Label(self.pay_win, text="Payment Details", font=("Arial", 16, "bold"), bg="#1b1b1b", fg="white").pack(pady=8)

        frm = tk.Frame(self.pay_win, bg="#1b1b1b")
        frm.pack(pady=8)

        tk.Label(frm, text="Name:", bg="#1b1b1b", fg="white").grid(row=0, column=0, sticky="e", padx=6, pady=6)
        self.pay_name = tk.Entry(frm, width=30)
        self.pay_name.grid(row=0, column=1, padx=6, pady=6)

        tk.Label(frm, text="Email:", bg="#1b1b1b", fg="white").grid(row=1, column=0, sticky="e", padx=6, pady=6)
        self.pay_email = tk.Entry(frm, width=30)
        self.pay_email.grid(row=1, column=1, padx=6, pady=6)

        tk.Label(frm, text="Card Number (simulated):", bg="#1b1b1b", fg="white").grid(row=2, column=0, sticky="e", padx=6, pady=6)
        self.pay_card = tk.Entry(frm, width=30)
        self.pay_card.grid(row=2, column=1, padx=6, pady=6)

        # summary
        summary_text = f"Movie: {movie['title']}\nTiming: {timing}\nSeats: {', '.join(sorted(self.selected_seats))}\nPrice per ticket: ₹{movie['price']}\nTotal: ₹{len(self.selected_seats) * movie['price']}"
        tk.Label(self.pay_win, text=summary_text, justify="left", bg="#1b1b1b", fg="white").pack(pady=8)

        tk.Button(self.pay_win, text="Pay Now", bg="#00adb5", fg="black", width=20, command=self.process_payment).pack(pady=10)

    def process_payment(self):
        name = self.pay_name.get().strip()
        email = self.pay_email.get().strip()
        card = self.pay_card.get().strip()

        if not name or not email or not card:
            messagebox.showwarning("Missing", "Please fill all payment fields.")
            return

        # Simulate payment success
        movie = get_movie(self.selected_movie_id.get())
        timing = self.selected_timing.get()
        total = len(self.selected_seats) * movie['price']

        ticket_id = str(uuid.uuid4())[:12]
        qr_path = None
        # generate QR if possible (store ticket info)
        ticket_text = f"TicketID:{ticket_id}\nMovie:{movie['title']}\nTiming:{timing}\nSeats:{','.join(sorted(self.selected_seats))}\nTotal:₹{total}\nName:{name}"
        if QRCODE_AVAILABLE and PIL_AVAILABLE:
            out_dir = "tickets"
            os.makedirs(out_dir, exist_ok=True)
            qr_path = os.path.join(out_dir, f"{ticket_id}.png")
            try:
                generate_qr_image(ticket_text, qr_path)
            except Exception as e:
                qr_path = None

        # Save booking to DB
        save_booking(movie['id'], timing, sorted(self.selected_seats), total, name, email, ticket_id, qr_path)

        # mark booked seats disabled and set green
        for seat in list(self.selected_seats):
            btn = self.seat_buttons.get(seat)
            if btn:
                btn.config(state="disabled", bg="#8b0000")  # booked color

        # show confirmation + ticket window
        messagebox.showinfo("Payment Successful", f"Payment successful!\nTicket ID: {ticket_id}")
        self.pay_win.destroy()
        self.selected_seats.clear()
        self.update_selection_display()
        self.show_ticket_popup(ticket_id, ticket_text, qr_path)

    def show_ticket_popup(self, ticket_id, ticket_text, qr_path):
        tw = tk.Toplevel(self)
        tw.title("Your Ticket")
        tw.geometry("520x600")
        tw.config(bg="#0f1720")
        tk.Label(tw, text="Booking Confirmed", font=("Arial", 18, "bold"), bg="#0f1720", fg="#00ffd5").pack(pady=8)
        tk.Label(tw, text=f"Ticket ID: {ticket_id}", bg="#0f1720", fg="white").pack(pady=4)
        tk.Label(tw, text=ticket_text, justify="left", bg="#0f1720", fg="white").pack(pady=6)

        if qr_path and os.path.exists(qr_path) and PIL_AVAILABLE:
            try:
                img = Image.open(qr_path)
                img = img.resize((360, 360))
                tkimg = ImageTk.PhotoImage(img)
                lbl = tk.Label(tw, image=tkimg, bg="#0f1720")
                lbl.image = tkimg
                lbl.pack(pady=8)
            except Exception:
                tk.Label(tw, text="QR image load error", bg="#0f1720", fg="white").pack()
        else:
            tk.Label(tw, text="QR not available (qrcode/pillow not installed)", bg="#0f1720", fg="orange").pack(pady=8)

    # -------------------------
    # Admin
    # -------------------------
    def open_admin_login(self):
        dlg = tk.Toplevel(self)
        dlg.title("Admin Login")
        dlg.geometry("300x160")
        dlg.config(bg="#1b1b1b")

        tk.Label(dlg, text="Enter Admin Password:", bg="#1b1b1b", fg="white").pack(pady=8)
        pwd_entry = tk.Entry(dlg, show="*")
        pwd_entry.pack(pady=6)

        def attempt():
            if pwd_entry.get() == ADMIN_PASSWORD:
                dlg.destroy()
                self.open_admin_panel()
            else:
                messagebox.showerror("Denied", "Wrong password")

        tk.Button(dlg, text="Login", bg="#00adb5", command=attempt).pack(pady=8)

    def open_admin_panel(self):
        ap = tk.Toplevel(self)
        ap.title("Admin Panel")
        ap.geometry("520x520")
        ap.config(bg="#101010")

        tk.Label(ap, text="Admin - Add Movie", font=("Arial", 16, "bold"), bg="#101010", fg="white").pack(pady=8)

        frm = tk.Frame(ap, bg="#101010")
        frm.pack(pady=6)

        tk.Label(frm, text="Title:", bg="#101010", fg="white").grid(row=0, column=0, sticky="e", padx=6, pady=6)
        title_ent = tk.Entry(frm, width=36)
        title_ent.grid(row=0, column=1, padx=6, pady=6)

        tk.Label(frm, text="Price (int):", bg="#101010", fg="white").grid(row=1, column=0, sticky="e", padx=6, pady=6)
        price_ent = tk.Entry(frm, width=36)
        price_ent.grid(row=1, column=1, padx=6, pady=6)

        tk.Label(frm, text="Timings (comma separated):", bg="#101010", fg="white").grid(row=2, column=0, sticky="e", padx=6, pady=6)
        timings_ent = tk.Entry(frm, width=36)
        timings_ent.grid(row=2, column=1, padx=6, pady=6)

        tk.Label(frm, text="Poster path (optional):", bg="#101010", fg="white").grid(row=3, column=0, sticky="e", padx=6, pady=6)
        poster_ent = tk.Entry(frm, width=26)
        poster_ent.grid(row=3, column=1, padx=6, pady=6, sticky="w")

        def browse_poster():
            p = filedialog.askopenfilename(title="Select poster image", filetypes=[("Images",".png;.jpg;.jpeg;.bmp")])
            if p:
                poster_ent.delete(0, tk.END)
                poster_ent.insert(0, p)

        tk.Button(frm, text="Browse", command=browse_poster).grid(row=3, column=1, sticky="e", padx=6)

        def add_movie_cmd():
            t = title_ent.get().strip()
            p = price_ent.get().strip()
            tim = timings_ent.get().strip()
            poster = poster_ent.get().strip() or None
            if not t or not p or not tim:
                messagebox.showwarning("Missing", "Fill title, price and timings.")
                return
            try:
                price_int = int(p)
            except:
                messagebox.showerror("Invalid", "Price must be integer")
                return
            timings_list = [x.strip() for x in tim.split(",") if x.strip()]
            add_movie(t, price_int, timings_list, poster)
            messagebox.showinfo("Added", f"Movie '{t}' added.")
            title_ent.delete(0, tk.END); price_ent.delete(0, tk.END); timings_ent.delete(0, tk.END); poster_ent.delete(0, tk.END)
            self.refresh_movie_list()

        tk.Button(ap, text="Add Movie", bg="#00adb5", fg="black", command=add_movie_cmd).pack(pady=8)

        # Admin can also view bookings
        tk.Label(ap, text="Recent Bookings", bg="#101010", fg="white", font=("Arial", 12, "bold")).pack(pady=(12,4))
        book_tree = ttk.Treeview(ap, columns=("ticket","movie","timing","seats","total","name"), show="headings", height=8)
        book_tree.heading("ticket", text="TicketID"); book_tree.heading("movie", text="Movie")
        book_tree.heading("timing", text="Timing"); book_tree.heading("seats", text="Seats")
        book_tree.heading("total", text="Total"); book_tree.heading("name", text="Name")
        book_tree.pack(fill=tk.BOTH, padx=8, pady=6, expand=True)

        # load bookings
        conn = get_conn()
        c = conn.cursor()
        c.execute("SELECT b.ticket_id, m.title, b.timing, b.seats, b.total, b.name FROM bookings b JOIN movies m ON b.movie_id=m.id ORDER BY b.id DESC LIMIT 20")
        rows = c.fetchall()
        conn.close()
        for r in rows:
            seats = ", ".join(json.loads(r[3]))
            book_tree.insert("", "end", values=(r[0], r[1], r[2], seats, r[4], r[5]))


# -------------------------
# Run App
# -------------------------
if _name_ == "_main_":
    init_db()
    seed_default_movies()
    app = MovieApp()
    app.mainloop()