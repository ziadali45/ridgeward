"""Exact-cent dining money: tax, shares, and the tab block.

Split from ``dining_common``: basis-point tax rounded half
up, bill splitting with remainder cents first, and the tab
money block every view and report shares live here, while
set cleaning, list parameters, and coded creation stay
there. ``dining_common`` re-exports these names.
"""

from __future__ import annotations

from ridgeward import snowmaking_common

ratio_round = snowmaking_common.ratio_round


def tax_cents(taxable_cents: int, tax_bps: int) -> int:
    """Tax on an exact-cent amount at basis points, rounded half up.

    875 bps on 3,333 cents is 291.6375 cents of tax, charged as 292:
    the guest and the house each see the same whole-cent figure, and
    the tab total is taxable plus this tax plus tip, to the cent.
    """
    if taxable_cents <= 0 or tax_bps <= 0:
        return 0
    return ratio_round(taxable_cents * tax_bps, 10_000)

def split_shares(total_cents: int, ways: int) -> list[int]:
    """Split a total into exact-cent shares, remainder cents first.

    10,001 cents three ways is 3,334 + 3,334 + 3,333: the two
    remainder cents land one each on the first shares instead of
    vanishing into a rounded per-person figure, so the shares always
    sum back to the tab total exactly.
    """
    base, remainder = divmod(total_cents, ways)
    return [base + 1 if index < remainder else base for index in range(ways)]

def tab_money(
    subtotal_cents: int, comp_cents: int, tax_bps: int, tip_cents: int, paid_cents: int
) -> dict[str, int]:
    """The exact-cent money block every tab view and report shares.

    Taxable is subtotal less comps, tax rounds half up at the tab's
    basis-point rate, and the total adds tip after tax. Balance and
    change are the two sides of paid-versus-total, never both
    non-zero, so a settled tab's change and an open tab's balance
    read off the same figures the guest was quoted.
    """
    taxable = subtotal_cents - comp_cents
    tax = tax_cents(taxable, tax_bps)
    total = taxable + tax + tip_cents
    return {
        "taxable_cents": taxable,
        "tax_cents": tax,
        "total_cents": total,
        "balance_cents": max(0, total - paid_cents),
        "change_cents": max(0, paid_cents - total),
    }
