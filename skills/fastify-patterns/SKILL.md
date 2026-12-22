---
name: fastify-patterns
description: "Fastify server patterns from the owner's apps: schema-first routes, what Ajv silently changes, auth and tenant hooks, one error handler, rate limits, route tests with inject(). Use when adding or changing a Fastify route, schema, plugin, hook or the app factory."
---
# Fastify patterns

The repository's own `CLAUDE.md`, `CODEX.md` and `server_docs/` win over anything here. In the owner's main app: routes register through
`typedGet/typedPost/...` from `server/src/utils/typed-routes`, the layering is
`*.routes.ts -> *.schema.ts -> *.controller.ts -> service -> model`, Ajv is set up in `server/src/app.ts`, errors are
`AppError(message, statusCode, code)` from `server/src/utils/errors.ts`, and the central handler returns the flat
`{ success:false, message, code }`.

## Traps

- **Unknown keys are removed, not rejected.** Fastify's default Ajv options are `coerceTypes: 'array'`, `useDefaults: true`,
  `removeAdditional: true`, `allErrors: false`. With `additionalProperties: false` an unknown body or query key silently disappears.
  Where the API contract says "reject unknown keys", the app factory needs `removeAdditional: false`. Look at the repository's
  Ajv options before you assume either.
- **A field missing from the response schema disappears from the response.** fast-json-stringify only writes declared properties.
- Query and path strings are coerced to the declared type (`"10"` becomes `10`): declare numbers and booleans as such.
- An async hook that answers must `return reply` after `reply.send(...)`, otherwise the route handler still runs. In a handler
  either `return` the payload or `send` it, not both.
- `requestTimeout` defaults to 0, so a slow body can hold a connection for ever. Set it, for example 120 s, unless the proxy in
  front already limits it. `allErrors: true` opens a denial-of-service hole.
- Fastify 5 gets security patches often: stay on the newest 5.x and let `npm audit` say which.

## Routes

- Every route declares `params`, `querystring`, `body` where it has them, and `response` for the success codes.
- Use the repository's typed route helper instead of raw `fastify.get`, so types flow from the schema to the handler.
- Handlers stay thin: schema, controller, service, reply. No database calls in routes.

## Auth, tenancy, hooks

- Authentication runs in an `onRequest` or `preHandler` hook, per route or per encapsulated plugin. A route without the hook is
  public: say so in the review if that is not intended.
- **Login, reset and one-time codes count the try before they check the password,** per account and in storage all servers share, in one
  atomic step. A limit per IP alone lets many addresses guess one account, and counting afterwards lets twenty parallel requests through.
- **A webhook signature is computed over the raw bytes,** so keep them (`fastify-raw-body`, or a content type parser with
  `parseAs: 'buffer'`), and compare with `crypto.timingSafeEqual`. The parsed and re-serialised body gives another signature.
- Tenant scope comes from the verified token (`req.user`), never from a query param or body field. Pass it explicitly into services.
- Decorate the request in a plugin (`fastify.decorateRequest`); use `fastify-plugin` only when the decoration must escape
  encapsulation.

## Errors, limits, payloads

- Services and controllers throw the repository's typed error, never a raw `Error` or an ad hoc reply.
- One `setErrorHandler` maps the typed error to its status and envelope, `error.validation` to 400, everything else to 500 with a
  generic message. The full error goes to the server log, never to the client.
- Public and auth endpoints get `@fastify/rate-limit`; the key is the user id when authenticated, the IP otherwise. Behind one proxy
  set `trustProxy: 1`, not `true`: `true` lets a client choose its own IP.
- Set `bodyLimit` for upload routes and stream large files.

## Tests without a server

Build the app with the repository's factory and call `app.inject({ method, url, headers, payload })` in vitest; no `listen()`.
Cover: schema rejection (400), missing auth (401), another company's id (404 or 403), and the success shape against the response
schema. Close the app in `afterAll`.
