"""Desktop presentation components, shared by the workspace and its dialogs."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
import customtkinter as ctk
from PIL import Image, ImageDraw

BG = "#F6F8FA"
CARD = "#FFFFFF"
TEXT = "#182B35"
SUB = "#627681"
HINT = "#556B77"
BORDER = "#E3E9ED"
PRIMARY = "#087F72"
HOVER = "#06665C"
SOFT = "#E2F2ED"
FIELD = "#F8FAFB"
FONT = "Microsoft YaHei UI"


def icon(name, color=SUB, size=20):
    """Small antialiased line icons with a consistent stroke and optical size."""
    image = Image.new("RGBA", (96, 96))
    d = ImageDraw.Draw(image)
    def line(points, width=6): d.line([(x*4, y*4) for x,y in points], fill=color, width=width, joint="curve")
    def rect(box, radius=3): d.rounded_rectangle(tuple(v*4 for v in box), radius=radius*4, outline=color, width=6)
    if name == "chart":
        line([(4,3),(4,21),(22,21)])
        line([(8,16),(8,11)]); line([(13,16),(13,7)]); line([(18,16),(18,3)])
    elif name == "report":
        rect((5,3,19,21),2); line([(9,8),(15,8)]); line([(9,12),(15,12)]); line([(9,16),(12,16)])
    elif name == "results":
        rect((3,4,21,20),2); line([(8,4),(8,20)]); line([(3,10),(21,10)]); line([(3,15),(21,15)])
    elif name == "send":
        line([(3,4),(21,12),(3,20),(7,12),(3,4)]); line([(7,12),(16,12)])
    elif name == "settings":
        for y, x in ((5,8),(12,16),(19,10)):
            line([(3,y),(21,y)]); d.ellipse(((x-2)*4,(y-2)*4,(x+2)*4,(y+2)*4),fill=CARD,outline=color,width=5)
    elif name == "activity":
        line([(2,12),(6,12),(9,5),(13,19),(16,12),(22,12)])
    elif name == "folder":
        line([(3,7),(3,20),(21,20),(21,7),(12,7),(10,4),(3,4),(3,7)])
    elif name == "calendar":
        rect((3,5,21,21),2); line([(3,10),(21,10)]); line([(8,2),(8,7)]); line([(16,2),(16,7)])
    elif name == "arrow": line([(4,12),(20,12),(14,6)]); line([(20,12),(14,18)])
    elif name == "check": line([(5,12),(10,17),(20,6)])
    elif name == "clock":
        d.ellipse((12,12,84,84),outline=color,width=6); line([(12,7),(12,12),(16,14)])
    elif name == "search":
        d.ellipse((12,12,64,64),outline=color,width=6); line([(15,15),(21,21)])
    elif name == "plus": line([(12,4),(12,20)]); line([(4,12),(20,12)])
    else:
        d.ellipse((12,12,84,84),outline=color,width=6); line([(12,10),(12,17)]); d.ellipse((44,23,52,31),fill=color)
    return ctk.CTkImage(light_image=image, dark_image=image, size=(size,size))


class StateMixin:
    """Uniform busy-state handling for CTk controls and existing ttk editors."""
    def state(self, states=None):
        if states is None:
            return ("disabled",) if self.cget("state") == "disabled" else ()
        if "disabled" in states: self.configure(state="disabled")
        elif "!disabled" in states: self.configure(state="normal")

    def instate(self, states):
        disabled = self.cget("state") == "disabled"
        return all(disabled if s == "disabled" else not disabled for s in states)

    def config(self, **kwargs):
        return self.configure(**kwargs)


class Button(StateMixin, ctk.CTkButton):
    def __init__(self, parent, text, command, kind="secondary", **kwargs):
        colors = {"primary": (PRIMARY, HOVER, CARD, 0),
                  "secondary": (CARD, "#EEF3F5", TEXT, 1),
                  "quiet": ("transparent", "#EAF0F3", SUB, 0),
                  "danger": ("#FFF1F0", "#FBE0DC", "#B8413A", 0)}
        fg, hover, text_color, border = colors[kind]
        kwargs.setdefault("width", 110)
        kwargs.setdefault("height", 36)
        kwargs.setdefault("font", (FONT, 14))
        self._normal_fill = fg
        self._normal_border = border
        if kwargs.get("state") == "disabled":
            fg = "#E6EBEE"
        super().__init__(parent, text=text, command=command, fg_color=fg, text_color_disabled="#576A75",
            hover_color=hover, text_color=text_color, corner_radius=8,
            border_width=border, border_color=BORDER, **kwargs)


        # CTk normally delegates focus to a child label. Keep one tab stop per button.
        tk.Frame.configure(self, takefocus=int(self._state != "disabled"))
        for key in ("<Return>", "<space>"):
            tk.Frame.bind(self, key, self._activate)
        tk.Frame.bind(self, "<FocusIn>", lambda _: self.configure(border_color=PRIMARY, border_width=2))
        tk.Frame.bind(self, "<FocusOut>", lambda _: self.configure(border_color=BORDER, border_width=self._normal_border))

    def _activate(self, event):
        self.invoke()
        return "break"

    def focus_set(self):
        tk.Frame.focus_set(self)

    def configure(self, **kwargs):
        if "state" in kwargs:
            disabled = kwargs["state"] == "disabled"
            kwargs["fg_color"] = "#E6EBEE" if disabled else self._normal_fill
            tk.Frame.configure(self, takefocus=int(not disabled))
        return super().configure(**kwargs)


class Entry(StateMixin, ctk.CTkEntry):
    def __init__(self, parent, **kwargs):
        kwargs.setdefault("height", 38)
        kwargs.setdefault("font", (FONT, 15))
        super().__init__(parent, fg_color=FIELD, text_color=TEXT, border_color=BORDER,
            border_width=1, corner_radius=8, **kwargs)
        self.bind("<FocusIn>", lambda _: self.configure(border_color=PRIMARY), add="+")
        self.bind("<FocusOut>", lambda _: self.configure(border_color=BORDER), add="+")


class CheckBox(StateMixin, ctk.CTkCheckBox):
    def __init__(self, parent, **kwargs):
        super().__init__(parent, font=(FONT,14), text_color=TEXT, fg_color=PRIMARY,
            hover_color=HOVER, border_color="#83959E", border_width=2,
            checkbox_width=21, checkbox_height=21, corner_radius=5, **kwargs)


class ComboBox(StateMixin, ctk.CTkComboBox):
    def __init__(self, parent, **kwargs):
        if "textvariable" in kwargs:
            kwargs["variable"] = kwargs.pop("textvariable")
        kwargs.setdefault("width", 190)
        kwargs.setdefault("height", 36)
        super().__init__(parent, font=(FONT, 14), dropdown_font=(FONT, 14),
            fg_color=FIELD, text_color=TEXT, border_color=BORDER,
            button_color=PRIMARY, button_hover_color=HOVER,
            dropdown_fg_color=CARD, dropdown_text_color=TEXT,
            dropdown_hover_color=SOFT, corner_radius=8, border_width=1, **kwargs)


class RadioButton(StateMixin, ctk.CTkRadioButton):
    def __init__(self, parent, **kwargs):
        super().__init__(parent, font=(FONT, 14), text_color=TEXT,
            fg_color=PRIMARY, hover_color=HOVER, border_color="#83959E",
            radiobutton_width=19, radiobutton_height=19, border_width_unchecked=2,
            border_width_checked=5, **kwargs)


def label(parent, text="", size=13, color=TEXT, bold=False, **kwargs):
    kwargs.setdefault("anchor", "w")
    return ctk.CTkLabel(parent, text=text, font=(FONT,size+1,"bold" if bold else "normal"),
                         text_color=color, **kwargs)


def card(parent, title=None, subtitle=None):
    frame = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=14,
                         border_color=BORDER, border_width=1)
    if title:
        label(frame,title,15,bold=True).pack(anchor="w",padx=22,pady=(18,0))
    if subtitle:
        hint = label(frame,subtitle,12,SUB,justify="left",wraplength=600)
        hint.pack(fill="x",padx=22,pady=(3,0))
        frame.bind("<Configure>",lambda e:hint.configure(wraplength=max(160,int(e.width/ctk.ScalingTracker.get_widget_scaling(frame))-48)),add="+")
    body = ctk.CTkFrame(frame,fg_color="transparent")
    body.pack(fill="both",expand=True,padx=22,pady=(14,20))
    body.grid_columnconfigure(0,weight=1)
    return frame, body


class PageStack(ctk.CTkFrame):
    """Page router: keep workflow transitions independent from navigation chrome."""
    def __init__(self,parent,on_select):
        super().__init__(parent,fg_color=BG,corner_radius=0)
        self.pages=[]; self.current=None; self.on_select=on_select
        self.grid_rowconfigure(0,weight=1); self.grid_columnconfigure(0,weight=1)

    def add(self,page,**metadata):
        self.pages.append((page,metadata))

    def index(self,value):
        if value == "end": return len(self.pages)
        if isinstance(value,int): return value
        return next(i for i,(page,_) in enumerate(self.pages) if page is value or str(page)==str(value))

    def select(self,value=None):
        if value is None: return str(self.current)
        index=self.index(value)
        if self.current: self.current.grid_forget()
        self.current,metadata=self.pages[index]
        self.current.grid(row=0,column=0,sticky="nsew")
        self.on_select(index,metadata)


def configure_tables(root):
    import tkinter.font as font
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont"):
        font.nametofont(name).configure(family=FONT,size=10)
    style=ttk.Style(root); style.theme_use("clam")
    scale=ctk.ScalingTracker.get_widget_scaling(root)
    style.configure("Treeview",background=CARD,fieldbackground=CARD,foreground=TEXT,
        borderwidth=0,relief="flat",rowheight=round(38*scale),font=(FONT,10))
    style.configure("Treeview.Heading",background=FIELD,foreground=SUB,
        relief="flat",borderwidth=0,font=(FONT,10,"bold"),padding=(1,10))
    style.map("Treeview",background=[("selected",SOFT)],foreground=[("selected",PRIMARY)])
    style.map("Treeview.Heading",background=[("active","#ECF2F3")])
    style.layout("Treeview",[("Treeview.treearea",{"sticky":"nswe"})])
    style.configure("TFrame",background=CARD)
    style.configure("TLabel",background=CARD,foreground=TEXT,font=(FONT,10))
    style.configure("TButton",background=CARD,foreground=TEXT,padding=(12,7),borderwidth=0)
    style.map("TButton",background=[("active",SOFT)])
    style.configure("TEntry",fieldbackground=FIELD,foreground=TEXT,padding=6,bordercolor=BORDER)
    style.configure("TCheckbutton",background=CARD,foreground=TEXT,padding=6)
    style.configure("TRadiobutton",background=CARD,foreground=TEXT,padding=5,indicatorsize=round(18*scale))
    style.configure("TLabelframe",background=CARD,bordercolor=BORDER,borderwidth=1,relief="solid",padding=10)
    style.configure("TLabelframe.Label",background=CARD,foreground=SUB,font=(FONT,10,"bold"))
    root._legacy_checks=[]
    size=round(20*scale)
    for selected in (False,True):
        mark=tk.PhotoImage(master=root,width=size+10,height=size)
        mark.put(PRIMARY if selected else '#83959E',to=(0,0,size,size))
        mark.put(PRIMARY if selected else CARD,to=(2,2,size-2,size-2))
        if selected:
            for x in range(size//5,size*4//5):
                y=int(size*.64-(x-size*.4)*.8) if x>=size*.4 else int(size*.45+(x-size*.2)*.95)
                mark.put(CARD,to=(x,max(1,y-1),min(size,x+2),min(size,y+2)))
        root._legacy_checks.append(mark)
    style.element_create('FineOps.Check.indicator','image',root._legacy_checks[0],('selected',root._legacy_checks[1]))
    style.layout('TCheckbutton',[("Checkbutton.padding",{"sticky":"nswe","children":[
        ('FineOps.Check.indicator',{"side":"left","sticky":""}),
        ('Checkbutton.label',{"side":"left","sticky":"nswe"})]})])


def text_area(parent,height=100):
    frame=ctk.CTkFrame(parent,fg_color=CARD,height=height,corner_radius=10,border_width=1,border_color=BORDER)
    text=tk.Text(frame,height=max(2,height//20),wrap="word",font=(FONT,10),
        background=CARD,foreground=TEXT,insertbackground=PRIMARY,selectbackground=SOFT,
        selectforeground=TEXT,relief="flat",borderwidth=0,highlightthickness=0,padx=14,pady=12)
    bar=ctk.CTkScrollbar(frame,command=text.yview,fg_color="transparent",button_color="#C5D1D7",width=12)
    text.configure(yscrollcommand=bar.set)
    bar.pack(side="right",fill="y",padx=(0,3),pady=5)
    text.pack(side="left",fill="both",expand=True,padx=3,pady=3)
    return frame,text
