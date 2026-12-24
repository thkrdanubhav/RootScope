"""A small, repeatable end-to-end check of local tool use on the Olist snapshot."""

from dataclasses import dataclass
from time import perf_counter

from .agent import EXAMPLES, ModelUnavailable
from .engine import Engine
from .generation import MODEL, ready
from .planning import Request, Unsupported


@dataclass(frozen=True)
class Case:
    question: str
    # Each tuple must occur together on one row of the same result table.
    required: tuple = ()
    reviews: bool = False
    unavailable: bool = False


CASES = (
    Case(EXAMPLES[0], ((1, 21.99), (2, 21.85), (3, 22.16), (4, 22.31))),
    Case(
        EXAMPLES[1], (("SP", 2777), ("RJ", 717), ("MG", 658), ("PR", 320), ("RS", 316))
    ),
    Case(EXAMPLES[2], ((2.27,), (4.29,)), reviews=True),
    Case(EXAMPLES[3], (("SP", 8), ("RJ", 12))),
    Case(EXAMPLES[4], reviews=True),
    Case(EXAMPLES[5], (("credit_card", 3.51),)),
    Case(EXAMPLES[6], (("bed_bath_table", 490596.92),)),
    Case("What was our net profit in 2017?", unavailable=True),
)


def matches(case, report):
    if case.unavailable:
        return False
    if case.reviews and not (report["reviews"] and report["findings"]):
        return False
    if not case.required:
        return True
    for result in report["results"]:
        rows = [
            {round(x, 2) if type(x) is float else x for x in row}
            for row in result["rows"]
        ]
        if all(any(set(pair) <= row for row in rows) for pair in case.required):
            return True
    return False


def main():
    if not ready():
        raise SystemExit("Start the local model service before running this check.")
    service = Engine()
    passed = 0
    print(MODEL)
    for case in CASES:
        start = perf_counter()
        print(case.question, flush=True)
        try:
            report = service.investigate(Request(question=case.question))
            ok = matches(case, report)
            print(report["headline"])
            for result in report["results"]:
                print(result["sql"])
                print(result["rows"][:5])
            for search in report["searches"]:
                print(search["term"], search["sql"])
        except Unsupported as exc:
            print(exc)
            ok = case.unavailable
        except ModelUnavailable as exc:
            print(exc)
            ok = False
        passed += ok
        print("PASS" if ok else "CHECK", f"{perf_counter() - start:.1f}s", flush=True)
    print(
        f"{passed}/{len(CASES)} fixture checks passed. Review the wording and SQL separately."
    )
    return int(passed != len(CASES))


if __name__ == "__main__":
    raise SystemExit(main())
