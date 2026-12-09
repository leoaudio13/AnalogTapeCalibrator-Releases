"""Number display helpers."""


def nz(v: float, dec: int = 2) -> float:
    """`v`, or exactly 0.0 when it rounds to zero at `dec` decimals — so a signed format shows +0.00, never −0.00."""
    try:
        return 0.0 if round(float(v), dec) == 0 else v
    except (TypeError, ValueError):
        return v
