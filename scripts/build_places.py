"""Build data/us_places.csv.gz from the GeoNames US dump (CC BY 4.0).

Usage: python scripts/build_places.py US.txt data/us_places.csv.gz
"""

import csv
import gzip
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common.geo.places import normalize_name


def main(source: Path, target: Path) -> None:
    best: dict[tuple[str, str], tuple[int, int, float, float]] = {}
    # NOSONAR below: both paths are typed by whoever runs this script.
    with source.open(encoding="utf-8") as handle:  # NOSONAR
        for line in handle:
            row = line.rstrip("\n").split("\t")
            feature_class, state = row[6], row[10]
            # Populated places first, then county subdivisions for townships.
            if feature_class == "P":
                rank = 1
            elif feature_class == "A" and row[7] == "ADM3":
                rank = 0
            else:
                continue
            if len(state) != 2:
                continue
            population = int(row[14] or 0)
            for name in {normalize_name(row[1]), normalize_name(row[2])}:
                candidate = (rank, population, float(row[4]), float(row[5]))
                key = (state, name)
                if name and (key not in best or candidate[:2] > best[key][:2]):
                    best[key] = candidate

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    for (state, name), (_, _, latitude, longitude) in sorted(best.items()):
        writer.writerow([state, name, f"{latitude:.4f}", f"{longitude:.4f}"])
    # mtime=0 keeps the output byte-identical between builds.
    target.write_bytes(gzip.compress(buffer.getvalue().encode(), 9, mtime=0))  # NOSONAR
    print(f"{len(best)} places written to {target}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
