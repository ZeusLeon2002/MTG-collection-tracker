import csv
import io
import os
import re
import sqlite3
import sys
import tkinter as tk
import threading
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any
from urllib.parse import urlparse
from uuid import UUID

import requests
from PIL import Image, ImageDraw, ImageFont, ImageTk


PROJECT_DIR = Path(__file__).resolve().parent
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", PROJECT_DIR))
APP_DATA_DIR = (
    Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "MTG Collection Tracker"
    if getattr(sys, "frozen", False)
    else PROJECT_DIR
)
CATALOG_DIR = APP_DATA_DIR / "price_data"
DATABASE_PATH = APP_DATA_DIR / "collection_tracker.sqlite3"
IMAGE_CACHE_DIR = APP_DATA_DIR / "images" / "cache"
APP_ICON_PNG_PATH = RESOURCE_DIR / "assets" / "app_icon.png"
APP_ICON_ICO_PATH = RESOURCE_DIR / "assets" / "app_icon.ico"
SCRYFALL_HEADERS = {"User-Agent": "MTG-collection-tracker/1.0"}
MAX_IMAGE_BYTES = 5_000_000
IMAGE_SIZE_SAMPLE_AVERAGE_BYTES = 14_173


class CollectionStore:
    def __init__(self, database_path: Path):
        database_path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(database_path)
        self.connection.row_factory = sqlite3.Row
        self._create_schema()

    def get_preference(self, key: str, default: Any = True) -> Any:
        row = self.connection.execute("SELECT value FROM app_meta WHERE key = ?", (key,)).fetchone()
        if row is None:
            return default
        if not isinstance(default, bool):
            return row["value"]
        return row["value"] == "1"

    def set_preference(self, key: str, value: bool | str):
        stored_value = ("1" if value else "0") if isinstance(value, bool) else str(value)
        with self.connection:
            self.connection.execute(
                "INSERT INTO app_meta(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, stored_value),
            )

    def card_count(self) -> int:
        return self.connection.execute("SELECT COUNT(*) FROM cards").fetchone()[0]

    def _create_schema(self):
        with self.connection:
            self.connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS cards (
                    card_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    set_code TEXT NOT NULL DEFAULT '',
                    set_name TEXT NOT NULL DEFAULT '',
                    collector_number TEXT NOT NULL DEFAULT '',
                    rarity TEXT NOT NULL DEFAULT '',
                    nonfoil_available INTEGER NOT NULL DEFAULT 0,
                    foil_available INTEGER NOT NULL DEFAULT 0,
                    price_usd REAL,
                    price_foil_usd REAL,
                    color_identity TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS cards_name_idx ON cards(name COLLATE NOCASE);
                CREATE INDEX IF NOT EXISTS cards_set_idx ON cards(set_code COLLATE NOCASE);
                CREATE TABLE IF NOT EXISTS inventory (
                    card_id TEXT NOT NULL,
                    finish TEXT NOT NULL CHECK (finish IN ('Normal', 'Foil')),
                    quantity INTEGER NOT NULL CHECK (quantity > 0),
                    PRIMARY KEY (card_id, finish)
                );
                CREATE TABLE IF NOT EXISTS app_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            columns = {row[1] for row in self.connection.execute("PRAGMA table_info(cards)").fetchall()}
            if "color_identity" not in columns:
                with self.connection:
                    self.connection.execute("ALTER TABLE cards ADD COLUMN color_identity TEXT NOT NULL DEFAULT ''")

    @staticmethod
    def _as_bool(value: str) -> int:
        return int(str(value).strip().lower() in {"true", "1", "yes"})

    @staticmethod
    def _as_price(value: str):
        if not value:
            return None
        try:
            return float(Decimal(value))
        except (InvalidOperation, ValueError):
            return None

    @staticmethod
    def _set_code(uri: str) -> str:
        parts = [part for part in urlparse(uri).path.split("/") if part]
        if len(parts) >= 3 and parts[0] == "card":
            return parts[1].upper()
        return ""

    def sync_catalog(self, csv_path: Path) -> int:
        if not csv_path.is_file():
            raise FileNotFoundError(f"No se encontró el catálogo: {csv_path}")

        stat = csv_path.stat()
        signature = f"{csv_path.name}:{stat.st_size}:{stat.st_mtime_ns}"
        existing = self.connection.execute(
            "SELECT value FROM app_meta WHERE key = 'catalog_signature'"
        ).fetchone()
        card_count = self.connection.execute("SELECT COUNT(*) FROM cards").fetchone()[0]
        if existing and existing["value"] == signature and card_count:
            return 0

        inserted = 0
        batch = []
        required_columns = {"id", "name", "uri", "set_name", "collector_number"}
        with csv_path.open("r", encoding="utf-8-sig", newline="") as catalog_file:
            reader = csv.DictReader(catalog_file)
            if not reader.fieldnames or not required_columns.issubset(reader.fieldnames):
                raise ValueError("El CSV no tiene las columnas esperadas del catálogo Scryfall")

            with self.connection:
                for row in reader:
                    card_id = (row.get("id") or "").strip()
                    name = (row.get("name") or "").strip()
                    if not card_id or not name:
                        continue
                    batch.append(
                        (
                            card_id,
                            name,
                            self._set_code(row.get("uri") or ""),
                            (row.get("set_name") or "").strip(),
                            (row.get("collector_number") or "").strip(),
                            (row.get("rarity") or "").strip(),
                            self._as_bool(row.get("nonfoil", "")),
                            self._as_bool(row.get("foil", "")),
                            self._as_price(row.get("price_usd", "")),
                            self._as_price(row.get("price_foil_usd", "")),
                            (row.get("color_identity") or "").strip().upper(),
                        )
                    )
                    if len(batch) >= 2000:
                        self._insert_cards(batch)
                        inserted += len(batch)
                        batch.clear()

                if batch:
                    self._insert_cards(batch)
                    inserted += len(batch)

                self.connection.execute(
                    "INSERT INTO app_meta(key, value) VALUES('catalog_signature', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (signature,),
                )
        return inserted

    def _insert_cards(self, cards):
        self.connection.executemany(
            """
            INSERT INTO cards (
                card_id, name, set_code, set_name, collector_number, rarity,
                nonfoil_available, foil_available, price_usd, price_foil_usd, color_identity
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(card_id) DO UPDATE SET
                name = excluded.name,
                set_code = excluded.set_code,
                set_name = excluded.set_name,
                collector_number = excluded.collector_number,
                rarity = excluded.rarity,
                nonfoil_available = excluded.nonfoil_available,
                foil_available = excluded.foil_available,
                price_usd = excluded.price_usd,
                price_foil_usd = excluded.price_foil_usd,
                color_identity = excluded.color_identity
            """,
            cards,
        )

    def search_cards(self, query: str, limit: int = 500):
        query = query.strip()
        if not query:
            return []
        pattern = f"%{query}%"
        return self.connection.execute(
            """
            SELECT * FROM cards
            WHERE name LIKE ? COLLATE NOCASE
               OR set_code LIKE ? COLLATE NOCASE
               OR set_name LIKE ? COLLATE NOCASE
               OR collector_number LIKE ? COLLATE NOCASE
            ORDER BY name COLLATE NOCASE, set_code, collector_number
            LIMIT ?
            """,
            (pattern, pattern, pattern, pattern, limit),
        ).fetchall()

    def get_card(self, card_id: str):
        return self.connection.execute(
            "SELECT * FROM cards WHERE card_id = ?", (card_id,)
        ).fetchone()

    def find_import_card(self, name: str, set_code: str = "", collector_number: str = ""):
        name = name.strip()
        if not name:
            return None
        if set_code:
            row = self.connection.execute(
                "SELECT * FROM cards WHERE name = ? COLLATE NOCASE AND set_code = ? COLLATE NOCASE "
                "AND (? = '' OR collector_number = ?) LIMIT 1",
                (name, set_code, collector_number, collector_number),
            ).fetchone()
            if row:
                return row
        return self.connection.execute(
            "SELECT * FROM cards WHERE name = ? COLLATE NOCASE ORDER BY set_code, collector_number LIMIT 1",
            (name,),
        ).fetchone()

    def add_card(self, card_id: str, finish: str, quantity: int):
        if quantity < 1:
            raise ValueError("La cantidad debe ser mayor que cero")
        card = self.get_card(card_id)
        if not card:
            raise ValueError("La carta ya no está en el catálogo")
        available = card["foil_available"] if finish == "Foil" else card["nonfoil_available"]
        if not available:
            raise ValueError(f"Esta impresión no está disponible en acabado {finish}")

        with self.connection:
            self.connection.execute(
                """
                INSERT INTO inventory(card_id, finish, quantity) VALUES (?, ?, ?)
                ON CONFLICT(card_id, finish) DO UPDATE SET quantity = quantity + excluded.quantity
                """,
                (card_id, finish, quantity),
            )

    def adjust_card(self, card_id: str, finish: str, change: int):
        current = self.connection.execute(
            "SELECT quantity FROM inventory WHERE card_id = ? AND finish = ?",
            (card_id, finish),
        ).fetchone()
        if not current:
            return
        updated = current["quantity"] + change
        with self.connection:
            if updated <= 0:
                self.connection.execute(
                    "DELETE FROM inventory WHERE card_id = ? AND finish = ?",
                    (card_id, finish),
                )
            else:
                self.connection.execute(
                    "UPDATE inventory SET quantity = ? WHERE card_id = ? AND finish = ?",
                    (updated, card_id, finish),
                )

    def remove_card(self, card_id: str, finish: str):
        with self.connection:
            self.connection.execute(
                "DELETE FROM inventory WHERE card_id = ? AND finish = ?",
                (card_id, finish),
            )

    def inventory(self):
        return self.connection.execute(
            """
            SELECT i.card_id, i.finish, i.quantity, c.name, c.set_code, c.set_name,
                   c.collector_number, c.color_identity,
                   CASE WHEN i.finish = 'Foil' THEN c.price_foil_usd ELSE c.price_usd END AS unit_price
            FROM inventory AS i
            JOIN cards AS c ON c.card_id = i.card_id
            ORDER BY c.name COLLATE NOCASE, c.set_code, collector_number, i.finish
            """
        ).fetchall()

    def close(self):
        self.connection.close()


def export_plain_text(rows, output_path: Path):
    with output_path.open("w", encoding="utf-8", newline="\n") as output_file:
        for row in rows:
            output_file.write(
                f"{row['quantity']} {row['name']}\n"
            )


def export_mtga(rows, output_path: Path):
    grouped = {}
    for row in rows:
        key = (row["name"], row["set_code"], row["collector_number"])
        grouped[key] = grouped.get(key, 0) + row["quantity"]

    with output_path.open("w", encoding="utf-8", newline="\n") as output_file:
        output_file.write("Deck\n")
        for (name, set_code, collector_number), quantity in grouped.items():
            line = f"{quantity} {name}"
            if set_code and collector_number:
                line += f" ({set_code}) {collector_number}"
            output_file.write(line + "\n")


class TrackerApp:
    def __init__(self, root: tk.Tk, database_path: Path = DATABASE_PATH, catalog_dir: Path = CATALOG_DIR):
        self.root = root
        self.database_path = database_path
        self.store = CollectionStore(database_path)
        self._app_icon = None
        self._native_icon_handles = []
        self.catalog_dir = catalog_dir
        self._catalog_update_running = False
        self._image_download_running = False
        self._image_cancel_event = None
        self._close_requested = False
        self.ask_missing_catalog_var = tk.BooleanVar(
            value=self.store.get_preference("ask_missing_catalog")
        )
        self.image_mode_var = tk.StringVar(
            value=self.store.get_preference("image_download_mode", "ask")
        )
        self._image_request_id = 0
        self._preview_photo = None
        self._preview_canvas_item = None
        self._inventory_sort_column = "name"
        self._inventory_sort_reverse = False
        self._inventory_color_images = {}

        self.status_var = tk.StringVar(value="Listo")
        self.summary_var = tk.StringVar(value="0 copias | valor estimado: $0.00")
        self.selection_var = tk.StringVar(value="Selecciona una impresión del catálogo")
        self.finish_var = tk.StringVar(value="Normal")
        self.quantity_var = tk.StringVar(value="1")

        self.root.title("MTG Collection Tracker")
        self._set_app_icon()
        self.root.geometry("1320x820")
        self.root.minsize(1040, 680)
        self._configure_style()
        self._build_layout()
        self._sync_catalog()
        self.refresh_inventory()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(500, self._startup_catalog_check)

    def _set_app_icon(self):
        try:
            self._app_icon = tk.PhotoImage(master=self.root, file=str(APP_ICON_PNG_PATH))
            self.root.iconphoto(True, self._app_icon)
        except OSError:
            self._app_icon = None

        if os.name == "nt" and APP_ICON_ICO_PATH.is_file():
            try:
                self.root.iconbitmap(str(APP_ICON_ICO_PATH))
                import ctypes

                user32 = ctypes.windll.user32
                user32.LoadImageW.restype = ctypes.c_void_p
                user32.LoadImageW.argtypes = [
                    ctypes.c_void_p,
                    ctypes.c_wchar_p,
                    ctypes.c_uint,
                    ctypes.c_int,
                    ctypes.c_int,
                    ctypes.c_uint,
                ]
                user32.SendMessageW.restype = ctypes.c_ssize_t
                user32.SendMessageW.argtypes = [
                    ctypes.c_void_p,
                    ctypes.c_uint,
                    ctypes.c_size_t,
                    ctypes.c_ssize_t,
                ]
                self.root.update_idletasks()
                window_handle = self.root.winfo_id()
                for size, icon_type in ((16, 0), (32, 1)):
                    icon_handle = user32.LoadImageW(
                        None,
                        str(APP_ICON_ICO_PATH),
                        1,
                        size,
                        size,
                        0x10,
                    )
                    if not icon_handle:
                        raise ctypes.WinError(ctypes.get_last_error())
                    user32.SendMessageW(window_handle, 0x0080, icon_type, icon_handle)
                    self._native_icon_handles.append(icon_handle)
            except (OSError, tk.TclError):
                pass

    def _configure_style(self):
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        self.root.configure(background="#edf2f0")
        style.configure("TFrame", background="#edf2f0")
        style.configure("TLabel", background="#edf2f0", foreground="#243a39")
        style.configure("HeaderBar.TFrame", background="#183b3a")
        style.configure("Header.TLabel", font=("Segoe UI", 18, "bold"), foreground="#f7faf8", background="#183b3a")
        style.configure("Summary.TLabel", foreground="#d7e5df", background="#183b3a", font=("Segoe UI", 9, "bold"))
        style.configure("Subhead.TLabel", font=("Segoe UI", 11, "bold"), foreground="#314b5d")
        style.configure("Preview.TLabel", background="#ffffff", foreground="#687875", padding=8)
        style.configure("Treeview", rowheight=27, font=("Segoe UI", 9), background="#ffffff", fieldbackground="#ffffff")
        style.map("Treeview", background=[("selected", "#b7d6ca")], foreground=[("selected", "#132e2b")])
        style.configure("Inventory.Treeview", rowheight=32, font=("Segoe UI Emoji", 12), background="#ffffff", fieldbackground="#ffffff")
        style.map("Inventory.Treeview", background=[("selected", "#b7d6ca")], foreground=[("selected", "#132e2b")])
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"), background="#dce7e2", foreground="#233f3a")
        style.configure("TButton", padding=(10, 6), font=("Segoe UI", 9))
        style.configure("TEntry", fieldbackground="#ffffff", foreground="#1f3231")
        style.configure("TCombobox", fieldbackground="#ffffff", foreground="#1f3231")
        style.configure("TSpinbox", fieldbackground="#ffffff", foreground="#1f3231")
        style.configure("Horizontal.TProgressbar", troughcolor="#d8e2dd", background="#2f7668")

    def _build_layout(self):
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)
        header = ttk.Frame(self.root, padding=(18, 14, 18, 10), style="HeaderBar.TFrame")
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text="MTG Collection Tracker", style="Header.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(header, textvariable=self.summary_var, style="Summary.TLabel").grid(row=0, column=1, padx=14)
        self.update_button = ttk.Button(
            header, text="Actualizar catálogo", command=lambda: self._start_catalog_update(force=True)
        )
        self.update_button.grid(row=0, column=2, padx=4)
        export_menu = tk.Menu(self.root, tearoff=False)
        export_menu.add_command(label="Texto plano (.txt)", command=self._export_plain)
        export_menu.add_command(label="MTG Arena (.txt)", command=self._export_mtga)
        export_button = ttk.Menubutton(header, text="Exportar", direction="below")
        export_button["menu"] = export_menu
        export_button.grid(row=0, column=3, padx=4)
        import_button = ttk.Button(header, text="Importar", command=self._open_import_dialog)
        import_button.grid(row=0, column=4, padx=4)

        settings_menu = tk.Menu(self.root, tearoff=False)
        settings_menu.add_checkbutton(
            label="Preguntar si falta catálogo",
            variable=self.ask_missing_catalog_var,
            command=lambda: self.store.set_preference(
                "ask_missing_catalog", self.ask_missing_catalog_var.get()
            ),
        )
        settings_menu.add_separator()
        settings_menu.add_radiobutton(
            label="Preguntar al iniciar",
            variable=self.image_mode_var,
            value="ask",
            command=lambda: self._set_image_mode("ask"),
        )
        settings_menu.add_radiobutton(
            label="Descarga completa automática",
            variable=self.image_mode_var,
            value="all",
            command=lambda: self._set_image_mode("all"),
        )
        settings_menu.add_radiobutton(
            label="Solo al mostrar cada carta",
            variable=self.image_mode_var,
            value="on_demand",
            command=lambda: self._set_image_mode("on_demand"),
        )
        settings_menu.add_separator()
        settings_menu.add_command(label="Descargar todas ahora…", command=self._confirm_image_download)
        settings_button = ttk.Menubutton(header, text="Configuración", direction="below")
        settings_button["menu"] = settings_menu
        settings_button.grid(row=0, column=5, padx=(4, 0))

        body = ttk.Frame(self.root, padding=(18, 0, 18, 12))
        body.grid(row=1, column=0, sticky="nsew")
        body.columnconfigure(0, weight=1)
        body.rowconfigure(2, weight=1)
        body.rowconfigure(5, weight=2)

        ttk.Label(body, text="Buscar en el catálogo", style="Subhead.TLabel").grid(
            row=0, column=0, sticky="w", pady=(2, 7)
        )
        search_bar = ttk.Frame(body)
        search_bar.grid(row=1, column=0, sticky="ew", pady=(0, 7))
        search_bar.columnconfigure(0, weight=1)
        self.search_var = tk.StringVar()
        search_entry = ttk.Entry(search_bar, textvariable=self.search_var)
        search_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        search_entry.bind("<Return>", lambda _event: self.search_catalog())
        ttk.Button(search_bar, text="Buscar", command=self.search_catalog).grid(row=0, column=1)

        search_area = ttk.Frame(body)
        search_area.grid(row=2, column=0, sticky="nsew")
        search_area.columnconfigure(0, weight=1)
        search_area.columnconfigure(1, weight=0, minsize=250)
        search_area.rowconfigure(0, weight=1)
        result_frame, self.results_tree = self._make_tree(
            search_area,
            0,
            (
                ("name", "Carta", 290),
                ("set", "Set", 75),
                ("number", "N.º", 65),
                ("rarity", "Rareza", 85),
                ("finishes", "Acabados", 110),
                ("price", "Precio", 75),
            ),
            height=8,
        )
        result_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        preview = ttk.Frame(search_area, padding=(8, 0, 0, 0))
        preview.grid(row=0, column=1, sticky="nsew")
        preview.columnconfigure(0, weight=1)
        preview.rowconfigure(1, weight=1)
        ttk.Label(preview, text="Vista previa", style="Subhead.TLabel").grid(row=0, column=0, pady=(0, 6))
        self.preview_canvas = tk.Canvas(
            preview,
            width=260,
            height=360,
            background="#ffffff",
            highlightthickness=1,
            highlightbackground="#dce7e2",
            borderwidth=0,
        )
        self.preview_canvas.grid(row=1, column=0, sticky="nsew")
        self._preview_canvas_item = self.preview_canvas.create_text(
            130, 180, text="Selecciona una carta", width=230, fill="#687875"
        )
        self.preview_canvas.bind("<Configure>", lambda _event: self._center_preview_content())
        caption_frame = ttk.Frame(preview, height=60)
        caption_frame.grid(row=2, column=0, sticky="ew", pady=(6, 0))
        caption_frame.grid_propagate(False)
        caption_frame.columnconfigure(0, weight=1)
        caption_frame.rowconfigure(0, weight=1)
        self.preview_caption = ttk.Label(caption_frame, text="", anchor="center", wraplength=250)
        self.preview_caption.grid(row=0, column=0, sticky="nsew")
        self.results_tree.bind("<<TreeviewSelect>>", self._select_catalog_card)

        add_bar = ttk.Frame(body, padding=(0, 8, 0, 12))
        add_bar.grid(row=3, column=0, sticky="ew")
        add_bar.columnconfigure(0, weight=1)
        ttk.Label(add_bar, textvariable=self.selection_var).grid(row=0, column=0, sticky="w")
        ttk.Label(add_bar, text="Acabado").grid(row=0, column=1, padx=(10, 4))
        self.finish_combo = ttk.Combobox(
            add_bar, textvariable=self.finish_var, values=("Normal", "Foil"), width=10, state="readonly"
        )
        self.finish_combo.grid(row=0, column=2)
        ttk.Label(add_bar, text="Cantidad").grid(row=0, column=3, padx=(10, 4))
        ttk.Spinbox(add_bar, from_=1, to=9999, textvariable=self.quantity_var, width=6).grid(row=0, column=4)
        ttk.Button(add_bar, text="Añadir a colección", command=self.add_selected_card).grid(
            row=0, column=5, padx=(10, 0)
        )

        inventory_header = ttk.Frame(body)
        inventory_header.grid(row=4, column=0, sticky="ew", pady=(0, 7))
        inventory_header.columnconfigure(0, weight=1)
        ttk.Label(inventory_header, text="Mi colección", style="Subhead.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Button(inventory_header, text="Quitar 1", command=lambda: self.adjust_selected(-1)).grid(
            row=0, column=1, padx=4
        )
        ttk.Button(inventory_header, text="Agregar 1", command=lambda: self.adjust_selected(1)).grid(
                    row=0, column=2, padx=4
                )
        ttk.Button(inventory_header, text="Eliminar línea", command=self.remove_selected).grid(row=0, column=3)

        inventory_frame, self.inventory_tree = self._make_tree(
            body,
            5,
            (
                ("name", "Carta", 310),
                ("set", "Set", 90),
                ("number", "N.º", 75),
                ("finish", "Acabado", 90),
                ("quantity", "Copias", 70),
                ("unit", "Unitario", 90),
                ("total", "Subtotal", 100),
            ),
            height=12,
        )
        inventory_frame.grid(row=5, column=0, sticky="nsew")
        self.inventory_tree.configure(style="Inventory.Treeview")
        self.inventory_tree.configure(show=("tree", "headings"))
        for column in ("name", "set", "number", "finish", "quantity", "unit", "total"):
            self.inventory_tree.heading(
                column,
                command=lambda column=column: self._sort_inventory(column),
            )
        self.inventory_tree.heading(
            "#0",
            text="Colores",
            anchor="center",
            command=lambda: self._sort_inventory("colors"),
        )
        self.inventory_tree.column("#0", width=92, minwidth=92, stretch=False, anchor="center")
        self.inventory_tree.bind("<<TreeviewSelect>>", self._select_inventory_card)

        footer = ttk.Frame(self.root, padding=(18, 5, 18, 8))
        footer.grid(row=2, column=0, sticky="ew")
        footer.columnconfigure(0, weight=1)
        ttk.Label(footer, textvariable=self.status_var, anchor="w").grid(row=0, column=0, sticky="ew")
        self.image_progress = ttk.Progressbar(footer, length=190, mode="determinate", maximum=100)
        self.image_progress.grid(row=0, column=1, padx=(10, 6))
        self.image_progress.grid_remove()
        self.cancel_images_button = ttk.Button(footer, text="Cancelar", command=self._cancel_image_download)
        self.cancel_images_button.grid(row=0, column=2)
        self.cancel_images_button.grid_remove()

    def _make_tree(self, parent, row, columns, height):
        frame = ttk.Frame(parent)
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        tree = ttk.Treeview(
            frame,
            columns=tuple(column[0] for column in columns),
            show="headings",
            height=height,
            selectmode="browse",
        )
        for column, title, width in columns:
            tree.heading(column, text=title)
            tree.column(column, width=width, minwidth=55, stretch=column == "name", anchor="w")
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.grid(row=0, column=1, sticky="ns")
        tree.grid(row=0, column=0, sticky="nsew")
        return frame, tree

    def _sync_catalog(self):
        catalog_files = list(self.catalog_dir.glob("mtg_card_data_*.csv"))
        if not catalog_files:
            self.status_var.set("No hay catálogo. Cierra y vuelve a abrir para descargarlo primero.")
            return
        catalog_path = max(catalog_files, key=lambda path: path.stat().st_mtime_ns)
        self.status_var.set(f"Preparando catálogo: {catalog_path.name}")
        self.root.update_idletasks()
        try:
            count = self.store.sync_catalog(catalog_path)
        except (OSError, sqlite3.Error, ValueError) as error:
            messagebox.showerror("Error de catálogo", str(error), parent=self.root)
            self.status_var.set("No se pudo preparar el catálogo")
            return
        if count:
            self.status_var.set(f"Catálogo listo: {count:,} impresiones importadas")
        else:
            self.status_var.set("Catálogo listo")

    def _startup_catalog_check(self):
        catalog_files = list(self.catalog_dir.glob("mtg_card_data_*.csv"))
        if not catalog_files:
            if self.ask_missing_catalog_var.get():
                self._ask_download(
                    "catalog",
                    "Falta el catálogo",
                    "No hay catálogo de cartas en este equipo. ¿Quieres descargarlo ahora?",
                    lambda: self._start_catalog_update(force=True, check_images=True),
                )
            else:
                self.status_var.set("No hay catálogo. Activa el aviso en Configuración o actualízalo manualmente.")
            return
        self._start_catalog_update(force=False, check_images=True)

    def _ask_download(self, kind: str, title: str, text: str, on_yes):
        preference_key = f"ask_missing_{kind}"
        dialog = tk.Toplevel(self.root)
        dialog.title(title)
        dialog.transient(self.root)
        dialog.resizable(False, False)
        dialog.grab_set()
        content = ttk.Frame(dialog, padding=18)
        content.grid(sticky="nsew")
        ttk.Label(content, text=text, wraplength=390, justify="left").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 14)
        )
        dont_ask_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(content, text="No volver a mostrar", variable=dont_ask_var).grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(0, 14)
        )

        def finish(accepted: bool):
            if dont_ask_var.get():
                self.store.set_preference(preference_key, False)
                self.ask_missing_catalog_var.set(False)
            dialog.grab_release()
            dialog.destroy()
            if accepted:
                on_yes()

        ttk.Button(content, text="Ahora no", command=lambda: finish(False)).grid(row=2, column=0, sticky="e")
        ttk.Button(content, text="Descargar", command=lambda: finish(True)).grid(
            row=2, column=1, sticky="e", padx=(8, 0)
        )
        dialog.protocol("WM_DELETE_WINDOW", lambda: finish(False))
        dialog.bind("<Escape>", lambda _event: finish(False))
        dialog.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - dialog.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - dialog.winfo_height()) // 2
        dialog.geometry(f"+{max(x, 0)}+{max(y, 0)}")

    def _start_catalog_update(self, force: bool = False, check_images: bool = False):
        if self._catalog_update_running:
            return
        self._catalog_update_running = True
        self.update_button.configure(state="disabled")
        self.status_var.set("Comprobando actualizaciones de Scryfall…")
        threading.Thread(
            target=self._catalog_update_worker,
            args=(force, check_images),
            daemon=True,
        ).start()

    def _catalog_update_worker(self, force: bool, check_images: bool):
        try:
            from main import update_catalog

            path, card_count, updated = update_catalog(force=force, output_dir=self.catalog_dir)
            indexed_count = 0
            if updated:
                index_store = CollectionStore(self.database_path)
                try:
                    indexed_count = index_store.sync_catalog(path)
                finally:
                    index_store.close()
            result = (path, card_count, indexed_count, updated, check_images)
        except Exception as error:
            self.root.after(0, self._finish_catalog_update, None, error, force, check_images)
        else:
            self.root.after(0, self._finish_catalog_update, result, None, force, check_images)

    def _finish_catalog_update(self, result, error, force: bool, check_images: bool):
        self._catalog_update_running = False
        self.update_button.configure(state="normal")
        if self._close_requested:
            self._try_finalize_close()
            return
        if error is not None:
            self.status_var.set("No se pudo comprobar Scryfall; el catálogo local sigue disponible")
            if force:
                messagebox.showerror("Error al actualizar", str(error), parent=self.root)
            if check_images:
                self.root.after(250, self._maybe_prompt_missing_images)
            return

        path, card_count, indexed_count, updated, check_images = result
        if updated:
            self.refresh_inventory()
            for item in self.results_tree.get_children():
                self.results_tree.delete(item)
            self.status_var.set(
                f"Catálogo actualizado: {card_count:,} cartas; {indexed_count:,} impresiones indexadas"
            )
        else:
            self.status_var.set(f"Catálogo al día ({path.name}); no se descargó el bulk")
        if check_images:
            self.root.after(250, self._maybe_prompt_missing_images)

    def _catalog_signature(self):
        catalog_files = list(self.catalog_dir.glob("mtg_card_data_*.csv"))
        if not catalog_files:
            return None
        catalog = max(catalog_files, key=lambda path: path.stat().st_mtime_ns)
        stat = catalog.stat()
        return f"{catalog.name}:{stat.st_size}:{stat.st_mtime_ns}"

    def _maybe_prompt_missing_images(self):
        signature = self._catalog_signature()
        if not signature or self.store.get_preference("images_complete_catalog", "") == signature:
            return
        mode = self.store.get_preference("image_download_mode", "ask")
        if mode == "on_demand":
            self.status_var.set("Modo bajo demanda activo: las imágenes se guardan al ver cada carta")
        elif mode == "all":
            self._start_image_download()
        else:
            self._ask_image_mode()

    def _estimated_image_storage(self):
        estimated_bytes = self.store.card_count() * IMAGE_SIZE_SAMPLE_AVERAGE_BYTES
        return estimated_bytes / 1_000_000_000, estimated_bytes / (1024 ** 3)

    def _set_image_mode(self, mode: str):
        self.image_mode_var.set(mode)
        self.store.set_preference("image_download_mode", mode)
        descriptions = {
            "ask": "Se preguntará al iniciar si falta la caché de imágenes.",
            "all": "La descarga completa continuará automáticamente al iniciar.",
            "on_demand": "Las imágenes se descargarán solo al seleccionar una carta.",
        }
        self.status_var.set(descriptions[mode])

    def _ask_image_mode(self):
        estimated_gb, estimated_gib = self._estimated_image_storage()
        dialog = tk.Toplevel(self.root)
        dialog.title("Imágenes de las cartas")
        dialog.transient(self.root)
        dialog.resizable(False, False)
        dialog.grab_set()
        content = ttk.Frame(dialog, padding=18)
        content.grid(sticky="nsew")
        ttk.Label(
            content,
            text=(
                "El catálogo no tiene una caché completa de imágenes. "
                f"Para {self.store.card_count():,} impresiones, descargar todas ocuparía "
                f"aprox. {estimated_gb:.1f} GB ({estimated_gib:.1f} GiB). "
                "Estimación basada en una muestra de 20 imágenes pequeñas; el tamaño real varía. "
                "La descarga completa puede tardar bastante, se puede cancelar y reanudar."
            ),
            wraplength=460,
            justify="left",
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 14))
        dont_ask_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(content, text="No volver a mostrar", variable=dont_ask_var).grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(0, 14)
        )

        def finish(choice: str):
            if dont_ask_var.get():
                if choice in {"later", "on_demand"}:
                    choice = "on_demand"
                self.store.set_preference("image_download_mode", choice)
                self.image_mode_var.set(choice)
            dialog.grab_release()
            dialog.destroy()
            if choice == "all":
                if dont_ask_var.get():
                    self._set_image_mode("all")
                self._start_image_download()
            elif choice == "on_demand":
                self._set_image_mode("on_demand")
            else:
                self.status_var.set("Descarga pospuesta; puedes elegir el modo desde Configuración")

        ttk.Button(content, text="Ahora no", command=lambda: finish("later")).grid(
            row=2, column=0, sticky="e", padx=(0, 6)
        )
        ttk.Button(content, text="Solo al verlas", command=lambda: finish("on_demand")).grid(
            row=2, column=1, sticky="e", padx=6
        )
        ttk.Button(content, text="Descargar todas", command=lambda: finish("all")).grid(
            row=2, column=2, sticky="e", padx=(6, 0)
        )
        dialog.protocol("WM_DELETE_WINDOW", lambda: finish("later"))
        dialog.bind("<Escape>", lambda _event: finish("later"))
        dialog.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - dialog.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - dialog.winfo_height()) // 2
        dialog.geometry(f"+{max(x, 0)}+{max(y, 0)}")

    def _confirm_image_download(self):
        self._ask_image_mode()

    def _start_image_download(self):
        if self._image_download_running:
            return
        if not self.store.card_count():
            messagebox.showinfo("Catálogo necesario", "Descarga el catálogo antes de descargar imágenes.", parent=self.root)
            return
        self._image_download_running = True
        cancel_event = threading.Event()
        self._image_cancel_event = cancel_event
        self.image_progress.configure(maximum=max(self.store.card_count(), 1), value=0)
        self.image_progress.grid()
        self.cancel_images_button.grid()
        self.cancel_images_button.configure(state="normal")
        self.status_var.set("Preparando descarga de imágenes…")
        threading.Thread(
            target=self._image_download_worker,
            args=(self.store.card_count(), cancel_event),
            daemon=True,
        ).start()

    def _image_download_worker(self, total_hint: int, cancel_event: threading.Event):
        try:
            from main import download_all_images

            last_report = 0.0

            def report(done, total, downloaded, skipped, failed):
                nonlocal last_report
                now = time.monotonic()
                if now - last_report < 0.25 and done < total:
                    return
                last_report = now
                self.root.after(
                    0,
                    self._update_image_progress,
                    done,
                    total,
                    downloaded,
                    skipped,
                    failed,
                )

            result = download_all_images(
                IMAGE_CACHE_DIR,
                report,
                cancel_event,
                total_hint=total_hint,
            )
        except Exception as error:
            self.root.after(0, self._finish_image_download, None, error)
        else:
            self.root.after(0, self._finish_image_download, result, None)

    def _update_image_progress(self, done: int, total: int, downloaded: int, skipped: int, failed: int):
        self.image_progress.configure(maximum=max(total, 1), value=min(done, total))
        self.status_var.set(
            f"Imágenes: {done:,}/{total:,} · descargadas {downloaded:,} · "
            f"ya existentes {skipped:,} · errores {failed:,}"
        )

    def _cancel_image_download(self):
        if self._image_cancel_event:
            self._image_cancel_event.set()
            self.cancel_images_button.configure(state="disabled")
            self.status_var.set("Cancelando; se conservarán las imágenes descargadas…")

    def _finish_image_download(self, result, error):
        self._image_download_running = False
        self._image_cancel_event = None
        self.cancel_images_button.grid_remove()
        if self._close_requested:
            self._try_finalize_close()
            return
        if error is not None:
            self.status_var.set("Falló la descarga de imágenes; puedes reanudarla desde Configuración")
            messagebox.showerror("Error descargando imágenes", str(error), parent=self.root)
            return

        if not result["cancelled"] and not result["failed"]:
            signature = self._catalog_signature()
            if signature:
                self.store.set_preference("images_complete_catalog", signature)
        if result["cancelled"]:
            self.status_var.set(
                f"Descarga pausada: {result['downloaded']:,} imágenes nuevas. "
                "Puedes reanudarla desde Configuración."
            )
        else:
            self.status_var.set(
                f"Imágenes listas: {result['downloaded']:,} nuevas, "
                f"{result['skipped']:,} omitidas, {result['failed']:,} errores"
            )

    @staticmethod
    def _price_text(value):
        return f"${value:.2f}" if value is not None else "N/D"

    @staticmethod
    def _color_symbols(identity: str) -> str:
        if not identity:
            return ""
        mapping = {"W": "⬜", "U": "🟦", "B": "⬛", "R": "🟥", "G": "🟩", "C": ""}
        return "".join(mapping.get(color, "") for color in identity.upper())

    def _sort_inventory(self, column: str):
        if self._inventory_sort_column == column:
            self._inventory_sort_reverse = not self._inventory_sort_reverse
        else:
            self._inventory_sort_column = column
            self._inventory_sort_reverse = False
        for heading in ("name", "set", "number", "finish", "quantity", "unit", "total"):
            title = dict(
                name="Carta", set="Set", number="N.º", finish="Acabado", quantity="Copias",
                unit="Unitario", total="Subtotal",
            )[heading]
            if heading == column:
                title += " ▼" if self._inventory_sort_reverse else " ▲"
            self.inventory_tree.heading(heading, text=title)
        colors_title = "Colores"
        if column == "colors":
            colors_title += " ▼" if self._inventory_sort_reverse else " ▲"
        self.inventory_tree.heading("#0", text=colors_title)
        self.refresh_inventory()

    def search_catalog(self):
        query = self.search_var.get().strip()
        for item in self.results_tree.get_children():
            self.results_tree.delete(item)
        if not query:
            self.status_var.set("Escribe nombre, set o número de colección para buscar")
            return
        results = self.store.search_cards(query)
        for card in results:
            finishes = []
            if card["nonfoil_available"]:
                finishes.append("Normal")
            if card["foil_available"]:
                finishes.append("Foil")
            self.results_tree.insert(
                "",
                "end",
                iid=card["card_id"],
                values=(
                    card["name"],
                    card["set_code"],
                    card["collector_number"],
                    card["rarity"],
                    " / ".join(finishes),
                    self._price_text(card["price_usd"]),
                ),
            )
        self.status_var.set(f"{len(results)} resultados (máximo 200)")
        if results:
            self.results_tree.selection_set(results[0]["card_id"])
            self.results_tree.focus(results[0]["card_id"])

    def _select_catalog_card(self, _event=None):
        selection = self.results_tree.selection()
        if not selection:
            return
        card = self.store.get_card(selection[0])
        if not card:
            return
        finishes = []
        if card["nonfoil_available"]:
            finishes.append("Normal")
        if card["foil_available"]:
            finishes.append("Foil")
        self.finish_combo.configure(values=finishes)
        self.finish_var.set(finishes[0] if finishes else "Normal")
        self.selection_var.set(
            f"{card['name']} ({card['set_code']} {card['collector_number']})"
        )
        self.quantity_var.set(value="1")
        self._request_card_preview(card["card_id"], card["name"], card["set_code"], card["collector_number"])

    def _select_inventory_card(self, _event=None):
        selection = self.inventory_tree.selection()
        if not selection:
            return
        card_id, finish = selection[0].rsplit("|", 1)
        card = self.store.get_card(card_id)
        if not card:
            return
        self._request_card_preview(card_id, card["name"], card["set_code"], card["collector_number"])
        values = self.inventory_tree.item(selection[0], "values")
        quantity = values[4]
        self.preview_caption.configure(
            text=f"{card['name']} · {card['set_code']} {card['collector_number']} · "
            f"{finish} · {quantity} en colección"
        )

    def _request_card_preview(self, card_id: str, name: str, set_code: str, collector_number: str):
        self._image_request_id += 1
        request_id = self._image_request_id
        self._preview_photo = None
        self.preview_canvas.delete("all")
        self._preview_canvas_item = self.preview_canvas.create_text(
            self.preview_canvas.winfo_width() // 2,
            self.preview_canvas.winfo_height() // 2,
            text="Cargando imagen…",
            width=230,
            fill="#687875",
        )
        self.preview_caption.configure(text=f"{name} · {set_code} {collector_number}")
        threading.Thread(
            target=self._load_card_preview,
            args=(request_id, card_id),
            daemon=True,
        ).start()

    def _load_card_preview(self, request_id: int, card_id: str):
        try:
            normalized_id = str(UUID(card_id))
            IMAGE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            cached_image = IMAGE_CACHE_DIR / f"{normalized_id}.jpg"
            if cached_image.is_file():
                image_bytes = cached_image.read_bytes()
            else:
                image_bytes = self._download_card_image(normalized_id)
                cached_image.write_bytes(image_bytes)
            with Image.open(io.BytesIO(image_bytes)) as source_image:
                source_image.load()
                image = source_image.convert("RGB")
                image.thumbnail((260, 360), Image.Resampling.LANCZOS)
            self.root.after(0, self._show_card_preview, request_id, image, None)
        except (OSError, ValueError, requests.RequestException, KeyError) as error:
            self.root.after(0, self._show_card_preview, request_id, None, error)

    @staticmethod
    def _download_card_image(card_id: str) -> bytes:
        card_url = f"https://api.scryfall.com/cards/{card_id}"
        with requests.get(card_url, headers=SCRYFALL_HEADERS, timeout=(5, 20)) as response:
            response.raise_for_status()
            card_data = response.json()

        image_uris = card_data.get("image_uris")
        if not image_uris:
            faces = card_data.get("card_faces", [])
            image_uris = next((face.get("image_uris") for face in faces if face.get("image_uris")), None)
        if not image_uris:
            raise ValueError("Scryfall no tiene una imagen para esta impresión")

        image_url = image_uris.get("small") or image_uris.get("normal") or image_uris.get("large")
        parsed_url = urlparse(image_url or "")
        if (
            parsed_url.scheme != "https"
            or parsed_url.hostname not in {"cards.scryfall.io", "c1.scryfall.com"}
            or parsed_url.username is not None
            or parsed_url.password is not None
        ):
            raise ValueError("Scryfall devolvió una URL de imagen inesperada")

        with requests.get(image_url, headers=SCRYFALL_HEADERS, timeout=(5, 30), stream=True) as response:
            response.raise_for_status()
            content_length = response.headers.get("Content-Length")
            if content_length and int(content_length) > MAX_IMAGE_BYTES:
                raise ValueError("La imagen excede el límite de 5 MB")
            image_data = bytearray()
            for chunk in response.iter_content(chunk_size=65536):
                if chunk:
                    image_data.extend(chunk)
                    if len(image_data) > MAX_IMAGE_BYTES:
                        raise ValueError("La imagen excede el límite de 5 MB")
        return bytes(image_data)

    def _show_card_preview(self, request_id: int, image, error):
        if request_id != self._image_request_id:
            return
        self.preview_canvas.delete("all")
        if error is not None:
            self._preview_canvas_item = self.preview_canvas.create_text(
                self.preview_canvas.winfo_width() // 2,
                self.preview_canvas.winfo_height() // 2,
                text="Imagen no disponible",
                width=230,
                fill="#687875",
            )
            self.status_var.set(f"No se pudo cargar la imagen: {error}")
            return
        self._preview_photo = ImageTk.PhotoImage(image, master=self.root)
        self._preview_canvas_item = self.preview_canvas.create_image(
            self.preview_canvas.winfo_width() // 2,
            self.preview_canvas.winfo_height() // 2,
            image=self._preview_photo,
            anchor="center",
        )

    def _center_preview_content(self):
        if self._preview_canvas_item is not None:
            self.preview_canvas.coords(
                self._preview_canvas_item,
                self.preview_canvas.winfo_width() // 2,
                self.preview_canvas.winfo_height() // 2,
            )

    def add_selected_card(self):
        selection = self.results_tree.selection()
        if not selection:
            messagebox.showinfo("Selecciona una carta", "Busca y selecciona una impresión del catálogo.", parent=self.root)
            return
        try:
            quantity = int(self.quantity_var.get())
            self.store.add_card(selection[0], self.finish_var.get(), quantity)
        except (ValueError, sqlite3.Error) as error:
            messagebox.showerror("No se pudo añadir", str(error), parent=self.root)
            return
        self.quantity_var.set(value="1")
        self.refresh_inventory()
        self.status_var.set(f"Añadidas {quantity} copias a la colección")

    def refresh_inventory(self):
        rows = self.store.inventory()
        prepared = []
        copies = 0
        estimated_value = 0.0
        for row in rows:
            total = row["unit_price"] * row["quantity"] if row["unit_price"] is not None else None
            copies += row["quantity"]
            if total is not None:
                estimated_value += total
            prepared.append((row, total))

        column = self._inventory_sort_column
        reverse = self._inventory_sort_reverse

        def sort_key(item):
            row, total = item
            if column == "quantity":
                return row["quantity"]
            if column == "unit":
                return row["unit_price"] if row["unit_price"] is not None else float("-inf")
            if column == "total":
                return total if total is not None else float("-inf")
            if column == "set":
                return (row["set_code"] or "").upper()
            if column == "number":
                return (row["collector_number"] or "").upper()
            if column == "finish":
                return row["finish"]
            if column == "colors":
                return (row["color_identity"] or "").upper()
            return (row["name"] or "").upper()

        prepared.sort(key=sort_key, reverse=reverse)
        for item in self.inventory_tree.get_children():
            self.inventory_tree.delete(item)
        for row, total in prepared:
            self.inventory_tree.insert(
                "",
                "end",
                iid=f"{row['card_id']}|{row['finish']}",
                image=self._inventory_color_image(row["color_identity"]),
                values=(
                    row["name"],
                    row["set_code"],
                    row["collector_number"],
                    row["finish"],
                    row["quantity"],
                    self._price_text(row["unit_price"]),
                    self._price_text(total),
                ),
            )
        self.summary_var.set(f"{copies:,} copias | valor estimado: ${estimated_value:,.2f}")

    def _inventory_color_image(self, identity: str):
        if identity not in self._inventory_color_images:
            symbols = self._color_symbols(identity)
            icon_size = 16
            width = max(icon_size, len(symbols) * icon_size)
            image = Image.new("RGBA", (width, 24), (255, 255, 255, 0))
            draw = ImageDraw.Draw(image)
            font_size = int(round(icon_size * 72 / 96, 0))
            try:
                font = ImageFont.truetype("seguiemj.ttf", size=font_size)
            except OSError:
                font = ImageFont.load_default()
            draw.text(
                (width / 2, 12),
                symbols,
                embedded_color=True,
                font=font,
                anchor="mm",
            )
            self._inventory_color_images[identity] = ImageTk.PhotoImage(image, master=self.root)
        return self._inventory_color_images[identity]

    def _selected_inventory_key(self):
        selection = self.inventory_tree.selection()
        if not selection:
            messagebox.showinfo("Selecciona una línea", "Selecciona una línea de tu colección.", parent=self.root)
            return None
        card_id, finish = selection[0].rsplit("|", 1)
        return card_id, finish

    def adjust_selected(self, change: int):
        key = self._selected_inventory_key()
        if key:
            self.store.adjust_card(*key, change)
            self.refresh_inventory()

    def remove_selected(self):
        key = self._selected_inventory_key()
        if key:
            self.store.remove_card(*key)
            self.refresh_inventory()

    def _export_rows(self):
        rows = self.store.inventory()
        if not rows:
            messagebox.showinfo("Colección vacía", "Añade cartas antes de exportar.", parent=self.root)
            return None
        return rows

    def _export_plain(self):
        rows = self._export_rows()
        if rows is None:
            return
        output_name = filedialog.asksaveasfilename(
            parent=self.root,
            title="Exportar colección como texto",
            defaultextension=".txt",
            initialfile="mtg_collection.txt",
            filetypes=(("Texto", "*.txt"), ("Todos los archivos", "*.*")),
        )
        if not output_name:
            return
        export_plain_text(rows, Path(output_name))
        self.status_var.set(f"Exportación TXT guardada: {output_name}")

    def _export_mtga(self):
        rows = self._export_rows()
        if rows is None:
            return
        output_name = filedialog.asksaveasfilename(
            parent=self.root,
            title="Exportar lista para MTG Arena",
            defaultextension=".txt",
            initialfile="mtga_collection.txt",
            filetypes=(("Lista de mazo MTGA", "*.txt"), ("Todos los archivos", "*.*")),
        )
        if not output_name:
            return
        export_mtga(rows, Path(output_name))
        self.status_var.set("MTGA no conserva el acabado foil; las cantidades se exportaron combinadas")

    def _open_import_dialog(self):
        dialog = tk.Toplevel(self.root)
        dialog.title("Importar colección")
        dialog.transient(self.root)
        dialog.resizable(True, False)
        dialog.grab_set()

        content = ttk.Frame(dialog, padding=18)
        content.grid(row=0, column=0, sticky="nsew")
        ttk.Label(content, text="Pega una lista o selecciona un archivo .txt.").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 8)
        )
        text = tk.Text(content, width=72, height=18, wrap="word", undo=True,
                       background="#ffffff", foreground="#1f3231", insertbackground="#1f3231")
        text.grid(row=1, column=0, columnspan=3, sticky="nsew")

        def from_file():
            input_name = filedialog.askopenfilename(
                parent=dialog,
                title="Seleccionar lista de colección",
                defaultextension=".txt",
                filetypes=(("Texto", "*.txt"), ("Todos los archivos", "*.*")),
            )
            if not input_name:
                return
            try:
                source = Path(input_name).read_text(encoding="utf-8-sig")
            except (OSError, UnicodeDecodeError) as error:
                messagebox.showerror("No se pudo leer el archivo", str(error), parent=dialog)
                return
            text.delete("1.0", "end")
            text.insert("1.0", source)
            self.status_var.set(f"Archivo cargado: {Path(input_name).name}")

        ttk.Button(content, text="Seleccionar .txt", command=from_file).grid(
            row=2, column=0, sticky="w", pady=(10, 0)
        )

        def import_text():
            added, unmatched, recognized = self._import_collection_text(text.get("1.0", "end"))
            self.refresh_inventory()
            if unmatched:
                details = "\n".join(unmatched[:12])
                if len(unmatched) > 12:
                    details += f"\n… y {len(unmatched) - 12} más"
                messagebox.showwarning(
                    "Importación completada con coincidencias pendientes",
                    f"Se añadieron {added} copias. No se encontraron:\n{details}",
                    parent=dialog,
                )
            else:
                messagebox.showinfo("Importación completada", f"Se añadieron {added} copias.", parent=dialog)
            self.status_var.set(f"Importado formato {recognized}: {added} copias")
            dialog.destroy()

        ttk.Button(content, text="Importar texto", command=import_text).grid(
            row=2, column=1, sticky="e", pady=(10, 0), padx=(8, 0)
        )
        ttk.Button(content, text="Cerrar", command=dialog.destroy).grid(
            row=2, column=2, sticky="e", pady=(10, 0), padx=(8, 0)
        )

        dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
        dialog.bind("<Escape>", lambda _event: dialog.destroy())
        dialog.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - dialog.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - dialog.winfo_height()) // 2
        dialog.geometry(f"+{max(x, 0)}+{max(y, 0)}")

    def _detect_import_format(self, lines: list[str]) -> str:
        for line in lines:
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.lower() == "deck":
                return "MTGA"
            if re.search(r"^\d+(?:x)?\s+.+\s\([^)]+\)\s*[^\s]*", stripped, re.IGNORECASE):
                return "MTGA"
        return "Texto plano"

    def _parse_import_line(self, line: str, mtga: bool):
        match = re.match(r"^\s*(\d+)\s*(?:x)?\s+(.+?)\s*$", line, re.IGNORECASE)
        if not match:
            return None
        quantity = int(match.group(1))
        remainder = match.group(2).strip()
        set_code = ""
        collector_number = ""
        if mtga:
            arena_match = re.match(r"^(.+?)\s+\(([A-Za-z0-9_-]+)\)\s*(\d+[A-Za-z0-9_-]*)?(?:\s+.*)?$", remainder)
            if arena_match:
                remainder = arena_match.group(1).strip()
                set_code = arena_match.group(2).strip().upper()
                collector_number = (arena_match.group(3) or "").strip()
        return quantity, remainder, set_code, collector_number

    def _import_collection_text(self, source: str):
        lines = [line.strip() for line in source.splitlines() if line.strip()]
        format_name = self._detect_import_format(lines)
        mtga = format_name == "MTGA"
        grouped = {}
        unmatched = []

        for line in lines:
            if line.lower() in {"deck", "sideboard", "mainboard", "commander"}:
                continue
            parsed = self._parse_import_line(line, mtga)
            if not parsed:
                continue
            quantity, name, set_code, collector_number = parsed
            card = self.store.find_import_card(name, set_code, collector_number)
            if not card:
                unmatched.append(line)
                continue
            finish = "Normal" if card["nonfoil_available"] else "Foil" if card["foil_available"] else ""
            if not finish:
                unmatched.append(f"{line} (sin acabado disponible)")
                continue
            key = (card["card_id"], finish)
            grouped[key] = grouped.get(key, 0) + quantity

        added = 0
        with self.store.connection:
            for (card_id, finish), quantity in grouped.items():
                self.store.connection.execute(
                    """
                    INSERT INTO inventory(card_id, finish, quantity) VALUES (?, ?, ?)
                    ON CONFLICT(card_id, finish) DO UPDATE SET quantity = quantity + excluded.quantity
                    """,
                    (card_id, finish, quantity),
                )
                added += quantity
        return added, unmatched, format_name

    def close(self):
        if self._catalog_update_running or self._image_download_running:
            self._close_requested = True
            if self._image_cancel_event:
                self._image_cancel_event.set()
            self.status_var.set("Terminando tareas en curso antes de cerrar…")
            self.update_button.configure(state="disabled")
            return
        self._finalize_close()

    def _try_finalize_close(self):
        if self._close_requested and not self._catalog_update_running and not self._image_download_running:
            self._finalize_close()

    def _finalize_close(self):
        self.store.close()
        self.root.destroy()


def main():
    root = tk.Tk()
    TrackerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()