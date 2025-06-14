import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from PIL import Image, ImageTk
import json
import math
from pathlib import Path
import re
import os
import sys

# ==============================================================================
# KONFIGURASI APLIKASI
# ==============================================================================
DEFAULT_SETTINGS = {
    "KEY_MOVE_AMOUNT": 1,
    "KEY_SHIFT_MOVE_AMOUNT": 10
}
SETTINGS_FILENAME = "editor_settings.json"

FINAL_WIDTH = 4080
FINAL_HEIGHT = 6080
CANVAS_WIDTH = 600
CANVAS_HEIGHT = int(CANVAS_WIDTH * (FINAL_HEIGHT / FINAL_WIDTH))
RULER_SIZE = 25
PANEL_WIDTH = 350
ROTATION_SNAP_DEGREES = 15

# ==============================================================================
# LOGIKA UNDO/REDO (COMMAND PATTERN)
# ==============================================================================
class Command:
    def execute(self):
        raise NotImplementedError
    def undo(self):
        raise NotImplementedError

class TransformCommand(Command):
    def __init__(self, editor, slots, before_states, after_states):
        self.editor = editor
        self.slots = list(slots)
        self.before_states = before_states
        self.after_states = after_states

    def execute(self):
        for slot in self.slots:
            if self.editor.is_slot_valid(slot):
                slot.set_data(self.after_states[slot.id])
                self.editor.update_slots_visuals([slot])

    def undo(self):
        for slot in self.slots:
            if self.editor.is_slot_valid(slot):
                slot.set_data(self.before_states[slot.id])
                self.editor.update_slots_visuals([slot])

class CreateCommand(Command):
    def __init__(self, editor, slot_data_list):
        self.editor = editor
        self.slot_data_list = slot_data_list
        self.created_slots = []

    def execute(self):
        self.created_slots.clear()
        for data in self.slot_data_list:
            slot = self.editor.create_slot_from_data(data)
            self.created_slots.append(slot)
        self.editor.select_slots(self.created_slots)

    def undo(self):
        self.editor.delete_slots(self.created_slots, register_undo=False)

class DeleteCommand(Command):
    def __init__(self, editor, slots_to_delete):
        self.editor = editor
        self.slots_to_delete = list(slots_to_delete)
        self.slot_data = [s.get_data() for s in slots_to_delete]

    def execute(self):
        self.editor.delete_slots(self.slots_to_delete, register_undo=False)

    def undo(self):
        self.slots_to_delete.clear()
        for data in self.slot_data:
            slot = self.editor.create_slot_from_data(data)
            self.slots_to_delete.append(slot)
        self.editor.select_slots(self.slots_to_delete)

class UndoManager:
    def __init__(self, editor):
        self.editor = editor
        self.undo_stack = []
        self.redo_stack = []

    def register(self, command):
        self.undo_stack.append(command)
        self.redo_stack.clear()
        self.update_menu_state()

    def undo(self):
        if self.undo_stack:
            command = self.undo_stack.pop()
            command.undo()
            self.redo_stack.append(command)
            self.update_menu_state()

    def redo(self):
        if self.redo_stack:
            command = self.redo_stack.pop()
            command.execute()
            self.undo_stack.append(command)
            self.update_menu_state()

    def clear(self):
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.update_menu_state()

    def update_menu_state(self):
        self.editor.update_undo_redo_menu_state()

# ==============================================================================
# CLASS SLOT UNTUK OBJEK FOTO
# ==============================================================================
class Slot:
    def __init__(self, canvas, data, on_update_callback):
        self.canvas = canvas
        self.on_update_callback = on_update_callback
        self.id = id(self)
        self.canvas_items = []
        self.set_data(data)
        self.draw()

    def set_data(self, data):
        self.name = data.get("name", f"Slot {data.get('photo_index', 0)}")
        self.x = data.get("x", 100)
        self.y = data.get("y", 100)
        self.width = data.get("width", 150)
        self.height = data.get("height", int(150 * 9/16))
        self.rotation_angle = data.get("rotation_angle", 0)
        self.photo_index = data.get("photo_index", 0)
        self.is_selected = data.get("is_selected", False)
        self.is_visible = data.get("is_visible", True)
        self.aspect_lock_16_9 = data.get("aspect_lock_16_9", False)
        self.is_locked = data.get("is_locked", False)

    def get_data(self):
        return {
            "name": self.name, "x": self.x, "y": self.y,
            "width": self.width, "height": self.height,
            "rotation_angle": self.rotation_angle, "photo_index": self.photo_index,
            "is_selected": self.is_selected, "is_visible": self.is_visible,
            "aspect_lock_16_9": self.aspect_lock_16_9, "is_locked": self.is_locked
        }

    def draw(self):
        self.destroy_canvas_items()
        if not self.is_visible:
            return

        zoom = self.canvas.zoom_factor
        offset_x, offset_y = self.canvas.offset
        screen_x = (self.x - offset_x) * zoom
        screen_y = (self.y - offset_y) * zoom
        screen_w, screen_h = self.width * zoom, self.height * zoom
        center_x, center_y = screen_x + screen_w / 2, screen_y + screen_h / 2
        
        points = [(screen_x, screen_y), (screen_x + screen_w, screen_y), (screen_x + screen_w, screen_y + screen_h), (screen_x, screen_y + screen_h)]
        rotated_points = [self._rotate_point(p[0], p[1], center_x, center_y) for p in points]
        
        outline_color = "orange" if self.is_selected else "cyan"
        outline_width = 3 if self.is_selected else 2
        stipple_pattern = "gray50"
        fill_color = "#606060" if self.is_locked else "blue"
        common_tags = (f"slot_{self.id}", "slot_item")
        
        polygon_id = self.canvas.create_polygon(rotated_points, outline=outline_color, width=outline_width, fill=fill_color, stipple=stipple_pattern, tags=common_tags + ("slot_body",))
        self.canvas_items.append(polygon_id)

        if self.is_selected and not self.is_locked:
            self._draw_handles(rotated_points, common_tags)
            top_mid_x, top_mid_y = screen_x + screen_w / 2, screen_y
            rot_handle_start_x, rot_handle_start_y = self._rotate_point(top_mid_x, top_mid_y, center_x, center_y)
            rot_handle_end_x = rot_handle_start_x - (center_x - rot_handle_start_x) * 0.3
            rot_handle_end_y = rot_handle_start_y - (center_y - rot_handle_start_y) * 0.3
            self.canvas_items.append(self.canvas.create_line(rot_handle_start_x, rot_handle_start_y, rot_handle_end_x, rot_handle_end_y, fill="red", width=2, tags=common_tags))
            self.canvas_items.append(self.canvas.create_oval(rot_handle_end_x - 6, rot_handle_end_y - 6, rot_handle_end_x + 6, rot_handle_end_y + 6, fill="red", outline="black", tags=common_tags + ("rotate_handle",)))

    def _draw_handles(self, rotated_points, common_tags):
        p0, p1, p2, p3 = rotated_points
        handle_positions = {'nw': p0, 'n': ((p0[0]+p1[0])/2, (p0[1]+p1[1])/2), 'ne': p1, 'w': ((p0[0]+p3[0])/2, (p0[1]+p3[1])/2), 'e': ((p1[0]+p2[0])/2, (p1[1]+p2[1])/2), 'sw': p3, 's': ((p2[0]+p3[0])/2, (p2[1]+p3[1])/2), 'se': p2}
        for name, pos in handle_positions.items():
            x, y = pos
            handle_id = self.canvas.create_rectangle(x-4, y-4, x+4, y+4, fill="yellow", outline="black", tags=common_tags + ("resize_handle", f"handle_{name}"))
            self.canvas_items.append(handle_id)

    def destroy_canvas_items(self):
        for item_id in self.canvas_items:
            self.canvas.delete(item_id)
        self.canvas_items.clear()

    def _rotate_point(self, x, y, cx, cy):
        angle_rad = math.radians(self.rotation_angle)
        temp_x, temp_y = x - cx, y - cy
        return temp_x * math.cos(angle_rad) - temp_y * math.sin(angle_rad) + cx, temp_x * math.sin(angle_rad) + temp_y * math.cos(angle_rad) + cy

    def set_selected(self, selected_status):
        if self.is_selected != selected_status:
            self.is_selected = selected_status
            self.draw()
            self.on_update_callback([self], from_selection=True)

    def to_dict(self):
        return {"photo_index": self.photo_index, "position": [int(self.x), int(self.y)], "size": [int(self.width), int(self.height)], "rotation": int(self.rotation_angle)}

# ==============================================================================
# CLASS PANEL UI
# ==============================================================================
class LayerPanel(tk.Frame):
    def __init__(self, parent, editor):
        super().__init__(parent, bd=1, relief="sunken")
        self.editor = editor
        self.layer_widgets = {}
        self.COLOR_DEFAULT, self.COLOR_SELECTED = self.cget('bg'), '#cce5ff'
        
        tk.Label(self, text="Layers & Properties", font=("Arial", 12, "bold")).pack(pady=5, padx=5)
        
        self.canvas = tk.Canvas(self, borderwidth=0, highlightthickness=0)
        self.frame = tk.Frame(self.canvas)
        self.scrollbar = tk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        
        self.scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas_frame = self.canvas.create_window((0,0), window=self.frame, anchor="nw")
        
        self.frame.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind('<Configure>', lambda e: self.canvas.itemconfig(self.canvas_frame, width=e.width))

    def sync_ui(self, slots):
        for child in self.frame.winfo_children():
            child.destroy()
        self.layer_widgets.clear()
        for slot in reversed(slots):
            self._add_layer_widget(slot)

    def _add_layer_widget(self, slot):
        row_frame = tk.Frame(self.frame)
        row_frame.pack(fill="x", expand=True, pady=2, padx=2)
        
        vars_dict = {
            'name': tk.StringVar(value=slot.name), 
            'pos_x': tk.DoubleVar(value=slot.x), 'pos_y': tk.DoubleVar(value=slot.y),
            'size_w': tk.DoubleVar(value=slot.width), 'size_h': tk.DoubleVar(value=slot.height),
            'rot': tk.DoubleVar(value=slot.rotation_angle), 
            'visible': tk.BooleanVar(value=slot.is_visible), 
            'lock_16_9': tk.BooleanVar(value=slot.aspect_lock_16_9),
            'locked': tk.BooleanVar(value=slot.is_locked)
        }
        
        def on_entry_update(event=None):
            before_state = {slot.id: slot.get_data()}
            slot.name = vars_dict['name'].get()
            slot.x, slot.y = vars_dict['pos_x'].get(), vars_dict['pos_y'].get()
            slot.width, slot.height = vars_dict['size_w'].get(), vars_dict['size_h'].get()
            slot.rotation_angle = vars_dict['rot'].get()
            slot.is_visible = vars_dict['visible'].get()
            slot.aspect_lock_16_9 = vars_dict['lock_16_9'].get()
            slot.is_locked = vars_dict['locked'].get()
            after_state = {slot.id: slot.get_data()}
            
            if before_state != after_state:
                self.editor.undo_manager.register(TransformCommand(self.editor, [slot], before_state, after_state))
            
            self.editor.update_slots_visuals([slot])
        
        header_frame = tk.Frame(row_frame)
        header_frame.pack(fill="x")
        
        vis_check = tk.Checkbutton(header_frame, variable=vars_dict['visible'], command=on_entry_update, text="V")
        vis_check.pack(side="left")
        lock_check_widget = tk.Checkbutton(header_frame, variable=vars_dict['locked'], command=on_entry_update, text="L")
        lock_check_widget.pack(side="left", padx=2)
        
        name_entry = tk.Entry(header_frame, textvariable=vars_dict['name'])
        name_entry.pack(side="left", fill="x", expand=True)
        name_entry.bind("<Return>", on_entry_update)
        name_entry.bind("<FocusOut>", on_entry_update)
        
        prop_frame = tk.Frame(row_frame)
        prop_frame.pack(fill="x", padx=15, pady=2)
        
        tk.Label(prop_frame, text="Pos:").grid(row=0, column=0, sticky='w', pady=1)
        tk.Entry(prop_frame, textvariable=vars_dict['pos_x'], width=6).grid(row=0, column=1, padx=(2,5))
        tk.Entry(prop_frame, textvariable=vars_dict['pos_y'], width=6).grid(row=0, column=2)
        tk.Label(prop_frame, text="Size:").grid(row=0, column=3, sticky='w', padx=(8,0), pady=1)
        tk.Entry(prop_frame, textvariable=vars_dict['size_w'], width=6).grid(row=0, column=4, padx=(2,5))
        tk.Entry(prop_frame, textvariable=vars_dict['size_h'], width=6).grid(row=0, column=5)
        tk.Label(prop_frame, text="Rot:").grid(row=1, column=0, sticky='w', pady=1)
        tk.Entry(prop_frame, textvariable=vars_dict['rot'], width=6).grid(row=1, column=1)
        
        lock_16_9_check = tk.Checkbutton(prop_frame, text="16:9", variable=vars_dict['lock_16_9'], command=on_entry_update)
        lock_16_9_check.grid(row=1, column=3, columnspan=3, sticky='w', padx=(8,0))
        
        ttk.Separator(row_frame, orient='horizontal').pack(fill='x', pady=5)
        
        self.layer_widgets[slot.id] = {
            "frame": row_frame, "header": header_frame, "properties": prop_frame, 
            "vis_check": vis_check, "lock_check": lock_check_widget, 
            "lock_16_9_check": lock_16_9_check, "vars": vars_dict
        }
        self.set_layer_selected_state(slot, slot.is_selected)

    def set_layer_selected_state(self, slot, is_selected):
        if slot.id in self.layer_widgets:
            widgets = self.layer_widgets[slot.id]
            new_color = self.COLOR_SELECTED if is_selected else self.COLOR_DEFAULT
            for key, widget in widgets.items():
                if key != 'vars':
                    widget.config(bg=new_color)
                    if key == 'properties':
                        for child in widget.winfo_children():
                            if isinstance(child, (tk.Label, tk.Checkbutton)):
                                child.config(bg=new_color)

    def update_properties(self, slot):
        if slot.id in self.layer_widgets:
            v = self.layer_widgets[slot.id]["vars"]
            v['name'].set(slot.name)
            v['pos_x'].set(round(slot.x, 1))
            v['pos_y'].set(round(slot.y, 1))
            v['size_w'].set(round(slot.width, 1))
            v['size_h'].set(round(slot.height, 1))
            v['rot'].set(round(slot.rotation_angle % 360, 1))
            v['visible'].set(slot.is_visible)
            v['lock_16_9'].set(slot.aspect_lock_16_9)
            v['locked'].set(slot.is_locked)

# ==============================================================================
# CLASS APLIKASI UTAMA
# ==============================================================================
class FrameLayoutEditor(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Frame Layout Editor Pro")
        self.load_settings()
        self.geometry(f"{CANVAS_WIDTH + RULER_SIZE + PANEL_WIDTH}x{CANVAS_HEIGHT + RULER_SIZE + 50}")
        
        self.frame_path, self.original_frame_image, self.photo_image = None, None, None
        self.image_cache = {}
        self.slots, self.selected_slots = [], []
        self._drag_state, self.clipboard, self.VIRTUAL_WORLD_SIZE = {}, None, (10000, 15000)
        self.zoom_var = tk.StringVar()
        self.is_panning_or_zooming = False
        
        self.undo_manager = UndoManager(self)
        self.setup_ui()
        self.undo_manager.update_menu_state()
        self.setup_bindings()

    def setup_ui(self):
        self.menu_bar = tk.Menu(self)
        self.config(menu=self.menu_bar)
        
        file_menu = tk.Menu(self.menu_bar, tearoff=0)
        self.menu_bar.add_cascade(label="File", menu=file_menu)
        file_menu.add_command(label="Load Frame Image...", command=self.load_frame_image_dialog)
        file_menu.add_command(label="Load Project...", command=self.load_project)
        file_menu.add_command(label="Save Project...", command=self.save_project)
        file_menu.add_separator()
        file_menu.add_command(label="Generate Final JSON...", command=self.generate_json)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.quit)

        self.edit_menu = tk.Menu(self.menu_bar, tearoff=0)
        self.menu_bar.add_cascade(label="Edit", menu=self.edit_menu)
        self.edit_menu.add_command(label="Undo", accelerator="Ctrl+Z", command=self.undo_manager.undo)
        self.edit_menu.add_command(label="Redo", accelerator="Ctrl+Y", command=self.undo_manager.redo)
        self.edit_menu.add_separator()
        self.edit_menu.add_command(label="Copy", accelerator="Ctrl+C", command=self.copy_selection)
        self.edit_menu.add_command(label="Paste", accelerator="Ctrl+V", command=self.paste_from_clipboard)
        self.edit_menu.add_command(label="Duplicate", accelerator="Ctrl+D", command=self.duplicate_selection)
        self.edit_menu.add_separator()
        self.edit_menu.add_command(label="Delete", accelerator="Delete/Backspace", command=self.delete_selection)
        self.edit_menu.add_separator()
        self.edit_menu.add_command(label="Preferences...", command=self.open_preferences)
        
        toolbar = tk.Frame(self, bd=1, relief="raised")
        toolbar.pack(side="top", fill="x")
        tk.Button(toolbar, text="Add Slot", command=self.add_slot).pack(side="left", padx=5, pady=2)
        dist_h_btn = tk.Button(toolbar, text="Distribute H", command=lambda: self.distribute_selection('h'))
        dist_h_btn.pack(side="left", padx=5, pady=2)
        dist_v_btn = tk.Button(toolbar, text="Distribute V", command=lambda: self.distribute_selection('v'))
        dist_v_btn.pack(side="left", padx=(0,5), pady=2)
        
        tk.Label(toolbar, text="Zoom:").pack(side="left", padx=(10, 2))
        zoom_entry = tk.Entry(toolbar, width=8, textvariable=self.zoom_var)
        zoom_entry.pack(side="left")
        zoom_entry.bind("<Return>", self.set_zoom_from_entry)
        
        main_frame = tk.Frame(self)
        main_frame.pack(fill="both", expand=True)
        
        self.layer_panel = LayerPanel(main_frame, self)
        self.layer_panel.pack(side="right", fill="y", padx=5, pady=5, ipadx=5)
        
        canvas_area = tk.Frame(main_frame)
        canvas_area.pack(side="left", fill="both", expand=True, padx=5, pady=5)
        
        self.ruler_x = tk.Canvas(canvas_area, height=RULER_SIZE, highlightthickness=0, bg="#333")
        self.ruler_y = tk.Canvas(canvas_area, width=RULER_SIZE, highlightthickness=0, bg="#333")
        self.canvas = tk.Canvas(canvas_area, bg="#555555", highlightthickness=0)
        self.v_scrollbar = ttk.Scrollbar(canvas_area, orient="vertical", command=self.handle_vertical_scroll)
        self.h_scrollbar = ttk.Scrollbar(canvas_area, orient="horizontal", command=self.handle_horizontal_scroll)
        
        self.canvas.zoom_factor = 1.0
        self.canvas.offset = (0, 0)
        
        canvas_area.grid_rowconfigure(1, weight=1)
        canvas_area.grid_columnconfigure(1, weight=1)
        self.ruler_x.grid(row=0, column=1, sticky="ew")
        self.ruler_y.grid(row=1, column=0, sticky="ns")
        self.canvas.grid(row=1, column=1, sticky="nsew")
        self.v_scrollbar.grid(row=1, column=2, sticky="ns")
        self.h_scrollbar.grid(row=2, column=1, sticky="ew")
        
        self.draw_rulers()
        self.update_scrollbars()

    def setup_bindings(self):
        self.bind_all("<Control-z>", lambda e: self.undo_manager.undo())
        self.bind_all("<Control-y>", lambda e: self.undo_manager.redo())
        self.bind_all("<Control-c>", self.copy_selection)
        self.bind_all("<Control-v>", self.paste_from_clipboard)
        self.bind_all("<Control-d>", self.duplicate_selection)
        self.bind_all("<Delete>", self.delete_selection)
        self.bind_all("<BackSpace>", self.delete_selection)
        self.bind_all("<KeyPress>", self.handle_key_press)
        
        self.canvas.bind("<Button-1>", self.on_canvas_press)
        self.canvas.bind("<B1-Motion>", self.on_canvas_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_canvas_release)
        self.canvas.bind("<MouseWheel>", self.on_scroll)
        self.canvas.bind("<Shift-MouseWheel>", self.on_scroll_horizontal)
        
        if sys.platform == "darwin":
            self.canvas.bind("<Command-MouseWheel>", self.on_zoom)
        else:
            self.canvas.bind("<Control-Button-4>", self.on_zoom)
            self.canvas.bind("<Control-Button-5>", self.on_zoom)
        
        self.canvas.tag_bind("resize_handle", "<Enter>", self.on_handle_enter)
        self.canvas.tag_bind("resize_handle", "<Leave>", self.on_handle_leave)
        self.canvas.tag_bind("rotate_handle", "<Enter>", lambda e: self.canvas.config(cursor="exchange"))
        self.canvas.tag_bind("rotate_handle", "<Leave>", lambda e: self.canvas.config(cursor=""))
        self.canvas.tag_bind("slot_body", "<Enter>", lambda e: self.canvas.config(cursor="fleur"))
        self.canvas.tag_bind("slot_body", "<Leave>", lambda e: self.canvas.config(cursor=""))

    def on_handle_enter(self, event):
        tags = self.canvas.gettags(tk.CURRENT)
        handle_tag = next((t for t in tags if t.startswith("handle_")), None)
        if not handle_tag: return
        handle_type = handle_tag.split('_')[1]
        cursors = {'n': 'sb_v_double_arrow', 's': 'sb_v_double_arrow', 'e': 'sb_h_double_arrow', 'w': 'sb_h_double_arrow', 'nw': 'size_nw_se', 'se': 'size_nw_se', 'ne': 'size_ne_sw', 'sw': 'size_ne_sw'}
        if handle_type in cursors:
            self.canvas.config(cursor=cursors[handle_type])

    def on_handle_leave(self, event):
        self.canvas.config(cursor="")

    def update_undo_redo_menu_state(self):
        self.edit_menu.entryconfig("Undo", state="normal" if self.undo_manager.undo_stack else "disabled")
        self.edit_menu.entryconfig("Redo", state="normal" if self.undo_manager.redo_stack else "disabled")

    def get_ruler_step(self):
        zoom = self.canvas.zoom_factor
        possible_steps = [5, 10, 25, 50, 100, 200, 500, 1000, 2500, 5000]
        for step in possible_steps:
            if step * zoom > 50:
                return step
        return possible_steps[-1]

    def draw_rulers(self):
        self.ruler_x.delete("all")
        self.ruler_y.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w == 1 and h == 1 or self.canvas.zoom_factor < 0.005:
            return
        
        zoom, (offset_x, offset_y) = self.canvas.zoom_factor, self.canvas.offset
        step = self.get_ruler_step()
        
        start_world_x = int(offset_x / step) * step
        for i_world in range(start_world_x, int(offset_x + w / zoom) + step, step):
            screen_x = (i_world - offset_x) * zoom
            self.ruler_x.create_line(screen_x, RULER_SIZE, screen_x, RULER_SIZE - 10, fill="white")
            self.ruler_x.create_text(screen_x + 2, RULER_SIZE - 12, text=str(i_world), fill="white", font=("Arial", 8), anchor="sw")

        start_world_y = int(offset_y / step) * step
        for i_world in range(int(start_world_y), int(offset_y + h / zoom) + int(step), step):
            screen_y = (i_world - offset_y) * zoom
            self.ruler_y.create_line(RULER_SIZE, screen_y, RULER_SIZE - 10, screen_y, fill="white")
            self.ruler_y.create_text(RULER_SIZE - 12, screen_y + 2, text=str(i_world), fill="white", font=("Arial", 8), anchor="e")

    def update_all_visuals(self, high_quality=True):
        self.update_background_image(high_quality)
        for s in self.slots: s.draw()
        if high_quality:
            self.layer_panel.sync_ui(self.slots)
            for s in self.slots: self.layer_panel.set_layer_selected_state(s, s.is_selected)
        self.draw_rulers()
        self.update_scrollbars()
        self.update_zoom_display()

    def update_slots_visuals(self, slots_to_update, from_selection=False):
        for slot in slots_to_update:
            slot.draw()
            if not from_selection:
                self.layer_panel.update_properties(slot)

    def update_scrollbars(self):
        zoom = self.canvas.zoom_factor; offset_x, offset_y = self.canvas.offset
        vw, vh = self.VIRTUAL_WORLD_SIZE
        canvas_w, canvas_h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if canvas_w <= 1 or canvas_h <= 1: return
        
        vr_x = (canvas_w / zoom) / vw
        self.h_scrollbar.set(*(0, 1) if vr_x >= 1.0 else (offset_x/vw, (offset_x + (canvas_w/zoom))/vw))
        
        vr_y = (canvas_h / zoom) / vh
        self.v_scrollbar.set(*(0, 1) if vr_y >= 1.0 else (offset_y/vh, (offset_y + (canvas_h/zoom))/vh))

    def update_zoom_display(self):
        self.zoom_var.set(f"{self.canvas.zoom_factor * 100:.1f}%")

    def set_zoom_from_entry(self, event=None):
        try:
            zoom_val = float(self.zoom_var.get().strip().replace('%',''))
            self.canvas.zoom_factor = zoom_val / 100.0
            self.update_all_visuals()
        except (ValueError, TypeError):
            self.update_zoom_display()

    def on_zoom(self, event):
        self.is_panning_or_zooming = True
        delta = 0
        if event.num == 4: delta = 1
        elif event.num == 5: delta = -1
        elif hasattr(event, 'delta'): delta = event.delta
        
        if delta != 0:
            factor = 1.1 if delta > 0 else 1/1.1
            self.canvas.zoom_factor *= factor
            self.update_all_visuals(high_quality=False)
            self.on_interaction_end_scheduled()

    def on_scroll(self, event):
        if event.state & 0x0004: return
        self.is_panning_or_zooming = True
        self.canvas.offset = (self.canvas.offset[0], self.canvas.offset[1] - (event.delta / self.canvas.zoom_factor))
        self.update_all_visuals(high_quality=False)
        self.on_interaction_end_scheduled()

    def on_scroll_horizontal(self, event):
        self.is_panning_or_zooming = True
        self.canvas.offset = (self.canvas.offset[0] - (event.delta / self.canvas.zoom_factor), self.canvas.offset[1])
        self.update_all_visuals(high_quality=False)
        self.on_interaction_end_scheduled()

    def handle_vertical_scroll(self, *args):
        self.is_panning_or_zooming = True
        vw, vh = self.VIRTUAL_WORLD_SIZE
        if args[0] == "moveto":
            self.canvas.offset = (self.canvas.offset[0], float(args[1]) * vh)
        elif args[0] == "scroll":
            self.canvas.offset = (self.canvas.offset[0], self.canvas.offset[1] + ((int(args[1]) * 50) / self.canvas.zoom_factor))
        self.update_all_visuals(high_quality=False)
        self.on_interaction_end_scheduled()
        
    def handle_horizontal_scroll(self, *args):
        self.is_panning_or_zooming = True
        vw, vh = self.VIRTUAL_WORLD_SIZE
        if args[0] == "moveto":
            self.canvas.offset = (float(args[1]) * vw, self.canvas.offset[1])
        elif args[0] == "scroll":
            self.canvas.offset = (self.canvas.offset[0] + ((int(args[1]) * 50) / self.canvas.zoom_factor), self.canvas.offset[1])
        self.update_all_visuals(high_quality=False)
        self.on_interaction_end_scheduled()
    
    def on_canvas_press(self, event):
        self.focus_set()
        world_x, world_y = (event.x / self.canvas.zoom_factor) + self.canvas.offset[0], (event.y / self.canvas.zoom_factor) + self.canvas.offset[1]
        clicked_item_id = self.canvas.find_closest(event.x, event.y)
        tags = self.canvas.gettags(clicked_item_id[0]) if clicked_item_id else []
        self.is_panning_or_zooming = True
        
        slot_to_select = self.get_slot_by_id(int(next((t for t in tags if t.startswith("slot_")), "slot_0").split('_')[1])) if "slot_item" in tags else None
        
        if slot_to_select and not slot_to_select.is_locked:
            if not (event.state & 0x0001 or event.state & 0x0004):
                if slot_to_select not in self.selected_slots:
                    self.select_slots([slot_to_select])
            else:
                new_selection = self.selected_slots[:]
                if slot_to_select in new_selection:
                    new_selection.remove(slot_to_select)
                else:
                    new_selection.append(slot_to_select)
                self.select_slots(new_selection)
            
            drag_type, handle_type = "body", None
            if "resize_handle" in tags:
                drag_type, handle_type = "resize", next((t.split('_')[1] for t in tags if t.startswith("handle_")), None)
            elif "rotate_handle" in tags:
                drag_type = "rotate"
            self._drag_state = {"type": drag_type, "handle_type": handle_type, "start_x": world_x, "start_y": world_y, "before_states": {s.id: s.get_data() for s in self.selected_slots}}
        elif "slot_item" not in tags:
            self.select_slots([])
        
    def on_canvas_drag(self, event):
        if not self._drag_state or not self.selected_slots: return
        world_x, world_y = (event.x / self.canvas.zoom_factor) + self.canvas.offset[0], (event.y / self.canvas.zoom_factor) + self.canvas.offset[1]
        drag_type, shift_pressed = self._drag_state.get("type"), (event.state & 0x0001)
        
        for slot in self.selected_slots:
            if drag_type == "body":
                initial_state = self._drag_state["before_states"][slot.id]
                total_dx, total_dy = world_x - self._drag_state["start_x"], world_y - self._drag_state["start_y"]
                slot.x, slot.y = initial_state["x"] + total_dx, initial_state["y"] + total_dy
            elif drag_type == "resize":
                self.resize_slot(slot, world_x, world_y, shift_pressed)
            elif drag_type == "rotate":
                initial_state = self._drag_state["before_states"][slot.id]
                center_x, center_y = initial_state["x"] + initial_state["width"] / 2, initial_state["y"] + initial_state["height"] / 2
                angle = math.degrees(math.atan2(world_y - center_y, world_x - center_y)) + 90
                slot.rotation_angle = round(angle / ROTATION_SNAP_DEGREES) * ROTATION_SNAP_DEGREES if shift_pressed else angle
        
        self.update_slots_visuals(self.selected_slots)
        self.on_interaction_end_scheduled()
        
    def resize_slot(self, slot, mouse_x, mouse_y, shift_pressed):
        initial_state = self._drag_state["before_states"][slot.id]
        handle = self._drag_state["handle_type"]
        
        dx_world = mouse_x - self._drag_state["start_x"]
        dy_world = mouse_y - self._drag_state["start_y"]
        
        angle_rad_inv = math.radians(-initial_state["rotation_angle"])
        udx = dx_world * math.cos(angle_rad_inv) - dy_world * math.sin(angle_rad_inv)
        udy = dx_world * math.sin(angle_rad_inv) + dy_world * math.cos(angle_rad_inv)
        
        x, y, w, h = initial_state['x'], initial_state['y'], initial_state['width'], initial_state['height']
        
        if 'e' in handle: w += udx
        if 'w' in handle: w -= udx
        if 's' in handle: h += udy
        if 'n' in handle: h -= udy
        
        if w < 20: w = 20
        if h < 20: h = 20

        if slot.aspect_lock_16_9:
            if 'e' in handle or 'w' in handle or 'ne' in handle or 'se' in handle:
                h = w * (9/16)
            else:
                w = h * (16/9)
        elif shift_pressed and len(handle) == 2:
            ratio = initial_state["height"] / initial_state["width"]
            if abs(udx) > abs(udy):
                h = w * ratio
            else:
                w = h / ratio
        
        cx, cy = initial_state["x"] + initial_state["width"] / 2, initial_state["y"] + initial_state["height"] / 2
        new_cx, new_cy = x + w/2, y + h/2
        
        if handle in ['n', 'w', 'ne', 'nw', 'sw']:
            dcx, dcy = new_cx - cx, new_cy - cy
            angle_rad_correct = math.radians(initial_state["rotation_angle"])
            rdx = dcx * math.cos(angle_rad_correct) - dcy * math.sin(angle_rad_correct)
            rdy = dcx * math.sin(angle_rad_correct) + dcy * math.cos(angle_rad_correct)
            x = initial_state['x'] - rdx
            y = initial_state['y'] - rdy

        slot.width, slot.height, slot.x, slot.y = w, h, x, y

    def on_canvas_release(self, event):
        if self._drag_state and self.selected_slots:
            after_states = {s.id: s.get_data() for s in self.selected_slots}
            if self._drag_state["before_states"] != after_states:
                self.undo_manager.register(TransformCommand(self, self.selected_slots, self._drag_state["before_states"], after_states))
        self._drag_state = {}
        self.on_interaction_end()
        
    def on_interaction_end_scheduled(self):
        if hasattr(self, "_interaction_job"):
            self.after_cancel(self._interaction_job)
        self._interaction_job = self.after(250, self.on_interaction_end)
        
    def on_interaction_end(self):
        if self.is_panning_or_zooming:
            self.is_panning_or_zooming = False
            self.update_all_visuals(high_quality=True)
            
    def select_slots(self, slots_to_select):
        for s in self.slots:
            is_sel = s in slots_to_select
            s.set_selected(is_sel)
            self.layer_panel.set_layer_selected_state(s, is_sel)
        self.selected_slots = list(slots_to_select)
        for s in self.selected_slots:
            self.canvas.tag_raise(f"slot_{s.id}")

    def get_slot_by_id(self, slot_id): return next((s for s in self.slots if s.id == slot_id), None)
    def is_slot_valid(self, slot_to_check): return any(s.id == slot_to_check.id for s in self.slots)
    def create_slot_from_data(self, data):
        slot = Slot(self.canvas, data, self.update_slots_visuals)
        self.slots.append(slot)
        self.layer_panel.sync_ui(self.slots)
        return slot
    def add_slot(self):
        index = simpledialog.askinteger("Input", "Enter Photo Index:", parent=self, minvalue=0)
        if index is not None:
            cmd = CreateCommand(self, [{"photo_index": index}])
            self.undo_manager.register(cmd)
            cmd.execute()
    def delete_slots(self, slots_to_delete, register_undo=True):
        ids = {s.id for s in slots_to_delete}
        self.slots = [s for s in self.slots if s.id not in ids]
        self.layer_panel.sync_ui(self.slots)
        for s in slots_to_delete:
            self.canvas.delete(f"slot_{s.id}")
    def delete_selection(self, event=None):
        if self.selected_slots:
            cmd = DeleteCommand(self, self.selected_slots)
            self.undo_manager.register(cmd)
            cmd.execute()
    def duplicate_selection(self, event=None):
        if self.selected_slots:
            data_list = [s.get_data() for s in self.selected_slots]
            for d in data_list: d['x'] += 20; d['y'] += 20
            cmd = CreateCommand(self, data_list)
            self.undo_manager.register(cmd)
            cmd.execute()
    def copy_selection(self, event=None):
        if self.selected_slots:
            self.clipboard = [s.get_data() for s in self.selected_slots]
    def paste_from_clipboard(self, event=None):
        if self.clipboard:
            data_list = [d.copy() for d in self.clipboard]
            for d in data_list:
                d['x'] += 20; d['y'] += 20
            cmd = CreateCommand(self, data_list)
            self.undo_manager.register(cmd)
            cmd.execute()
    def distribute_selection(self, axis='h'):
        if len(self.selected_slots) < 2: return
        before_states = {s.id: s.get_data() for s in self.selected_slots}
        if axis == 'h':
            slots = sorted(self.selected_slots, key=lambda s: s.x)
            if len(slots) > 2:
                total_width = sum(s.width for s in slots)
                min_x = slots[0].x
                max_x = slots[-1].x + slots[-1].width
                gap = (max_x - min_x - total_width) / (len(slots) - 1)
                if gap < 0: messagebox.showwarning("Warning", "Not enough space to distribute horizontally."); return
                current_x = min_x
                for slot in slots:
                    slot.x = current_x
                    current_x += slot.width + gap
        else:
            slots = sorted(self.selected_slots, key=lambda s: s.y)
            if len(slots) > 2:
                total_height = sum(s.height for s in slots)
                min_y = slots[0].y
                max_y = slots[-1].y + slots[-1].height
                gap = (max_y - min_y - total_height) / (len(slots) - 1)
                if gap < 0: messagebox.showwarning("Warning", "Not enough space to distribute vertically."); return
                current_y = min_y
                for slot in slots:
                    slot.y = current_y
                    current_y += slot.height + gap
        after_states = {s.id: s.get_data() for s in self.selected_slots}
        self.undo_manager.register(TransformCommand(self, self.selected_slots, before_states, after_states))
        self.update_slots_visuals(self.selected_slots)
    def load_frame_image_dialog(self):
        path = filedialog.askopenfilename(filetypes=[("Image Files", "*.png;*.jpg;*.jpeg")])
        if path: self.load_frame_image(path)
    def load_frame_image(self, new_path=None):
        if new_path: self.frame_path = new_path
        if not self.frame_path: return
        try:
            with Image.open(self.frame_path) as img: self.original_frame_image = img.copy()
            self.image_cache = {}; self.image_cache[1.0] = self.original_frame_image
            for factor in [0.5, 0.25, 0.1]:
                w, h = int(self.original_frame_image.width*factor), int(self.original_frame_image.height*factor)
                if w > 0 and h > 0: self.image_cache[factor] = self.original_frame_image.resize((w,h), Image.Resampling.LANCZOS)
            self.canvas.zoom_factor = CANVAS_WIDTH / self.original_frame_image.width
            self.canvas.offset = (0,0)
            self.update_all_visuals()
        except Exception as e: messagebox.showerror("Error", f"Could not load frame image:\n{e}"); self.frame_path = None
    def update_background_image(self, high_quality=True):
        if not self.original_frame_image: self.canvas.delete("background_image"); return
        w, h = int(self.original_frame_image.width * self.canvas.zoom_factor), int(self.original_frame_image.height * self.canvas.zoom_factor)
        if w < 1 or h < 1: self.canvas.delete("background_image"); return
        
        source_img = self.original_frame_image
        if self.image_cache:
            best_cache_key = min([k for k in self.image_cache.keys() if k >= self.canvas.zoom_factor], default=max(self.image_cache.keys()))
            source_img = self.image_cache.get(best_cache_key, self.original_frame_image)
        
        resample_filter = Image.Resampling.LANCZOS if high_quality else Image.Resampling.NEAREST
        resized_img = source_img.resize((w, h), resample_filter)
        
        self.photo_image = ImageTk.PhotoImage(resized_img)
        self.canvas.delete("background_image")
        x, y = -self.canvas.offset[0] * self.canvas.zoom_factor, -self.canvas.offset[1] * self.canvas.zoom_factor
        self.canvas.create_image(x, y, anchor="nw", image=self.photo_image, tags="background_image")
        self.canvas.tag_lower("background_image")
    def load_project(self):
        path = filedialog.askopenfilename(defaultextension=".layout", filetypes=[("Layout Files", "*.layout")])
        if not path: return
        with open(path, 'r') as f: project_data = json.load(f)
        self.slots.clear(); self.layer_panel.sync_ui(self.slots); self.canvas.delete("slot_item")
        self.frame_path = project_data.get("frame_path"); self.load_frame_image()
        for slot_data in project_data.get("slots", []): self.create_slot_from_data(slot_data)
        self.undo_manager.clear()
    def save_project(self):
        if not self.frame_path: messagebox.showwarning("Warning", "Please load a frame first."); return
        path = filedialog.asksaveasfilename(defaultextension=".layout", filetypes=[("Layout Files", "*.layout")])
        if not path: return
        project_data = {"frame_path": self.frame_path, "slots": [s.get_data() for s in self.slots]}
        with open(path, 'w') as f: json.dump(project_data, f, indent=2)
    def generate_json(self):
        if not self.slots: messagebox.showinfo("Info", "No slots to export."); return
        output_slots = [s.to_dict() for s in self.slots]
        frame_name = Path(self.frame_path).name if self.frame_path else "your_frame.png"
        final_json = {frame_name: {"slots": sorted(output_slots, key=lambda x: x['photo_index'])}}
        json_multiline = json.dumps(final_json, indent=2)
        pattern = re.compile(r'\[\s+(-?\d+),\s+(-?\d+)\s+\]', re.MULTILINE); json_string = pattern.sub(r'[\1, \2]', json_multiline)
        popup = tk.Toplevel(self); popup.title("Generated JSON"); popup.geometry("400x500")
        text_widget = tk.Text(popup, wrap="word"); text_widget.pack(padx=10, pady=10, fill="both", expand=True)
        text_widget.insert("1.0", json_string); text_widget.config(state="disabled")
        def copy_to_clipboard(): self.clipboard_clear(); self.clipboard_append(json_string); copy_btn.config(text="Copied!")
        copy_btn = tk.Button(popup, text="Copy to Clipboard", command=copy_to_clipboard); copy_btn.pack(pady=5)
    def open_preferences(self):
        pref_win = tk.Toplevel(self); pref_win.title("Preferences"); pref_win.transient(self); pref_win.grab_set()
        key_move_var = tk.IntVar(value=self.settings['KEY_MOVE_AMOUNT']); key_shift_move_var = tk.IntVar(value=self.settings['KEY_SHIFT_MOVE_AMOUNT'])
        tk.Label(pref_win, text="Key Move Amount:").grid(row=0, column=0, padx=10, pady=5, sticky="w"); tk.Entry(pref_win, textvariable=key_move_var).grid(row=0, column=1, padx=10, pady=5)
        tk.Label(pref_win, text="Shift + Key Move Amount:").grid(row=1, column=0, padx=10, pady=5, sticky="w"); tk.Entry(pref_win, textvariable=key_shift_move_var).grid(row=1, column=1, padx=10, pady=5)
        def save_prefs():
            self.settings['KEY_MOVE_AMOUNT'] = key_move_var.get(); self.settings['KEY_SHIFT_MOVE_AMOUNT'] = key_shift_move_var.get(); self.save_settings(); pref_win.destroy()
        tk.Button(pref_win, text="Save & Close", command=save_prefs).grid(row=2, column=0, columnspan=2, pady=10)
    def save_settings(self):
        with open(SETTINGS_FILENAME, 'w') as f: json.dump(self.settings, f, indent=2)
    def load_settings(self):
        if os.path.exists(SETTINGS_FILENAME):
            try:
                with open(SETTINGS_FILENAME, 'r') as f: self.settings = json.load(f)
            except json.JSONDecodeError: self.settings = DEFAULT_SETTINGS.copy()
        else: self.settings = DEFAULT_SETTINGS.copy()
    def handle_key_press(self, event):
        if not self.selected_slots or isinstance(self.focus_get(), tk.Entry): return
        key = event.keysym; dx, dy = 0, 0
        key_move = self.settings.get('KEY_MOVE_AMOUNT', 1); key_shift_move = self.settings.get('KEY_SHIFT_MOVE_AMOUNT', 10)
        if key == "Up": dy = -key_move
        elif key == "Down": dy = key_move
        elif key == "Left": dx = -key_move
        elif key == "Right": dx = key_move
        else: return
        if event.state & 0x0001:
            dx = (dx / key_move if key_move != 0 else 0) * key_shift_move
            dy = (dy / key_move if key_move != 0 else 0) * key_shift_move
        before = {s.id: s.get_data() for s in self.selected_slots}
        for slot in self.selected_slots: slot.x += dx; slot.y += dy
        after = {s.id: s.get_data() for s in self.selected_slots}
        self.undo_manager.register(TransformCommand(self, self.selected_slots, before, after))
        self.update_slots_visuals(self.selected_slots)

if __name__ == "__main__":
    app = FrameLayoutEditor()
    app.mainloop()
