#!/usr/bin/env python3
"""Automatyczne testy programu pi_integrator i generowanie wykresu.

Domyślnie uruchamia N = 100 mln, 1 mld, 3 mld dla liczby wątków 1..50.
Wyniki zapisuje do results/wyniki.csv, wykres do
Dokumentacja/wykresy/czas_wykonania.png, a tabelę LaTeX do
results/tabela_wynikow.tex.
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import shutil
import statistics
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src" / "main.cpp"
DEFAULT_EXECUTABLE = ROOT / "build" / ("pi_integrator.exe" if os.name == "nt" else "pi_integrator")
DEFAULT_SIZES = [100_000_000, 1_000_000_000, 3_000_000_000]


def parse_threads(value: str) -> list[int]:
    """Przyjmuje zapis 1-50 albo listę np. 1,2,4,8."""
    value = value.strip()
    if "-" in value:
        start_text, end_text = value.split("-", maxsplit=1)
        start, end = int(start_text), int(end_text)
        if start <= 0 or end < start:
            raise argparse.ArgumentTypeError("Zakres wątków musi mieć postać np. 1-50.")
        return list(range(start, end + 1))

    try:
        result = sorted({int(item.strip()) for item in value.split(",")})
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Podaj wątki jako zakres 1-50 lub listę 1,2,4.") from exc
    if not result or any(item <= 0 for item in result):
        raise argparse.ArgumentTypeError("Liczba wątków musi być dodatnia.")
    return result


def compile_program(compiler: str, executable: Path) -> None:
    """Kompiluje program przy użyciu kompilatora zgodnego ze składnią GCC."""
    executable.parent.mkdir(parents=True, exist_ok=True)
    command = [
        compiler,
        "-std=c++17",
        "-O3",
        "-DNDEBUG",
        "-Wall",
        "-Wextra",
        "-Wpedantic",
        "-pthread",
        str(SOURCE),
        "-o",
        str(executable),
    ]
    print("Kompilowanie:", " ".join(command))
    subprocess.run(command, cwd=ROOT, check=True)


def parse_program_output(output: str) -> dict[str, str]:
    """Odczytuje pola KEY=VALUE wypisane przez program C++."""
    values: dict[str, str] = {}
    for line in output.splitlines():
        if "=" in line:
            key, value = line.split("=", maxsplit=1)
            values[key.strip()] = value.strip()
    required = {"PI", "ABS_ERROR", "N", "THREADS", "TIME_SECONDS"}
    missing = required.difference(values)
    if missing:
        raise RuntimeError(f"Niepełne wyjście programu; brak pól: {', '.join(sorted(missing))}")
    return values


def write_latex_summary(rows: list[dict[str, str]], destination: Path) -> None:
    """Generuje tabelę z czasem dla 1 wątku, minimum oraz przyspieszeniem."""
    grouped: dict[int, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        if row["status"] == "OK":
            grouped[int(row["N"])].append(row)

    lines = [
        r"\begin{table}[H]",
        r"\centering",
        r"\caption{Podsumowanie pomiarów czasu obliczeń dla poszczególnych rozmiarów danych.}",
        r"\label{tab:wyniki-pomiary}",
        r"\begin{tabular}{r r r r r}",
        r"\hline",
        "Liczba podprzedziałów & 1 wątek [s] & Najlepszy czas [s] & Wątki & Przyspieszenie \\\\",
        r"\hline",
    ]

    for size in sorted(grouped):
        by_threads: dict[int, list[float]] = defaultdict(list)
        for row in grouped[size]:
            by_threads[int(row["THREADS"])].append(float(row["TIME_SECONDS"]))
        medians = {count: statistics.median(times) for count, times in by_threads.items()}
        if not medians:
            continue
        best_threads = min(medians, key=medians.get)
        best_time = medians[best_threads]
        one_thread = medians.get(1)
        one_thread_text = f"{one_thread:.6f}" if one_thread is not None else "--"
        speedup_text = (
            f"{one_thread / best_time:.2f}" + r"\,x"
            if one_thread is not None and best_time > 0 else "--"
        )
        formatted_size = f"{size:,}".replace(",", r"\,")
        row_end = chr(92) * 2
        lines.append(
            f"{formatted_size} & {one_thread_text} & {best_time:.6f} & {best_threads} & {speedup_text} {row_end}"
        )

    lines.extend([r"\hline", r"\end{tabular}", r"\end{table}"])
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text("\n".join(lines) + "\n", encoding="utf-8")


def create_plot(rows: list[dict[str, str]], destination: Path) -> None:
    """Rysuje jedną linię dla każdego rozmiaru N; punkt to mediana pomiarów."""
    try:
        import matplotlib.pyplot as plt
    except ImportError as exc:
        raise RuntimeError(
            "Brak matplotlib. Zainstaluj zależności poleceniem: python -m pip install -r requirements.txt"
        ) from exc

    grouped: dict[tuple[int, int], list[float]] = defaultdict(list)
    for row in rows:
        if row["status"] == "OK":
            grouped[(int(row["N"]), int(row["THREADS"]))].append(float(row["TIME_SECONDS"]))

    sizes = sorted({key[0] for key in grouped})
    if not sizes:
        raise RuntimeError("Brak poprawnych pomiarów — wykres nie może zostać utworzony.")

    figure, axis = plt.subplots(figsize=(10, 6))
    for size in sizes:
        thread_counts = sorted(count for current_size, count in grouped if current_size == size)
        medians = [statistics.median(grouped[(size, count)]) for count in thread_counts]
        label = f"N = {size:,}".replace(",", " ")
        axis.plot(thread_counts, medians, marker="o", markersize=3, label=label)

    axis.set_title("Czas obliczania przybliżenia liczby pi a liczba wątków")
    axis.set_xlabel("Liczba wątków")
    axis.set_ylabel("Czas wykonania [s]")
    axis.set_xticks(sorted({key[1] for key in grouped}))
    axis.grid(True, alpha=0.3)
    axis.legend(title="Liczba podprzedziałów")
    figure.tight_layout()

    destination.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(destination, dpi=180)
    plt.close(figure)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sizes",
        nargs="+",
        type=int,
        default=DEFAULT_SIZES,
        help="Liczby podprzedziałów; domyślnie 100000000 1000000000 3000000000.",
    )
    parser.add_argument(
        "--threads",
        type=parse_threads,
        default=parse_threads("1-50"),
        help="Zakres, np. 1-50, albo lista, np. 1,2,4,8.",
    )
    parser.add_argument("--repeats", type=int, default=1, help="Liczba powtórzeń każdej konfiguracji.")
    parser.add_argument("--compiler", default=os.environ.get("CXX", "g++"), help="Kompilator GCC/MinGW.")
    parser.add_argument("--executable", type=Path, default=DEFAULT_EXECUTABLE, help="Ścieżka do programu.")
    parser.add_argument("--no-build", action="store_true", help="Nie kompiluj programu przed testami.")
    parser.add_argument("--quick", action="store_true", help="Krótki test: N=100k, 500k, 1m oraz 1,2,4 wątki.")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "results", help="Folder na CSV i tabelę LaTeX.")
    parser.add_argument(
        "--plot",
        type=Path,
        default=ROOT / "Dokumentacja" / "wykresy" / "czas_wykonania.png",
        help="Ścieżka do zapisywanego wykresu.",
    )
    args = parser.parse_args()

    if args.quick:
        sizes = [100_000, 500_000, 1_000_000]
        thread_counts = [1, 2, 4]
    else:
        sizes = args.sizes
        thread_counts = args.threads

    if args.repeats <= 0:
        parser.error("--repeats musi być większe od zera.")
    if not sizes or any(size <= 0 for size in sizes):
        parser.error("Wszystkie wartości --sizes muszą być dodatnie.")
    if any(threads <= 0 for threads in thread_counts):
        parser.error("Wszystkie wartości liczby wątków muszą być dodatnie.")

    executable = args.executable if args.executable.is_absolute() else ROOT / args.executable
    if not args.no_build:
        compiler_path = shutil.which(args.compiler)
        if compiler_path is None:
            raise RuntimeError(f"Nie znaleziono kompilatora: {args.compiler}")
        compile_program(compiler_path, executable)
    elif not executable.exists():
        raise RuntimeError(f"Nie znaleziono pliku wykonywalnego: {executable}")

    rows: list[dict[str, str]] = []
    total_runs = len(sizes) * len(thread_counts) * args.repeats
    run_number = 0

    for size in sizes:
        for thread_count in thread_counts:
            if thread_count > size:
                print(f"Pomijam N={size}, wątki={thread_count}: wątków nie może być więcej niż podprzedziałów.")
                continue
            for repeat in range(1, args.repeats + 1):
                run_number += 1
                command = [str(executable), str(size), str(thread_count)]
                print(f"[{run_number}/{total_runs}] N={size}, wątki={thread_count}, powtórzenie={repeat}")
                completed = subprocess.run(
                    command,
                    cwd=ROOT,
                    check=False,
                    capture_output=True,
                    text=True,
                )
                if completed.returncode != 0:
                    print(completed.stderr, file=sys.stderr)
                    raise RuntimeError(f"Program zakończył się kodem {completed.returncode}: {' '.join(command)}")

                values = parse_program_output(completed.stdout)
                rows.append({
                    "N": values["N"],
                    "THREADS": values["THREADS"],
                    "REPEAT": str(repeat),
                    "TIME_SECONDS": values["TIME_SECONDS"],
                    "PI": values["PI"],
                    "ABS_ERROR": values["ABS_ERROR"],
                    "status": "OK",
                })
                print(f"    PI={values['PI']}  czas={values['TIME_SECONDS']} s")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = args.output_dir / "wyniki.csv"
    fieldnames = ["N", "THREADS", "REPEAT", "TIME_SECONDS", "PI", "ABS_ERROR", "status"]
    with csv_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    latex_path = args.output_dir / "tabela_wynikow.tex"
    write_latex_summary(rows, latex_path)
    create_plot(rows, args.plot)

    print("\nZakończono testy.")
    print(f"CSV: {csv_path}")
    print(f"Tabela LaTeX: {latex_path}")
    print(f"Wykres: {args.plot}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        print(f"BŁĄD: {error}", file=sys.stderr)
        raise SystemExit(2)
