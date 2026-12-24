"""Attribute sales changes to order volume and value per delivered order."""

from datetime import date, timedelta

from .metrics import cash, records
from .planning import scope


def sales_change(db, req, report):
    # Select the most recent complete pair when no particular month was requested.
    if len(req.period) == 7:
        current = req.period
    else:
        dates = [
            p["label"][:7]
            for p in report["chart"]["points"]
            if "2017-01" <= p["label"][:7] <= "2018-08"
        ]
        if len(dates) < 2:
            return
        current = dates[-1]
    previous = (date.fromisoformat(current + "-01") - timedelta(days=1)).isoformat()[:7]
    if not "2017-01" <= previous < current <= "2018-08":
        return
    condition, params = scope(req.model_copy(update={"period": ""}))
    sql = f"""SELECT strftime(purchased,'%Y-%m') AS month, count(*) AS orders,
        sum(goods)::DOUBLE AS total
        FROM facts WHERE ({condition}) AND status='delivered' AND goods IS NOT NULL
        AND strftime(purchased,'%Y-%m') IN (?, ?) GROUP BY month ORDER BY month"""
    rows = records(db, sql, [*params, previous, current])
    if len(rows) != 2 or not rows[0]["total"]:
        return
    first, second = rows
    difference = second["total"] - first["total"]
    old_avg = first["total"] / first["orders"]
    volume = (second["orders"] - first["orders"]) * old_avg
    basket = difference - volume
    direction = "fell" if difference < 0 else "rose" if difference > 0 else "were flat"
    report["change"] = {
        "from": previous,
        "to": current,
        "delta": round(difference, 2),
        "volume": round(volume, 2),
        "basket": round(basket, 2),
        "months": rows,
    }
    report["sql"].append(
        sql + "\n-- Comparison parameters " + str([*params, previous, current])
    )
    effect = lambda amount: ("−" if amount < 0 else "+") + cash(abs(amount))
    report["diagnosis"] = (
        f"From {previous} to {current}, delivered sales {direction} "
        f"({difference / first['total']:+.1%}). Delivered orders went from "
        f"{first['orders']:,} to {second['orders']:,}. Holding the earlier basket value fixed, "
        f"volume contributed {effect(volume)} and the change in average basket value contributed {effect(basket)}."
    )
