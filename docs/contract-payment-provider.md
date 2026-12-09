# Lease contracts and payment providers

Plane owns the tenant-scoped lease, its currency, amount, participants, validation, approval, execution and settlement decision. A deployment selects a provider. Provider credentials, customer identifiers, tax records, transfer details and processor error messages stay with that provider.

## Contract states

| Phase | Owner behavior |
| --- | --- |
| Create | Plane records the request, lease ID, tenant, renter and contract window before opening a payment. A retry uses the same lease and payment binding. |
| Validate | Plane validates the host, offer, principal, currency, amount and expiry. The chosen provider must confirm the same tenant, lease, currency, payment ID and amount. |
| Approve and start | A confirmed contract remains `offered` while funding is pending. A committed success can move it to `paid` and `starting`. Host tunnel and start acknowledgments advance it to `active`. |
| Complete | Plane records delivered service and closes the window. The provider applies the settlement to the bound payment. Concurrent closes and retries converge on the first committed result. |
| Cancel or refund | An unfunded offer can be withdrawn or expire. For a funded cancellation Plane records the decision and revokes access. A late capture follows the refund path. A refund retry retains the original payment, amount, and close time. |
| Fail | Plane determines host, renter and network failures from its own records. A provider reports failures originating in its operations. A terminal funding decline can close an unstarted offer. A tax, payout or refund fault leaves delivered service intact. |

Currency is an explicit contract field. USD and USDC lease quotes use integer cents. Where USDC atoms are required, one cent is 10,000 atoms. Usage counts and accounting quantities retain their declared units. A usage count cannot authorize a transfer. AI usage contracts retain their currency and cost fields, including `total_cost_usd`.

## Provider interface

Every provider implements the same Plane-facing operations. HTTP deployments use a configured base URL. Scope each request with `X-Tenant-ID`. User operations use the renter authorization. Internal reads, settlement and notifications use the configured service credential. Preserve the original scope across retries.

| Operation | HTTP contract |
| --- | --- |
| Create lease payment | `POST /api/v1/payments/{currency}/lease-payments` with integer `amount_cents`, scoped lease metadata, and the lease UUID as `Idempotency-Key`. Return the payment UUID as `billing_record_id` and the bound amount. |
| Observe checkout | `GET /api/v1/payments/usd/lease-payments/{billing_record_id}` returns the scoped payment ID, status, amount and currency. A browser return is insufficient to approve funding. |
| Read authoritative payment | `GET /api/v1/payments/internal/leases/{lease_id}/payment` returns tenant, lease, payment ID, amount, currency and status. Capture timing and actor bindings are checked when present or required by the contract. Return 404 for a missing binding and 409 for an ambiguous one. |
| Settle or refund | `POST /api/v1/payments/billing-records/{billing_record_id}/undelivered`. For an infrastructure failure, Plane sends the bounded `failed_at` and a `failure_settlement` object containing `lease_id`, `reserved_cents`, `delivered_cents`, `refund_cents`, and `host_owed_seconds`. Amounts and time are nonnegative integers. The provider checks the tenant, lease, payment and locked amount before applying the decision. Refund plus delivered must equal the reserved amount. Replay returns the prior result. |
| Receive a provider failure | `POST /api/v1/hypermesh/internal/provider-failures` on Plane with `lease_id` and `billing_record_id`. Plane reads the current result back from the configured provider. Its optional `provider_failures` array contains normalized codes: `funding_failed`, `tax_failed`, `payout_failed`, or `refund_failed`. A funding decline also requires payment status `failed`. Plane returns both IDs and the accepted codes in `received`. The provider retries unacknowledged reports. |
| Settle a sandbox crypto credit | `POST /api/v1/payments/usdc/lease-payments/{billing_record_id}/test-credit` requires explicit sandbox support. Unsupported configurations refuse it. |

A provider owns capture, tax, payout execution and resolution of its own failures. Reports contain no processor-specific identifiers. A mismatch or ambiguous response leaves the operation pending for reconciliation. Providers can add optional fields. Earlier implementations can omit failure reports and use their existing settlement protocol during an upgrade.

## Token and crypto hooks

A token-metered lease binds its meter to the contract before counting usage. It settles from recorded token quantities. A host failure does not generate a time-based refund on a token meter. The SDK exposes wallet capability discovery, signed wallet binding, scoped deposit creation and observation. A wallet signature establishes wallet control. Funding is confirmed by an authenticated provider result. The concrete client operations and sandbox capabilities are in [Wallet owner clients](wallet-clients.md).

## Time-based failures

For a host or network failure, Plane records the detection time, bounds it by the contract deadline, and uses the confirmed activation time and reserved duration. A failed lease shorter than 15 minutes receives a full refund. For a duration of at least 15 minutes, a renter who used at most 30% receives a full refund. Above 30%, the delivered charge is the reserved cents multiplied by used whole seconds divided by reserved seconds, rounded down. The unused balance is refunded. Missing activation means zero delivered service. Heartbeat recovery or redelivery cannot move the failure time. A voluntary renter close uses its separate delivered-time rule.
