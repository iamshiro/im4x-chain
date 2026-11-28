"""Configure RX VST3 paths from the terminal."""

from __future__ import annotations

import os
import string
import sys
from pathlib import Path

from im4x_chain import config, rx_plugins


def _directory(value: str) -> Path:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    path = Path(value).expanduser().absolute()
    if not value or not path.is_dir():
        raise ValueError(f"Папка VST3 не найдена: {value!r}")
    return path


def _drive_roots() -> list[Path]:
    if os.name != "nt":
        return [Path("/")]
    if hasattr(os, "listdrives"):
        return [Path(drive) for drive in os.listdrives()]
    # os.listdrives() was added in Python 3.12; Python 3.11 is still supported.
    return [drive for letter in string.ascii_uppercase if (drive := Path(f"{letter}:/")).is_dir()]


def _browse_directory(start_at: Path, *, plugin: str | None = None) -> Path | None:
    current = start_at
    page = 0
    page_size = 12
    module_names = {name.casefold() for name in rx_plugins.BUILTIN_PLUGINS}
    while True:
        print(f"\n{current if current is not None else 'Диски'}")
        readable = True
        matching_file = None
        try:
            if current is None:
                folders = _drive_roots()
            else:
                children = list(current.iterdir())
                folders = sorted((p for p in children if p.suffix.lower() != ".vst3" and p.is_dir()),
                                 key=lambda p: p.name.casefold())
                if plugin is None:
                    modules = sorted(p.stem for p in children if p.name.casefold() in module_names)
                    if modules:
                        print("В этой папке: " + ", ".join(modules))
                else:
                    matching_file = next((p for p in children if p.name.casefold() == plugin.casefold()
                                          and (p.is_file() or p.is_dir())), None)
                    if matching_file is None:
                        print(f"В этой папке нет файла {plugin}")
        except OSError as exc:
            print(f"Не удалось открыть папку: {exc}", file=sys.stderr)
            folders = []
            readable = False

        page = min(page, max(0, (len(folders) - 1) // page_size))
        start = page * page_size
        entries = folders[start:start + page_size]
        for number, folder in enumerate(entries, 1):
            print(f"  {number:2}. {folder if current is None else folder.name}")
        if readable and not folders:
            print("  (вложенных папок нет)")
        if len(folders) > page_size:
            print(f"Папки {start + 1}–{start + len(entries)} из {len(folders)}. n — дальше, p — назад.")
        if matching_file is not None:
            print(f"   0. Выбрать {matching_file.name}")
        elif current is not None and readable and plugin is None:
            print("   0. Добавить эту папку VST3")
        answer = input("Номер — выбрать | u — вверх | d — диски | q — назад: ").strip().lower()
        if answer == "q":
            return None
        if answer == "0" and matching_file is not None:
            return matching_file
        if answer == "0" and current is not None and readable and plugin is None:
            return current
        if answer == "d":
            current, page = None, 0
        elif answer == "u" and current is not None:
            current, page = (current.parent if current.parent != current else None), 0
        elif answer == "n" and start + page_size < len(folders):
            page += 1
        elif answer == "p" and page:
            page -= 1
        elif answer.isdecimal() and 1 <= int(answer) <= len(entries):
            current, page = entries[int(answer) - 1], 0
        else:
            print("Введите номер из списка или команду навигации.", file=sys.stderr)


def _show_modules(dirs: list[str], *, probe: bool, files: list[str]) -> bool:
    if probe:
        print("\nПроверяем загрузку модулей RX 12…", flush=True)
    results = rx_plugins.diagnose_rx_plugins(dirs, probe=probe, vst3_files=files)
    manual = {Path(file).stem.casefold(): file for file in files}
    print("\nВстроенные модули RX 12")
    for module in reversed(results):
        status = {"not_found": "Не найден", "found": "Найден", "loaded": "Загружен"}[module["status"]]
        if module["status"] == "found" and module["error"]:
            status = "Ошибка загрузки"
        picked = manual.get(module["name"].casefold())
        print(f"  {module['name']}: {status}" + (" (ручной выбор)" if picked else ""))
        if module["path"] or picked:
            print(f"    {module['path'] or picked}")
            if module["error"] and module["path"]:
                print(f"    {module['error']}")
    expected = "loaded" if probe else "found"
    return all(module["status"] == expected for module in results)


def _choose_plugin(dirs: list[str], manual: dict[str, str], start_at: Path) -> Path | None:
    modules = tuple(reversed(rx_plugins.BUILTIN_PLUGINS))
    print("\nКакой плагин настроить?")
    for index, filename in enumerate(modules, 1):
        selected = manual.get(filename.casefold(), "автоматический поиск")
        print(f"  {index}. {Path(filename).stem} — {selected}")
    number = input("Номер модуля | Enter — назад: ").strip()
    if not number:
        return None
    if not number.isdecimal() or not 1 <= int(number) <= len(modules):
        print("Введите номер нужного модуля.", file=sys.stderr)
        return None

    filename = modules[int(number) - 1]
    options = rx_plugins.builtin_plugin_candidates(filename, dirs)
    print(f"\nВыбери файл {filename}")
    for index, path in enumerate(options, 1):
        print(f"  {index}. {path}")
    print("  0. Автоматический поиск")
    print("  b. Найти файл в другой папке")
    answer = input("Номер файла | b — открыть список папок | Enter — назад: ").strip().lower()
    if not answer:
        return None
    if answer == "0":
        manual.pop(filename.casefold(), None)
        print(f"{Path(filename).stem}: автоматический поиск")
        return None
    if answer == "b":
        path = _browse_directory(start_at, plugin=filename)
    elif answer.isdecimal() and 1 <= int(answer) <= len(options):
        path = options[int(answer) - 1]
    else:
        print("Введите номер файла из списка.", file=sys.stderr)
        return None
    if path is not None:
        manual[filename.casefold()] = str(path)
        print(f"Выбран файл: {path}")
    return path


def _configure(saved: list[str], files: list[str]) -> tuple[list[str], list[str]] | None:
    selected = saved.copy()
    manual = {Path(file).name.casefold(): file for file in files}
    start_at = Path.cwd()
    ready = _show_modules(selected, probe=False, files=files)
    if ready:
        print("\nВсе три модуля найдены. Нажмите Enter или выберите другой файл через пункт 1.")
    else:
        print("\nВыберите файл нужного модуля через пункт 1 или добавьте папку через пункт 2.")
    while True:
        if selected:
            print("\nДополнительные папки VST3")
            for number, folder in enumerate(selected, 1):
                print(f"  {number}. {folder}")
        print("\n  1. Выбрать файл плагина")
        print("  2. Добавить папку VST3")
        print("  3. Проверить загрузку модулей")
        if selected:
            print("  4. Убрать папку из списка")
        answer = input("Номер пункта | Enter — сохранить и выйти | q — отменить: ").strip().lower()
        if not answer:
            return selected, list(manual.values())
        if answer == "q":
            return None
        if answer == "1":
            path = _choose_plugin(selected, manual, start_at)
            if path is not None:
                start_at = path.parent
            _show_modules(selected, probe=False, files=list(manual.values()))
        elif answer == "2":
            folder = _browse_directory(start_at)
            if folder is not None:
                start_at = folder.parent
                if folder in map(Path, selected):
                    print("Эта папка уже в списке.")
                else:
                    selected.append(str(folder))
                    print(f"\nДобавлена папка: {folder}")
                    _show_modules(selected, probe=False, files=list(manual.values()))
        elif answer == "3":
            _show_modules(selected, probe=True, files=list(manual.values()))
        elif answer == "4" and selected:
            number = input("Номер папки из списка или Enter — назад: ").strip()
            if number.isdecimal() and 1 <= int(number) <= len(selected):
                print(f"\nУбрана папка: {selected.pop(int(number) - 1)}")
                _show_modules(selected, probe=False, files=list(manual.values()))
            elif number:
                print("Такого номера папки нет.", file=sys.stderr)
        else:
            print("Введите номер пункта меню.", file=sys.stderr)


def run(config_file: str | None, dirs: list[str] | None, *, clear: bool, probe: bool) -> int:
    path = config.config_path(config_file)
    interactive = dirs is None and not clear and not probe and sys.stdin.isatty()
    try:
        settings, _ = config.load(path) if path.exists() else ({}, None)
        saved = settings.get("rx", {}).get("vst3_dirs", [])
        files = settings.get("rx", {}).get("vst3_files", [])
        replacement = [] if clear else None
        picked = None
        if dirs is not None:
            replacement = [str(_directory(folder)) for folder in dirs]
        elif interactive:
            changes = _configure(saved, files)
            if changes is not None:
                selected, chosen = changes
                replacement = selected if selected != saved else None
                picked = chosen if chosen != files else None
        if replacement is not None or picked is not None:
            if replacement is not None:
                saved = list(dict.fromkeys(replacement))
            config.save_rx_paths(path, dirs=saved if replacement is not None else None, files=picked)
            print(f"Настройки RX сохранены в {path}")
        if interactive:
            return 0
        print("Порядок поиска VST3:")
        for folder in rx_plugins.vst3_search_dirs(saved):
            print(f"  {folder}")
        ready = _show_modules(saved, probe=probe, files=files)
        return int(probe and not ready)
    except OSError as exc:
        raise ValueError(f"Не удалось прочитать или сохранить настройки RX: {exc}") from exc
    except EOFError:
        return 0
    except KeyboardInterrupt:
        print("\nНастройка RX прервана.", file=sys.stderr)
        return 130
