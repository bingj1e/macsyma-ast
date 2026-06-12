"""Univariate polynomial utilities over Fraction coefficients."""

from __future__ import annotations

from fractions import Fraction
from typing import Dict, List, Sequence, Tuple


Poly = Dict[int, Fraction]


def poly_normalize(p: Poly) -> Poly:
    out: Poly = {}
    for deg, coeff in p.items():
        if coeff != 0:
            out[int(deg)] = coeff
    return out


def poly_degree(p: Poly) -> int:
    q = poly_normalize(p)
    if not q:
        return -1
    return max(q.keys())


def poly_lead_coeff(p: Poly) -> Fraction:
    q = poly_normalize(p)
    if not q:
        return Fraction(0)
    return q[poly_degree(q)]


def poly_add(a: Poly, b: Poly) -> Poly:
    out: Poly = dict(poly_normalize(a))
    for deg, coeff in poly_normalize(b).items():
        out[deg] = out.get(deg, Fraction(0)) + coeff
        if out[deg] == 0:
            out.pop(deg, None)
    return poly_normalize(out)


def poly_sub(a: Poly, b: Poly) -> Poly:
    out: Poly = dict(poly_normalize(a))
    for deg, coeff in poly_normalize(b).items():
        out[deg] = out.get(deg, Fraction(0)) - coeff
        if out[deg] == 0:
            out.pop(deg, None)
    return poly_normalize(out)


def poly_scale(p: Poly, c: Fraction) -> Poly:
    if c == 0:
        return {}
    return poly_normalize({deg: coeff * c for deg, coeff in poly_normalize(p).items()})


def poly_mul(a: Poly, b: Poly) -> Poly:
    pa = poly_normalize(a)
    pb = poly_normalize(b)
    if not pa or not pb:
        return {}
    out: Poly = {}
    for da, ca in pa.items():
        for db, cb in pb.items():
            deg = da + db
            out[deg] = out.get(deg, Fraction(0)) + ca * cb
            if out[deg] == 0:
                out.pop(deg, None)
    return poly_normalize(out)


def poly_pow(p: Poly, n: int) -> Poly:
    if n < 0:
        raise ValueError("negative polynomial power is unsupported")
    if n == 0:
        return {0: Fraction(1)}
    base = poly_normalize(p)
    out: Poly = {0: Fraction(1)}
    k = n
    while k > 0:
        if k & 1:
            out = poly_mul(out, base)
        base = poly_mul(base, base)
        k >>= 1
    return poly_normalize(out)


def poly_divmod(a: Poly, b: Poly) -> Tuple[Poly, Poly]:
    dividend = poly_normalize(a)
    divisor = poly_normalize(b)
    if not divisor:
        raise ZeroDivisionError("polynomial division by zero")

    q: Poly = {}
    r: Poly = dict(dividend)
    db = poly_degree(divisor)
    lb = poly_lead_coeff(divisor)

    while r and poly_degree(r) >= db:
        dr = poly_degree(r)
        lr = poly_lead_coeff(r)
        k = dr - db
        c = lr / lb
        q[k] = q.get(k, Fraction(0)) + c
        if q[k] == 0:
            q.pop(k, None)
        subtrahend = poly_scale({deg + k: coeff for deg, coeff in divisor.items()}, c)
        r = poly_sub(r, subtrahend)

    return poly_normalize(q), poly_normalize(r)


def poly_monic(p: Poly) -> Poly:
    q = poly_normalize(p)
    if not q:
        return {}
    lead = poly_lead_coeff(q)
    return poly_scale(q, Fraction(1, 1) / lead)


def poly_gcd(a: Poly, b: Poly) -> Poly:
    x = poly_normalize(a)
    y = poly_normalize(b)
    if not x:
        return poly_monic(y)
    if not y:
        return poly_monic(x)

    while y:
        _, r = poly_divmod(x, y)
        x, y = y, r
    return poly_monic(x)


def poly_coeff(p: Poly, degree: int) -> Fraction:
    return poly_normalize(p).get(degree, Fraction(0))


def solve_linear_system(matrix: Sequence[Sequence[Fraction]], vector: Sequence[Fraction]) -> List[Fraction]:
    n = len(matrix)
    if n == 0:
        return []
    if any(len(row) != n for row in matrix):
        raise ValueError("matrix must be square")
    if len(vector) != n:
        raise ValueError("vector length must match matrix size")

    aug = [list(row) + [vector[i]] for i, row in enumerate(matrix)]

    for col in range(n):
        pivot = None
        for row in range(col, n):
            if aug[row][col] != 0:
                pivot = row
                break
        if pivot is None:
            raise ValueError("singular system")
        if pivot != col:
            aug[col], aug[pivot] = aug[pivot], aug[col]

        piv = aug[col][col]
        aug[col] = [v / piv for v in aug[col]]

        for row in range(n):
            if row == col:
                continue
            factor = aug[row][col]
            if factor == 0:
                continue
            aug[row] = [aug[row][j] - factor * aug[col][j] for j in range(n + 1)]

    return [aug[i][n] for i in range(n)]

