from pathlib import Path

if __name__ == "__main__":
    here = Path(__file__).parent
    if not all((here / f).exists() for f in ("benchmarks.json", "official-reference.json")):
        print("Supply reference metrics and timings before using the carbon comparison.")
    else:
        from standings import main

        main()
