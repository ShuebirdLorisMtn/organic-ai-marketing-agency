from dataclasses import dataclass
from math import ceil
from typing import Dict


@dataclass
class FinancialInputs:
    selling_price: float
    unit_cost: float
    variable_marketing_cost: float = 0.0
    fixed_campaign_cost: float = 0.0
    expected_units: int = 0
    actual_units_sold: int = 0


def calculate_unit_and_campaign_economics(inp: FinancialInputs) -> Dict[str, object]:
    """Deterministic Python financial math. Never uses AI arithmetic."""
    price = max(0.0, float(inp.selling_price))
    cogs = max(0.0, float(inp.unit_cost))
    var_mkt = max(0.0, float(inp.variable_marketing_cost))
    fixed_cost = max(0.0, float(inp.fixed_campaign_cost))
    expected_units = max(0, int(inp.expected_units))
    actual_units = max(0, int(inp.actual_units_sold))

    gross_profit_per_unit = round(price - cogs, 2)
    gross_margin_pct = round((gross_profit_per_unit / price) * 100, 2) if price > 0 else 0.0

    contribution_margin_per_unit = round(price - cogs - var_mkt, 2)
    contribution_margin_ratio = round((contribution_margin_per_unit / price) * 100, 2) if price > 0 else 0.0

    if contribution_margin_per_unit > 0:
        break_even_units = ceil(fixed_cost / contribution_margin_per_unit) if fixed_cost > 0 else 0
        break_even_revenue = round(break_even_units * price, 2)
    else:
        break_even_units = None
        break_even_revenue = None

    projected_revenue = round(expected_units * price, 2)
    projected_net_profit = round((expected_units * contribution_margin_per_unit) - fixed_cost, 2)

    actual_revenue = round(actual_units * price, 2)
    actual_total_marketing_cost = round(fixed_cost + (actual_units * var_mkt), 2)
    actual_net_profit = round((actual_units * contribution_margin_per_unit) - fixed_cost, 2)

    if actual_total_marketing_cost > 0:
        roi_pct = round((actual_net_profit / actual_total_marketing_cost) * 100, 2)
        roas = round(actual_revenue / actual_total_marketing_cost, 2)
    else:
        roi_pct = None
        roas = None

    cac = round(actual_total_marketing_cost / actual_units, 2) if actual_units > 0 else None

    if contribution_margin_per_unit <= 0:
        viability = "inefficient_negative_unit_margin"
    elif gross_margin_pct < 20.0:
        viability = "low_margin_caution"
    elif actual_units > 0 and actual_net_profit < 0:
        viability = "below_break_even"
    else:
        viability = "viable_organic_economics"

    return {
        "selling_price": round(price, 2),
        "unit_cost": round(cogs, 2),
        "variable_marketing_cost": round(var_mkt, 2),
        "fixed_campaign_cost": round(fixed_cost, 2),
        "gross_profit_per_unit": gross_profit_per_unit,
        "gross_margin_pct": gross_margin_pct,
        "contribution_margin_per_unit": contribution_margin_per_unit,
        "contribution_margin_ratio_pct": contribution_margin_ratio,
        "break_even_units": break_even_units,
        "break_even_revenue": break_even_revenue,
        "projected_units": expected_units,
        "projected_revenue": projected_revenue,
        "projected_net_profit": projected_net_profit,
        "actual_units_sold": actual_units,
        "actual_revenue": actual_revenue,
        "actual_total_marketing_cost": actual_total_marketing_cost,
        "actual_net_profit": actual_net_profit,
        "roi_pct": roi_pct,
        "roas": roas,
        "customer_acquisition_cost": cac,
        "viability_status": viability,
    }
