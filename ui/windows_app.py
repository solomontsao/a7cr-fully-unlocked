"""Native Windows ttk desktop, backed by the independently validating engine."""
from __future__ import annotations

import argparse
import codecs
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import webbrowser

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "engine"))
from common import VERSION
from windows_jobs import (DEVICE_ACTIONS, WRITE_ACTIONS, HOST_ACTIONS, app_directory, create_job,
                          create_acl_repair_job, default_jobs_directory, execute_job, failure_result, read_result)

OFFICIAL_201 = "6f0e088e2aea121fcb6fc32bf57b225c68705939a284741d529d477f0ad90128"
LABELS = {
    "selfcheck": "软件自检", "identify": "识别相机", "driver-status": "驱动诊断",
    "prepare-driver": "准备服务模式驱动", "inspect-dat": "校验所选固件",
    "backup": "读取并备份", "pin": "安装研究 updater", "repair-pin": "修正研究 updater",
    "restore-updater": "恢复原厂 updater", "prepare-restore": "准备原厂 2.01 恢复",
    "verify-device": "回读核验 updater", "verify-factory": "核验原厂程序文件",
    "stage-card": "准备升级卡",
    "repair-jobs-acl": "修复旧任务目录权限",
}


def eligible(command: str, *, busy: bool, checked: bool, identity: dict | None, firmware: dict | None,
             firmware_path: str, volume: str) -> bool:
    if busy:
        return False
    if command in {"selfcheck", "identify", "driver-status"} | HOST_ACTIONS:
        return True
    if not checked:
        return False
    valid_firmware = bool(firmware and firmware.get("ok") is True and firmware.get("signature_valid") is True
                          and firmware.get("checksums_valid") is True and firmware_path)
    if command == "inspect-dat":
        return bool(firmware_path)
    if command == "stage-card":
        return valid_firmware and bool(volume)
    if command in DEVICE_ACTIONS:
        serial = identity.get("usb_serial_sha256") if identity else None
        if not isinstance(serial, str) or not re.fullmatch(r"[0-9a-f]{64}", serial):
            return False
        if command == "pin":
            return valid_firmware and firmware.get("kind") == "research"
        if command == "prepare-restore":
            return valid_firmware and firmware.get("sha256") == OFFICIAL_201
        return True
    return False


def open_local(path: Path) -> None:
    if os.name == "nt":
        os.startfile(str(path))
    elif sys.platform == "darwin":
        subprocess.Popen(["/usr/bin/open", str(path)], stdin=subprocess.DEVNULL)
    else:
        webbrowser.open(path.absolute().as_uri())


class FlowRow(ttk.Frame):
    """Wrap controls onto additional rows when a narrow window needs it."""
    def __init__(self, parent):
        super().__init__(parent)
        self.items = []
        self.bind("<Configure>", self.reflow)

    def add(self, widget):
        self.items.append(widget)
        self.after_idle(self.reflow)

    def reflow(self, event=None):
        available = max(1, self.winfo_width())
        x = row = column = 0
        for widget in self.items:
            width = widget.winfo_reqwidth() + 8
            if x and x + width > available:
                row, column, x = row + 1, 0, 0
            widget.grid(row=row, column=column, padx=(0, 8), pady=4, sticky="w")
            x, column = x + width, column + 1


class ScrollablePage(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0,
                                background=ttk.Style().lookup("TFrame", "background") or "#f0f0f0")
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.scrollbar.grid(row=0, column=1, sticky="ns")
        self.content = ttk.Frame(self.canvas, padding=12)
        self.window = self.canvas.create_window((0, 0), window=self.content, anchor="nw")
        self.canvas.bind("<Configure>", self.resize)
        self.content.bind("<Configure>", self.region)

    def region(self, event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def resize(self, event=None):
        width = max(1, self.canvas.winfo_width())
        self.canvas.itemconfigure(self.window, width=width)
        def wrap(widget):
            for child in widget.winfo_children():
                if isinstance(child, ttk.Label):
                    child.configure(wraplength=max(80, width - 32))
                wrap(child)
        wrap(self.content)
        self.region()

    def contains(self, widget):
        return str(widget).startswith(str(self.content) + ".") or widget is self.content

    def show_widget(self, widget):
        self.update_idletasks()
        height = max(1, self.content.winfo_height())
        top = widget.winfo_rooty() - self.content.winfo_rooty()
        bottom = top + widget.winfo_height()
        visible_top = self.canvas.canvasy(0)
        visible_bottom = visible_top + self.canvas.winfo_height()
        if top < visible_top or bottom > visible_bottom:
            self.canvas.yview_moveto(max(0, (top - 12) / height))
            self.update_idletasks()

    def widget_visible(self, widget):
        return (widget.winfo_ismapped() and widget.winfo_rooty() >= self.canvas.winfo_rooty()
                and widget.winfo_rooty() + widget.winfo_height() <= self.canvas.winfo_rooty() + self.canvas.winfo_height()
                and widget.winfo_rootx() >= self.canvas.winfo_rootx()
                and widget.winfo_rootx() + widget.winfo_width() <= self.canvas.winfo_rootx() + self.canvas.winfo_width())


class Studio:
    def __init__(self, root: tk.Tk, *, smoke: bool = False):
        self.root, self.smoke = root, smoke
        self.busy = False
        self.checked = False
        self.identity = None
        self.firmware = None
        self.active_job = None
        self.last_job = None
        self.uncertain_command = None
        self.completed = queue.Queue()
        self.log_offset = 0
        self.log_decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.jobs = default_jobs_directory()
        self.actions: dict[str, ttk.Button] = {}
        self.ordinary_buttons = []
        self.firmware_path = tk.StringVar()
        self.volume = tk.StringVar()
        self.status = tk.StringVar(value="请先运行软件自检。真机升级与完整恢复验收待执行。")
        self.device_status = tk.StringVar(value="尚未识别相机；启动应用不会访问设备。")
        self.firmware_status = tk.StringVar(value="尚未选择固件。")
        self.power_confirmed = tk.BooleanVar(value=False)
        self.version = tk.StringVar(value="")
        self.task_status = tk.StringVar(value="无正在运行的任务")
        self.root.title(f"A7CR Firmware Studio · Windows {VERSION}")
        icon = Path(getattr(sys, "_MEIPASS", HERE)) / "AppIcon.ico"
        if os.name == "nt" and icon.is_file():
            try:
                self.root.iconbitmap(default=str(icon))
            except tk.TclError:
                pass  # Keep the native default if Windows cannot load this icon.
        scale = max(0.8, float(self.root.winfo_fpixels("1i")) / 96.0)
        screen_width, screen_height = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        work_left = work_top = 0
        work_width, work_height = screen_width, screen_height
        if os.name == "nt":
            try:
                import ctypes
                from ctypes import wintypes
                rectangle = wintypes.RECT()
                if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rectangle), 0):
                    work_left, work_top = rectangle.left, rectangle.top
                    work_width, work_height = rectangle.right - rectangle.left, rectangle.bottom - rectangle.top
            except (AttributeError, OSError):
                pass
        frame_allowance = round(48 * scale)
        available_width = int(work_width * .94)
        available_height = max(200, int((work_height - frame_allowance) * .94))
        width, height = min(round(1000 * scale), available_width), min(round(760 * scale), available_height)
        self.root.geometry(f"{width}x{height}+{work_left + max(0, (work_width-width)//2)}+{work_top + max(0, (work_height-height-frame_allowance)//3)}")
        self.root.minsize(min(round(600 * scale), int(available_width * .8)),
                          min(round(430 * scale), int(available_height * .8)))
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.build()
        self.refresh()
        if not smoke:
            self.recover_notice()
            self.root.after(300, self.poll)

    def label(self, parent, text: str, *, style=None):
        item = ttk.Label(parent, text=text, wraplength=960, justify="left", style=style)
        item.pack(anchor="w", fill="x", pady=(0, 8))
        return item

    def button(self, parent, text: str, callback):
        item = ttk.Button(parent, text=text, command=callback)
        parent.add(item)
        self.ordinary_buttons.append(item)
        return item

    def action(self, parent, command: str):
        item = ttk.Button(parent, text=LABELS[command], command=lambda: self.start(command))
        parent.add(item)
        self.actions[command] = item
        return item

    def row(self, parent):
        frame = FlowRow(parent)
        frame.pack(fill="x", pady=(2, 6))
        return frame

    def build(self):
        style = ttk.Style()
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("Title.TLabel", font=("Microsoft YaHei UI", 19, "bold"))
        style.configure("Heading.TLabel", font=("Microsoft YaHei UI", 11, "bold"))
        main = ttk.Frame(self.root, padding=12)
        main.pack(fill="both", expand=True)
        main.columnconfigure(0, weight=1)
        main.rowconfigure(1, weight=1)
        heading = ttk.Frame(main)
        heading.grid(row=0, column=0, sticky="ew")
        self.label(heading, "A7CR Firmware Studio", style="Title.TLabel")
        self.label(heading, f"Windows {VERSION} · ILCE-7CR · 内部维修测试 / 真机验收待执行")
        heading.bind("<Configure>", lambda event: [label.configure(wraplength=max(80, event.width)) for label in heading.winfo_children()])
        self.tabs = ttk.Notebook(main)
        self.tabs.grid(row=1, column=0, sticky="nsew", pady=(4, 8))
        self.pages = []
        panels = {}
        for title in ("连接与驱动", "固件与升级卡", "Updater 与恢复", "说明与记录"):
            page = ScrollablePage(self.tabs)
            self.pages.append(page)
            self.tabs.add(page, text=title)
            panels[title] = page.content
        self.root.bind_all("<MouseWheel>", self.mousewheel, add="+")
        self.root.bind_all("<Button-4>", self.mousewheel, add="+")
        self.root.bind_all("<Button-5>", self.mousewheel, add="+")
        self.root.bind_all("<FocusIn>", self.focus_visible, add="+")

        panel = panels["连接与驱动"]
        self.label(panel, "1  软件与连接检查", style="Heading.TLabel")
        self.label(panel, "先完成软件自检。连接相机后，设为“大容量存储”、使用直连 USB，并仅连接一台 A7CR。")
        actions = self.row(panel)
        for command in ("selfcheck", "driver-status", "identify"):
            self.action(actions, command)
        ttk.Label(panel, textvariable=self.device_status, wraplength=950).pack(fill="x", pady=8)
        self.label(panel, "2  首次 Windows 驱动准备", style="Heading.TLabel")
        self.label(panel, "先按使用说明为普通 A7CR 身份安装 WinUSB，再识别相机。首次服务身份 054C:0336 需要单独绑定 WinUSB。该步骤只切换临时 USB 服务模式，不写固件。")
        self.action(self.row(panel), "prepare-driver")
        self.label(panel, "操作结束后：在 Zadig 为新出现的 Sony 服务设备绑定 WinUSB → 完全断电并重连 → 回到普通大容量存储模式 → 再次识别。不要反复点击准备驱动。")
        links = self.row(panel)
        self.button(links, "打开 Windows 使用说明", self.open_manual)
        self.button(links, "打开 Zadig 官方网站", lambda: webbrowser.open("https://zadig.akeo.ie/"))
        self.label(panel, "设备任务前的人工确认", style="Heading.TLabel")
        self.power_check = ttk.Checkbutton(panel, text="已确认电量 ≥75%，供电与 USB 稳定", variable=self.power_confirmed)
        self.power_check.pack(anchor="w", pady=5)
        version_row = self.row(panel)
        version_row.add(ttk.Label(version_row, text="机身菜单显示的当前版本："))
        self.version_entry = ttk.Entry(version_row, width=12, textvariable=self.version)
        version_row.add(self.version_entry)
        version_row.add(ttk.Label(version_row, text="例如 2.01；实际版本仍由引擎实时读取"))

        panel = panels["固件与升级卡"]
        self.label(panel, "1  选择并完整校验 DAT", style="Heading.TLabel")
        self.label(panel, "研究 DAT 必须已有匹配签名；本应用不生成任意补丁。校验会读取完整文件，可能需要数分钟。")
        pick = self.row(panel)
        self.button(pick, "选择 DAT 文件…", self.choose_firmware)
        self.button(pick, "使用内置原厂 2.01", self.choose_official)
        self.action(pick, "inspect-dat")
        ttk.Label(panel, textvariable=self.firmware_path, wraplength=950).pack(anchor="w", pady=5)
        ttk.Label(panel, textvariable=self.firmware_status, wraplength=950).pack(anchor="w", pady=5)
        self.label(panel, "2  使用独立读卡器准备升级卡", style="Heading.TLabel")
        self.label(panel, "选择由相机格式化的 FAT32 / exFAT 卡根目录。应用不格式化磁盘；已有不同 BODYDATA.DAT 时会停止。复制完成后仍需在相机菜单执行更新。")
        card_row = self.row(panel)
        self.button(card_row, "选择存储卡根目录…", self.choose_volume)
        self.action(card_row, "stage-card")
        ttk.Label(panel, textvariable=self.volume, wraplength=950).pack(anchor="w", pady=8)

        panel = panels["Updater 与恢复"]
        self.label(panel, "读取与备份", style="Heading.TLabel")
        self.label(panel, "设备操作会弹出本次 Windows UAC 授权，并运行独立可见任务。备份保存在任务目录；请另存一份到其他介质。")
        actions = self.row(panel)
        for command in ("backup", "verify-device", "verify-factory"):
            self.action(actions, command)
        self.label(panel, "研究 updater", style="Heading.TLabel")
        self.label(panel, "安装 / 修正要求实时版本标记 2.01。安装需要先校验版本更高的 A7CR 研究 DAT；未知镜像会停止，不能通过界面跳过。")
        actions = self.row(panel)
        for command in ("pin", "repair-pin"):
            self.action(actions, command)
        self.label(panel, "原厂 2.01 恢复", style="Heading.TLabel")
        self.label(panel, "恢复原厂 updater → 完全断电后重新识别并回读核验 → 校验内置原厂 DAT → 准备恢复版本标记 → 独立读卡器制卡 → 相机菜单升级 → 冷启动和功能验收。每个步骤分别记录结果。")
        actions = self.row(panel)
        for command in ("restore-updater", "prepare-restore"):
            self.action(actions, command)

        panel = panels["说明与记录"]
        self.label(panel, "证据与验收范围", style="Heading.TLabel")
        self.label(panel, "软件自检、离线测试、真实 USB 读取、updater 回读、升级卡复制、机身升级和功能验收是独立状态。本 Windows 候选版本尚待连接相机后进行完整真机验收。")
        self.label(panel, "核验 1,050 个官方普通文件不覆盖全部分区、rootfs、WBI、设置或校准数据；不能单凭文件匹配宣布整机完全恢复原厂。")
        self.label(panel, "默认记录目录：" + str(self.jobs))
        self.label(panel, "每次任务独立保存 request.json、engine.log、原始引擎结果、result.json 和退出码。应用重启仅查看已有记录，不自动重放任务。设备序列身份以哈希绑定；分享日志前仍需检查其中的本机路径和机身专属信息。")
        actions = self.row(panel)
        self.button(actions, "打开 Windows 使用说明", self.open_manual)
        self.button(actions, "打开任务记录目录", self.open_jobs)
        self.button(actions, "查看最近任务结果", self.show_last_result)
        self.action(actions, "repair-jobs-acl")
        self.label(panel, "旧版提权后若任务目录提示“拒绝访问”，可单独修复本机目录权限。该操作请求一次 UAC，仅恢复发起用户对原日志与备份的访问，不连接相机、不重放旧任务。")
        self.label(panel, "安装包未进行商业代码签名。UAC 用于每次显式设备维护，不会让整个桌面界面常驻管理员权限。")

        footer = ttk.Frame(main)
        footer.grid(row=2, column=0, sticky="ew")
        self.status_label = ttk.Label(footer, textvariable=self.status, wraplength=900, style="Heading.TLabel")
        self.status_label.pack(fill="x", pady=4)
        self.progress = ttk.Progressbar(footer, mode="indeterminate")
        self.progress.pack(fill="x", pady=4)
        self.task_label = ttk.Label(footer, textvariable=self.task_status, wraplength=900)
        self.task_label.pack(fill="x")
        self.log_button = ttk.Button(footer, text="查看实时任务日志", command=self.show_log)
        self.log_button.pack(anchor="w", pady=4)
        footer.bind("<Configure>", lambda event: [label.configure(wraplength=max(80, event.width - 10)) for label in (self.status_label, self.task_label)])
        self.log_window = tk.Toplevel(self.root)
        self.log_window.title("A7CR · 实时任务日志")
        self.log_window.geometry(f"{min(self.root.winfo_screenwidth()-60, 1100)}x{min(self.root.winfo_screenheight()-100, 650)}")
        self.log_window.protocol("WM_DELETE_WINDOW", self.log_window.withdraw)
        self.log_window.withdraw()
        log_box = ttk.Frame(self.log_window, padding=10)
        log_box.pack(fill="both", expand=True)
        self.log = tk.Text(log_box, height=8, wrap="word", state="disabled", font=("Consolas", 10))
        self.log.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(log_box, orient="vertical", command=self.log.yview)
        scroll.pack(side="right", fill="y")
        self.log.configure(yscrollcommand=scroll.set)

    def active_page(self):
        selected = self.tabs.select()
        return next((page for page in self.pages if str(page) == selected), None)

    def mousewheel(self, event):
        page = self.active_page()
        if not page or not (page.contains(event.widget) or event.widget in (page.canvas, page.scrollbar)):
            return
        delta = getattr(event, "delta", 0)
        units = (-max(1, abs(int(delta / 120))) if delta > 0 else max(1, abs(int(delta / 120)))) if delta else (-1 if getattr(event, "num", None) == 4 else 1)
        page.canvas.yview_scroll(units * 3, "units")
        return "break"

    def focus_visible(self, event):
        page = self.active_page()
        if page and page.contains(event.widget):
            page.show_widget(event.widget)

    def show_log(self):
        self.log_window.deiconify()
        self.log_window.lift()

    def append(self, text: str):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        if int(self.log.index("end-1c").split(".")[0]) > 5000:
            self.log.delete("1.0", "1000.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def refresh(self):
        for command, button in self.actions.items():
            enabled = eligible(command, busy=self.busy, checked=self.checked, identity=self.identity, firmware=self.firmware,
                               firmware_path=self.firmware_path.get(), volume=self.volume.get())
            button.configure(state="normal" if enabled else "disabled")
        for button in self.ordinary_buttons:
            button.configure(state="disabled" if self.busy else "normal")
        self.power_check.configure(state="disabled" if self.busy else "normal")
        self.version_entry.configure(state="disabled" if self.busy else "normal")

    def choose_firmware(self):
        chosen = filedialog.askopenfilename(title="选择 A7CR DAT", filetypes=[("Sony 固件", "*.DAT *.dat"), ("所有文件", "*.*")])
        if chosen:
            self.firmware_path.set(str(Path(chosen).absolute()))
            self.firmware = None
            self.firmware_status.set("已选择；等待完整签名与内容校验。")
            self.refresh()

    def choose_official(self):
        path = app_directory() / "firmware" / "BODYDATA-2.01.DAT"
        if not path.is_file():
            messagebox.showerror("缺少官方固件", "没有找到内置 Sony 2.01 DAT。请重新安装完整包，或选择与发布哈希一致的官方 DAT。")
            return
        self.firmware_path.set(str(path))
        self.firmware = None
        self.firmware_status.set("已选择内置原厂 2.01；请运行完整校验。")
        self.refresh()

    def choose_volume(self):
        chosen = filedialog.askdirectory(title="选择独立读卡器的存储卡根目录", mustexist=True)
        if chosen:
            self.volume.set(str(Path(chosen).absolute()))
            self.refresh()

    def confirm(self, command: str) -> bool:
        if command in HOST_ACTIONS:
            return messagebox.askokcancel("修复本机任务目录权限", "将通过一次可见 UAC 修复当前用户的任务目录：\n" + str(self.jobs)
                + "\n\n请先确认所有旧任务窗口已结束。本操作保留日志、备份和一次性执行标记，不连接相机，不重放任务。修复后请先查看旧结果，再创建新任务。\n\n现在修复？")
        if command in DEVICE_ACTIONS:
            if not self.power_confirmed.get():
                messagebox.showerror("需要确认当前供电", "请在“连接与驱动”页确认当前电量至少 75% 和稳定连接。")
                return False
            if command in ("pin", "repair-pin") and self.version.get().strip() != "2.01":
                messagebox.showerror("当前版本未确认", "请先确认当前机身菜单版本为 2.01。引擎还会实时读取并核对。")
                return False
            if command == "prepare-driver":
                text = "将对刚识别的 A7CR 执行一次临时服务认证，呈现 054C:0336；不写入固件。\n\n随后为服务设备安装 WinUSB，再完全断电回到大容量存储并重新识别。此任务不会自动重试。\n\n现在开始？"
            else:
                text = "本次操作：" + LABELS[command] + "\n\n请确认目标是刚识别的这台 A7CR，供电稳定。随后 Windows 将请求本次 UAC 授权。任务期间不能关闭应用或拔线；失败不会自动重试。\n\n现在开始？"
            return messagebox.askokcancel("确认本次设备任务", text)
        if command == "stage-card":
            return messagebox.askokcancel("确认升级卡目标", "将校验并复制固件到：\n" + self.volume.get() + "\n\n请确认是独立读卡器中的目标卡。应用不格式化卡，也不覆盖不同的 BODYDATA.DAT。")
        return True

    def start(self, command: str):
        if not eligible(command, busy=self.busy, checked=self.checked, identity=self.identity, firmware=self.firmware,
                        firmware_path=self.firmware_path.get(), volume=self.volume.get()):
            return
        if not self.confirm(command):
            return
        try:
            if command in HOST_ACTIONS:
                path, digest = create_acl_repair_job()
            else:
                path, digest = create_job(self.jobs, command,
                    file=self.firmware_path.get() if command in {"inspect-dat", "stage-card", "pin", "prepare-restore"} else None,
                    volume=self.volume.get() if command == "stage-card" else None,
                    serial_sha256=self.identity.get("usb_serial_sha256") if command in DEVICE_ACTIONS else None,
                    authorized=command in WRITE_ACTIONS)
        except Exception as error:
            suffix = "\n\n若旧任务目录拒绝访问，请到“说明与记录”使用“修复旧任务目录权限”；不要删除日志或备份。" if isinstance(error, PermissionError) else ""
            messagebox.showerror("任务未启动", str(error) + suffix)
            return
        self.busy = True
        self.active_job = self.last_job = path.parent
        self.log_offset = 0
        self.log_decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.status.set("正在执行：" + LABELS[command])
        self.task_status.set(str(path.parent))
        self.progress.start(12)
        self.refresh()
        self.append("开始 " + LABELS[command] + "；任务 " + path.parent.name)
        def worker():
            try:
                result, code = execute_job(path, digest, command in DEVICE_ACTIONS | HOST_ACTIONS)
            except BaseException as error:
                result, code = failure_result("任务执行器异常：" + str(error), command=command), 1
                result["details"]["task_state_unknown"] = command in DEVICE_ACTIONS | HOST_ACTIONS
            self.completed.put((command, result, code))
        threading.Thread(target=worker, name="A7CR-job", daemon=False).start()

    def poll(self):
        if self.active_job:
            try:
                with (self.active_job / "engine.log").open("rb") as stream:
                    stream.seek(self.log_offset)
                    chunk = stream.read(65536)
                self.log_offset += len(chunk)
                if chunk:
                    self.append(self.log_decoder.decode(chunk))
            except OSError:
                pass  # The helper may still be awaiting UAC or opening its log.
        if self.uncertain_command and self.active_job and (self.active_job / "exit-code.txt").is_file():
            result, code = read_result(self.active_job)
            self.completed.put((self.uncertain_command, result, code))
            self.uncertain_command = None
        try:
            while True:
                command, result, code = self.completed.get_nowait()
                unknown = bool((result.get("details") or {}).get("task_state_unknown"))
                self.busy = unknown
                if unknown:
                    self.uncertain_command = command
                else:
                    self.active_job = None
                    self.progress.stop()
                self.status.set(("完成：" if result.get("ok") and code == 0 else "未通过：") + result.get("message", "请查看任务记录。"))
                self.append(json.dumps(result, ensure_ascii=False, indent=2))
                details = result.get("details") or {}
                if command == "selfcheck":
                    self.checked = result.get("ok") is True and code == 0
                elif command == "identify":
                    self.identity = details.get("identity") if result.get("ok") and details.get("camera_present") else None
                    self.device_status.set(result.get("message", "识别未通过。"))
                elif command == "inspect-dat":
                    self.firmware = details if result.get("ok") and code == 0 else None
                    self.firmware_status.set(result.get("message", "固件校验未通过。"))
                elif command in DEVICE_ACTIONS:
                    self.identity = None
                    self.device_status.set("本次设备任务结束；请按结果完成断电/重连并重新识别，再进行下一项任务。")
                    self.power_confirmed.set(False)
                    if command == "prepare-driver" and result.get("ok"):
                        self.status.set("服务模式已准备：按说明为 054C:0336 绑定 WinUSB，然后完全断电、回到大容量存储并重新识别。")
                elif command in HOST_ACTIONS:
                    self.identity = None
                    self.power_confirmed.set(False)
                    if result.get("ok") and code == 0:
                        self.append("原记录可在任务目录查看；后续操作须重新识别相机，并创建全新任务。")
                self.refresh()
        except queue.Empty:
            pass
        self.root.after(300, self.poll)

    def recover_notice(self):
        try:
            if not self.jobs.is_dir():
                return
            candidates = sorted((p for p in self.jobs.iterdir() if p.is_dir() and not p.is_symlink()), key=lambda p: p.stat().st_mtime, reverse=True)
            if candidates:
                self.last_job = candidates[0]
                self.append("发现已有任务记录：" + str(self.last_job) + "。不会自动重放任务。")
                if not (self.last_job / "exit-code.txt").is_file():
                    self.status.set("最近任务缺少完整结束记录。请先检查任务窗口、日志和相机状态；不会自动重试。")
        except OSError as error:
            self.append("读取旧任务目录失败：" + str(error))
            self.status.set("旧任务目录无法读取。请到“说明与记录”使用“修复旧任务目录权限”；原日志与备份保持原样。")

    def open_jobs(self):
        try:
            self.jobs.mkdir(parents=True, exist_ok=True)
            open_local(self.jobs)
        except OSError as error:
            messagebox.showerror("任务目录无法打开", str(error) + "\n请使用“修复旧任务目录权限”，不要删除原日志和备份。")

    def show_last_result(self):
        if self.last_job is None:
            messagebox.showinfo("任务记录", "还没有任务。")
            return
        result, code = read_result(self.last_job)
        self.append("最近任务（只读取、不重放），退出码 " + str(code) + "\n" + json.dumps(result, ensure_ascii=False, indent=2))
        self.task_status.set(str(self.last_job))

    def open_manual(self):
        manual = app_directory() / "docs" / "WINDOWS.zh-CN.txt"
        if not manual.is_file():
            manual = manual.with_suffix(".md")
        if manual.is_file():
            if os.name == "nt":
                notepad = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "notepad.exe"
                subprocess.Popen([str(notepad), str(manual)], stdin=subprocess.DEVNULL, shell=False)
            else:
                open_local(manual)
        else:
            webbrowser.open("https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/WINDOWS.zh-CN.md")

    def close(self):
        if self.busy:
            messagebox.showinfo("任务仍在运行", "请保留应用、任务窗口和相机连接，等待当前任务结束。应用不会强制终止设备操作。")
            return
        self.root.destroy()

    def smoke_report(self) -> dict:
        original = (self.root.winfo_width(), self.root.winfo_height())
        layout = []
        for name, size in (("default", original), ("minimum", self.root.minsize())):
            self.root.geometry(f"{size[0]}x{size[1]}")
            self.root.update()
            reachable = []
            def controls(widget):
                for child in widget.winfo_children():
                    if isinstance(child, (ttk.Button, ttk.Checkbutton, ttk.Entry)):
                        yield child
                    yield from controls(child)
            for page in self.pages:
                self.tabs.select(page)
                self.root.update()
                for widget in controls(page.content):
                    page.show_widget(widget)
                    self.root.update_idletasks()
                    reachable.append({"widget": str(widget), "reachable": bool(page.widget_visible(widget))})
            self.tabs.select(self.pages[0])
            self.root.update()
            self.pages[0].show_widget(self.power_check)
            self.root.update_idletasks()
            def on_main(widget):
                return bool(widget.winfo_ismapped() and widget.winfo_rooty() >= self.root.winfo_rooty()
                            and widget.winfo_rooty() + widget.winfo_height() <= self.root.winfo_rooty() + self.root.winfo_height())
            layout.append({"size": name, "width": self.root.winfo_width(), "height": self.root.winfo_height(),
                           "all_controls_reachable": all(item["reachable"] for item in reachable),
                           "control_count": len(reachable), "unreachable": [item for item in reachable if not item["reachable"]],
                           "power_confirmation_reachable": bool(self.pages[0].widget_visible(self.power_check)),
                           "status_visible": on_main(self.status_label), "progress_visible": on_main(self.progress),
                           "log_button_visible": on_main(self.log_button)})
        self.root.geometry(f"{original[0]}x{original[1]}")
        self.root.update()
        self.pages[0].canvas.yview_moveto(0)
        self.show_log()
        self.root.update()
        log_accessible = bool(self.log.winfo_viewable())
        self.log_window.withdraw()
        layout_ok = all(all(row[key] for key in ("all_controls_reachable", "power_confirmation_reachable", "status_visible", "progress_visible", "log_button_visible")) for row in layout)
        return {"ok": layout_ok and log_accessible, "schema": "a7cr-studio/windows-ui-smoke/1", "version": VERSION,
                "tabs": [self.tabs.tab(tab, "text") for tab in self.tabs.tabs()],
                "actions": {key: {"label": LABELS[key], "enabled": button.instate(["!disabled"])} for key, button in self.actions.items()},
                "device_buttons_disabled_without_camera": all(self.actions[key].instate(["disabled"]) for key in DEVICE_ACTIONS),
                "camera_io": False, "privilege_requested": False, "automatic_device_identification": False,
                "window_width": self.root.winfo_width(), "window_height": self.root.winfo_height(),
                "dpi": self.root.winfo_fpixels("1i"), "scrollable_page_count": len(self.pages),
                "layout": layout, "log_accessible": log_accessible}


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="A7CR Firmware Studio Windows desktop")
    parser.add_argument("--smoke-test", action="store_true")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    studio = Studio(root, smoke=args.smoke_test)
    if args.smoke_test:
        root.update_idletasks()
        root.update()
        report = studio.smoke_report()
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if sys.stdout is not None:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        root.destroy()
        return 0 if report["ok"] and report["device_buttons_disabled_without_camera"] else 1
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
