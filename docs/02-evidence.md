# Lesson 2 — What can the model actually know?

Start with the [fictional training case](examples/payment-incident.json). Compare Revenue and UPI failure rate at 14:00. Read the second evidence item. Failures rose, but the logs contain no provider error codes. Blaming a particular provider would go beyond the evidence.

## Separate the input from the answer

Open [the sample case](examples/payment-incident.json). The question and evidence are the model input. The hourly series supply the chart. The hand-written report is a reference answer for this exercise. If we sent that answer to the model, we would be testing its ability to copy.

Run this from the RootScope folder.

```sh
uv run python -m investigator.baseline
```

This prints the prompt locally. It makes no network request. The instructions specify the task, the observations supply the facts, and the JSON schema specifies the fields the model should return. A schema is a description of an acceptable data structure.

## Read the baseline module

Open [baseline.py](../investigator/baseline.py). Read the two classes first.

- A **Claim** pairs a sentence with one or more evidence IDs. The frontend uses these IDs for the clickable citations.
- A **Report** holds the verdict, headline, claims and one recommended check. The verdict can be `likely` or `insufficient`.
- **build_prompt** selects only the fields the model can use and adds the output schema.
- **validate_report** uses Pydantic to check the structure, then rejects references to unavailable sources.

## Experiment with missing evidence

Imagine the payment logs were lost. You can see the revenue gap and steady checkout traffic. Can you distinguish a payment outage from a broken checkout button? Both could explain the observations. An honest answer would say the cause is unclear and request payment logs.

Run the focused tests.

```sh
uv run python -m pytest -v backend/tests/test_investigation.py
```

Read the [missing-source test](../backend/tests/test_investigation.py). The slice `[::2]` keeps the first and third records. The original report still cites record 2, so the validator rejects it. The inconclusive report passes.

**One limitation to remember** — a model could cite record 1 for the claim “the gateway went offline.” That ID exists, so the validator would accept it. The ledger only establishes lost revenue. The live system adds a multilingual similarity check. Similarity cannot prove that a claim is true, so readers can inspect every cited review.
