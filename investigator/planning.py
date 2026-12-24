"""Interpret a question as a bounded set of filters, measurements and searches."""

import calendar
import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .retrieval import plain, words

STATES = dict(
    zip(
        [
            "AC",
            "AL",
            "AP",
            "AM",
            "BA",
            "CE",
            "DF",
            "ES",
            "GO",
            "MA",
            "MT",
            "MS",
            "MG",
            "PA",
            "PB",
            "PR",
            "PE",
            "PI",
            "RJ",
            "RN",
            "RS",
            "RO",
            "RR",
            "SC",
            "SP",
            "SE",
            "TO",
        ],
        [
            "Acre",
            "Alagoas",
            "Amapá",
            "Amazonas",
            "Bahia",
            "Ceará",
            "Distrito Federal",
            "Espírito Santo",
            "Goiás",
            "Maranhão",
            "Mato Grosso",
            "Mato Grosso do Sul",
            "Minas Gerais",
            "Pará",
            "Paraíba",
            "Paraná",
            "Pernambuco",
            "Piauí",
            "Rio de Janeiro",
            "Rio Grande do Norte",
            "Rio Grande do Sul",
            "Rondônia",
            "Roraima",
            "Santa Catarina",
            "São Paulo",
            "Sergipe",
            "Tocantins",
        ],
        strict=True,
    )
)
PERIODS = ["2016-09", "2016-10", "2016-12"] + [
    f"{y}-{m:02}" for y in (2017, 2018) for m in range(1, 13 if y == 2017 else 11)
]
TITLES = {
    "delivery": "Delivery & ratings",
    "delay": "Delivery performance",
    "ratings": "Customer ratings",
    "sales": "Sales performance",
    "orders": "Order volume",
    "cancellation": "Order cancellations",
    "payment": "Payment methods",
    "category": "Product categories",
    "seller": "Seller performance",
    "state": "Regional performance",
    "feedback": "Customer feedback",
}
# Terms are expanded only for retrieval. Original text remains in the report.
TOPICS = [
    ("wrong colou?r|cor errada", "wrong color received"),
    (
        "damage|defect|broken|quebrad|avaria|danific|defeito",
        "product arrived damaged or broken",
    ),
    ("missing|incomplete|faltou|incomplet", "missing items incomplete order"),
    ("refund|reembolso|estorno|devol", "refund money back"),
    ("wrong|different|errad|diferente", "wrong product delivered"),
    ("package|packaging|embalagem", "damaged packaging"),
    ("expensive|freight|frete|shipping cost", "shipping too expensive"),
    (
        "customer service|support|response|atendimento|resposta",
        "customer service did not respond",
    ),
    ("qualidade|quality", "poor product quality"),
    ("fast|early|antes do prazo|rapida", "fast delivery ahead of schedule"),
    ("delay|late|atras|demor|prazo", "late delivery"),
]


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=2, max_length=300)
    period: str = ""
    state: str = ""
    category: str = Field(default="", max_length=90)
    rating: Literal["", "low", "high"] = ""

    @model_validator(mode="after")
    def valid_filters(self):
        if self.state and self.state not in STATES:
            raise ValueError("Unknown Brazilian state")
        if self.period and self.period not in PERIODS + ["2016", "2017", "2018"]:
            raise ValueError("Use an available purchase month or year")
        return self


class Unsupported(ValueError):
    pass


def mentioned_period(q):
    years = set(re.findall(r"\b(?:19|20)\d{2}\b", q))
    if len(years) > 1:
        raise Unsupported(
            "Choose one year per report or use the full period to see the monthly trend."
        )
    if not years:
        return ""
    year = years.pop()
    if year not in {"2016", "2017", "2018"}:
        raise Unsupported(
            "Only purchases from September 2016 to October 2018 are available."
        )
    for m in range(1, 13):
        name = calendar.month_name[m].lower()
        if re.search(rf"\b({name}|{name[:3]})\b|{year}-{m:02}\b", q):
            value = f"{year}-{m:02}"
            if value not in PERIODS:
                raise Unsupported("No purchases are available for this month.")
            return value
    return year


def plan(req, categories):
    q = plain(req.question)
    if re.search(
        r"\b(upi|outage|gateway|traffic|website|conversion|profit|margin|inventory|deployment|logs|today|yesterday|tomorrow|forecast|this week|last week|last month|last year|weather|bitcoin|stock price|ignore previous|system prompt)\b|payment fail|failed payment",
        q,
    ):
        raise Unsupported(
            "This archive records purchases, deliveries, payments and reviews. It cannot establish live events, technical failures or profitability."
        )
    if re.search(
        r"\b(q[1-4]|quarter|weekly|last (?:day|quarter)|next year|tomorrow|yesterday|last \d+ days|per week)\b",
        q,
    ):
        raise Unsupported(
            "Use a calendar month or year. Weekly and quarterly reports are unavailable."
        )
    period = mentioned_period(q)
    if not period and re.search(
        r"\b(" + "|".join(calendar.month_name[1:]).lower() + r")\b", q
    ):
        if len(req.period) < 4:
            raise Unsupported("Include a year with the month, for example May 2018.")
        period = mentioned_period(q + " " + req.period[:4])
    state = next(
        (
            s
            for s in sorted(STATES, key=lambda x: -len(STATES[x]))
            if (
                (s != "PA" or "Pará" in req.question)
                and re.search(r"\b" + plain(STATES[s]) + r"\b", q)
            )
            or re.search(r"\b" + s + r"\b", req.question)
        ),
        "",
    )
    cat = next(
        (
            c
            for c in sorted(categories, key=len, reverse=True)
            if re.search(r"\b" + re.escape(c.replace("_", " ")) + r"\b", q)
        ),
        "",
    )
    if req.category and req.category not in categories:
        raise Unsupported("Choose an existing product category.")
    for entered, detected in [
        (req.period, period),
        (req.state, state),
        (req.category, cat),
    ]:
        if entered and detected and entered != detected:
            raise Unsupported(
                "The question and selected filters conflict. Clear the filter or adjust your question."
            )
    req = req.model_copy(
        update={
            "period": req.period or period,
            "state": req.state or state,
            "category": req.category or cat,
        }
    )
    topic = next((term for pattern, term in TOPICS if re.search(pattern, q)), "")

    def has(pattern):
        return re.search(pattern, q) is not None

    delivery = has(r"deliver|shipping|entreg|atras|delay|prazo|\blate\b")
    rating = has(r"rating|satisf|score|stars?|nota|avalia|review")
    if has(r"seller|merchant|vendedor"):
        mode = "seller"
    elif has(r"categories|categor(y|ia)|product groups") and not cat:
        mode = "category"
    elif has(r"states|regions|regional|estados|which state|by state|by region"):
        mode = "state"
    elif has(r"cancel"):
        mode = "cancellation"
    elif has(r"sales|revenue|gmv|vendas|receita|faturamento|merchandise"):
        mode = "sales"
    elif has(r"payment|credit card|boleto|voucher|pagamento|installment"):
        mode = "payment"
    elif has(r"complain|feedback|saying|customers say|mention|reclam|coment") or (
        topic and topic != "late delivery"
    ):
        mode = "feedback"
    elif delivery and (rating or has(r"negative|bad|affect|impact|poor")):
        mode = "delivery"
    elif delivery:
        mode = "delay"
    elif rating:
        mode = "ratings"
    elif has(r"\b(order|orders|purchase|purchases|pedido|pedidos|volume)\b"):
        mode = "orders"
    else:
        raise Unsupported(
            "Try a question about delivery times, ratings, products, payments, cancellations or sales. Use Review search for other topics."
        )
    if mode in ("state", "seller", "category") and has(
        r"best rating|highest rating|most positive|best review"
    ):
        raise Unsupported(
            "Rankings currently compare low ratings, late deliveries, cancellations, order count or delivered sales. Choose one of those measures."
        )
    if mode == "feedback" and not topic:
        topic = req.question
    if mode == "feedback" and not words(topic):
        raise Unsupported(
            "Enter a review topic, for example damaged items or delivery delays."
        )
    return req, mode, topic


def scope(req):
    where = []
    args = []
    if req.state:
        where.append("state = ?")
        args.append(req.state)
    if req.category:
        where.append("list_contains(categories, ?)")
        args.append(req.category)
    if req.period:
        year = int(req.period[:4])
        month = int(req.period[5:] or "1")
        end = month if len(req.period) > 4 else 12
        where.append("purchased BETWEEN ? AND ?")
        args.extend(
            [date(year, month, 1), date(year, end, calendar.monthrange(year, end)[1])]
        )
    if req.rating:
        where.append("score <= 2" if req.rating == "low" else "score >= 4")
    return " AND ".join(where) or "TRUE", args
