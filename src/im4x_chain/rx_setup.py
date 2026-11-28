"""Windows RX setup window. CLI integration calls run(config_file)."""

from __future__ import annotations

import argparse
import multiprocessing
import os
import tkinter as tk
from multiprocessing.connection import Connection
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from im4x_chain import config, rx_plugins

_MODULES = tuple(Path(name).stem for name in reversed(rx_plugins.BUILTIN_PLUGINS))


def _diagnose(send: Connection, dirs: list[str], probe: bool) -> None:
    with send:
        try:
            send.send((rx_plugins.diagnose_rx_plugins(dirs, probe=probe), None))
        except Exception as exc:
            send.send(([], str(exc)))


class RxSetupWindow:
    def __init__(self, root: tk.Tk, path: Path, dirs: list[str]) -> None:
        self.root = root
        self.path = path
        self.process = None
        self.receiver = None
        self.rows = {}

        root.title("Настройка iZotope RX")
        root.geometry("880x420")
        root.minsize(680, 390)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Escape>", lambda _event: self.close())
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)

        content = ttk.Frame(root, padding=16)
        content.grid(sticky="nsew")
        content.columnconfigure(0, weight=1)
        content.rowconfigure(0, weight=1)

        folders = ttk.LabelFrame(content, text="Дополнительные папки VST3", padding=10)
        folders.grid(sticky="nsew")
        folders.columnconfigure(0, weight=1)
        folders.rowconfigure(0, weight=1)
        self.folders = tk.Listbox(folders, height=4, selectmode=tk.EXTENDED, exportselection=False)
        self.folders.grid(row=0, column=0, rowspan=2, sticky="nsew")
        for directory in dirs:
            self.folders.insert(tk.END, directory)
        vertical = ttk.Scrollbar(folders, command=self.folders.yview)
        vertical.grid(row=0, column=1, rowspan=2, sticky="ns")
        horizontal = ttk.Scrollbar(folders, orient=tk.HORIZONTAL, command=self.folders.xview)
        horizontal.grid(row=2, column=0, sticky="ew")
        self.folders.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)

        self.add_button = ttk.Button(folders, text="Добавить папку…", command=self.add_folder)
        self.add_button.grid(row=0, column=2, padx=(10, 0), sticky="new")
        self.remove_button = ttk.Button(folders, text="Удалить выбранные", command=self.remove_folders)
        self.remove_button.grid(row=1, column=2, padx=(10, 0), sticky="sew")
        self.folders.bind("<<ListboxSelect>>", lambda _event: self._controls())
        self.folders.bind("<Delete>", lambda _event: self.remove_folders())
        self.folders.bind("<Insert>", lambda _event: self.add_folder())

        override = os.environ.get("IZOTOPE_RX_VST3_DIR")
        order = ("Сначала проверяется IZOTOPE_RX_VST3_DIR. Затем папки по списку и стандартные папки VST3."
                 if override else "Папки проверяются сверху вниз, затем проверяются стандартные папки VST3.")
        ttk.Label(content, text=order).grid(sticky="w", pady=(6, 0))
        if override:
            self._read_only(content, tk.StringVar(root, override)).grid(sticky="ew", pady=(2, 0))

        modules = ttk.LabelFrame(content, text="Модули RX 12", padding=10)
        modules.grid(sticky="ew", pady=(12, 0))
        modules.columnconfigure(2, weight=1)
        for col, heading in enumerate(("Модуль", "Результат", "Полный путь")):
            ttk.Label(modules, text=heading).grid(row=0, column=col, sticky="w", padx=(0, 12))
        for row, name in enumerate(_MODULES, start=1):
            path_text = tk.StringVar(root)
            status = tk.StringVar(root, "Ожидает поиска")
            ttk.Label(modules, text=name.removeprefix("RX 12 ")).grid(row=row, column=0, sticky="w", padx=(0, 12))
            ttk.Label(modules, textvariable=status, width=22).grid(row=row, column=1, sticky="w")
            self._read_only(modules, path_text).grid(row=row, column=2, sticky="ew", pady=2)
            self.rows[name] = (path_text, status)

        actions = ttk.Frame(content)
        actions.grid(sticky="ew", pady=(12, 0))
        actions.columnconfigure(0, weight=1)
        self.progress = ttk.Progressbar(actions, mode="indeterminate", length=90)
        self.progress.grid(row=0, column=0, sticky="w")
        self.progress.grid_remove()
        self.probe_button = ttk.Button(actions, text="Проверить загрузку", command=lambda: self.check(probe=True))
        self.probe_button.grid(row=0, column=1, padx=(0, 8))
        self.save_button = ttk.Button(actions, text="Сохранить", command=self.save)
        self.save_button.grid(row=0, column=2, padx=(0, 8))
        ttk.Button(actions, text="Закрыть", command=self.close).grid(row=0, column=3)
        self.message = tk.StringVar(root)
        ttk.Label(content, textvariable=self.message, wraplength=640).grid(sticky="w", pady=(8, 0))
        self._controls()
        self.add_button.focus_set()
        root.after_idle(self.check)

    @staticmethod
    def _read_only(parent, variable):
        return ttk.Entry(parent, textvariable=variable, state="readonly")

    def _controls(self) -> None:
        busy = self.process is not None
        for button in (self.add_button, self.probe_button, self.save_button):
            button.state(["disabled" if busy else "!disabled"])
        self.remove_button.state(["!disabled" if self.folders.curselection() and not busy else "disabled"])

    def add_folder(self) -> None:
        if self.process is not None:
            return
        chosen = filedialog.askdirectory(parent=self.root, title="Выберите папку VST3", mustexist=True)
        if chosen and Path(chosen) not in map(Path, self.folders.get(0, tk.END)):
            self.folders.insert(tk.END, str(Path(chosen)))
            self.check()

    def remove_folders(self) -> None:
        if self.process is not None or not self.folders.curselection():
            return
        for index in reversed(self.folders.curselection()):
            self.folders.delete(index)
        self.check()

    def check(self, probe: bool = False) -> None:
        if self.process is not None:
            return
        ctx = multiprocessing.get_context("spawn")
        receiver, sender = ctx.Pipe(duplex=False)
        process = ctx.Process(target=_diagnose, args=(sender, list(self.folders.get(0, tk.END)), probe), daemon=True)
        try:
            process.start()
        except OSError as exc:
            receiver.close()
            self.message.set(f"Не удалось запустить проверку. {exc}")
            return
        finally:
            sender.close()
        self.process, self.receiver = process, receiver
        self._controls()
        self.progress.grid()
        self.progress.start(15)
        self.message.set("Загрузка модулей RX…" if probe else "Поиск модулей RX…")
        for path, status in self.rows.values():
            path.set("")
            status.set("Проверяется…")
        self.root.after(60, self._poll)

    def _poll(self) -> None:
        if self.receiver.poll():
            try:
                results, error = self.receiver.recv()
            except EOFError:
                results, error = [], "Процесс проверки завершился без результата."
        elif self.process.is_alive():
            self.root.after(60, self._poll)
            return
        else:
            results, error = [], "Процесс проверки завершился без результата."
        self._stop_worker(finished=True)
        self.progress.stop()
        self.progress.grid_remove()
        self._controls()
        if error:
            for _, status in self.rows.values():
                status.set("Проверку прервало")
            self.message.set(error)
            return

        failed = []
        for result in results:
            path, status = self.rows[result["name"]]
            path.set(result["path"] or "")
            label = {"not_found": "Не найден", "found": "Найден", "loaded": "Загружен"}[result["status"]]
            if result["status"] == "found" and result["error"]:
                label = "Ошибка загрузки"
                failed.append(f"{result['name']} — {result['error']}")
            status.set(label)
        self.message.set("\n".join(failed) or "Проверка завершена.")

    def save(self) -> None:
        if self.process is not None:
            return
        try:
            config.save_rx_vst3_dirs(self.path, list(self.folders.get(0, tk.END)))
        except (OSError, ValueError) as exc:
            messagebox.showerror("Не удалось сохранить настройки RX", str(exc), parent=self.root)
        else:
            self.message.set(f"Список папок сохранён в {self.path}")

    def _stop_worker(self, *, finished: bool = False) -> None:
        if self.process is not None:
            self.receiver.close()
            self.process.join(timeout=0.05 if finished else 0)
            if self.process.is_alive():
                self.process.terminate()
                self.process.join()
            self.process.close()
            self.process = self.receiver = None

    def close(self) -> None:
        self._stop_worker()
        self.root.destroy()


def run(config_file: str | os.PathLike[str] | None = None) -> int:
    """Open the RX setup window using the normal config path or an explicit file."""
    path = config.config_path(config_file)
    try:
        settings, _ = config.load(path) if path.exists() else ({}, None)
        root = tk.Tk()
    except (OSError, ValueError, tk.TclError) as exc:
        raise ValueError(f"Не удалось открыть окно настройки RX. {exc}") from exc
    RxSetupWindow(root, path, settings.get("rx", {}).get("vst3_dirs", []))
    root.mainloop()
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Окно настройки iZotope RX")
    parser.add_argument("--config", metavar="PATH", help="путь к config.toml")
    args = parser.parse_args()
    try:
        raise SystemExit(run(args.config))
    except ValueError as exc:
        parser.error(str(exc))
