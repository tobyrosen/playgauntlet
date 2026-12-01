# Restrict Grading Request Origins

Date: 2026-12-01
Status: accepted

## Context

The optional grading endpoint receives a bearer credential. A redirect can send the request to an origin outside the configured endpoint.

## Decision

Require HTTP or HTTPS for the endpoint and redirect targets. Compare the scheme, hostname, and effective port of each redirect. Forward the bearer credential only on same-origin redirects.

## Consequences

Cross-origin redirects can continue without credentials. If the destination requires authorization or a URL is rejected, grading falls back to the existing heuristic.

## Follow-up

None.
