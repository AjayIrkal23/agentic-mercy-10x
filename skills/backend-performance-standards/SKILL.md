---
name: backend-performance-standards
description: "The owner's limits for making server code faster: bounded queries, no repeated database work, index awareness, contracts unchanged. Use when a list, query or endpoint is slow or a model or SQL file changes. For how to measure, see performance-optimization."
paths:
- '**/{repository,repositories}/**'
- '**/*.model.{ts,js}'
- '**/server/**/models/**/*.{ts,js}'
- '**/*.sql'
---
# Backend Performance Standards

## Overview

Use this skill when performance or scale risk is the actual concern, not as a default backend load.

## Focus Areas

- DB query count and efficiency
- repeated work across services or loops
- file-size pressure and decomposition
- index awareness
- safe optimization without contract drift

## Rules

- Avoid repeated DB calls when batching or reuse is possible.
- Avoid large synchronous loops over expensive work.
- Keep controllers thin and hot paths inside focused services/helpers.
- Preserve response shapes, DB fields, and contract keys while optimizing.
- Treat manually maintained backend source files above 250 lines as a structural violation for touched performance surfaces; split hot-path services, helpers, query builders, or mappers before adding more behavior unless the user explicitly scopes that cleanup out.

## Checklist

- Queries are bounded and efficient.
- Repeated work is reduced.
- Controllers stay thin.
- No circular dependency or duplication was introduced during optimization.
