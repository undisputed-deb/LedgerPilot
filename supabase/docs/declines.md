# Declines Policy

## Decline reasons
A transaction is declined for one of these reasons: high risk score, insufficient funds, blocked merchant category, or invalid card data. The decline reason is stored with the transaction and must be quoted when explaining a decline to a customer.

## High risk declines
Transactions with a risk score of 86 or higher are declined automatically. Typical signals are a card-not-present purchase from a new device and a shipping address that differs from the billing address.

## Customer disputes of declines
A declined transaction is final and cannot be released or refunded. If the customer believes the decline is wrong, they should retry with a verified payment method. Analysts may open a risk review but must not override a decline.
