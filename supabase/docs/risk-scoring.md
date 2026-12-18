# Risk Scoring Guide

## Score bands
Risk scores run from 0 to 100. 0 to 59 is low risk and approves automatically. 60 to 85 is medium risk and is held for manual review. 86 to 100 is high risk and is declined automatically.

## Score inputs
The score combines transaction amount relative to customer history, device and location novelty, merchant category risk, velocity of recent purchases, and mismatch between billing and shipping addresses.

## Using the score in decisions
The score is a signal, not a verdict. When reviewing a held transaction, compare the amount and merchant against the customer's past activity before recommending release.
