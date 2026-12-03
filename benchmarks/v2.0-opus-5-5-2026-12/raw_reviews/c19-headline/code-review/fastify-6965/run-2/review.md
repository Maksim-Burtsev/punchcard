5 findings (1 🟣 Pre-existing, 4 🟡 Nit):

1. 🟣 Pre-existing `lib/four-oh-four.js:85`: This fix only links the hooks that callNotFound actually runs, and callNotFound runs only preHandler. A not-found `preValidation` set through setNotFoundHandler options is still skipped when a route calls reply.callNotFound(). The cause is that reply.js notFound() jumps straight to preHandler (lib/reply.js:1046-1058). Fix: run the 404 context's preValidation in notFound() before preHandler, or document that it is skipped, and add a test for the route-first order.

   Failure scenario: fastify.post('/', (req, reply) => reply.callNotFound()); fastify.setNotFoundHandler({ preValidation: authCheck }, handler) → POST / runs the not-found handler without authCheck, which is the same bypass the advisory describes, through a different hook.

2. 🟡 Nit `lib/four-oh-four.js:85`: Each route's 404 context now uses the live not-found context as its prototype. As a result, lazily created per-context state such as the kReplyCacheSerializeFns WeakMap (reply.js:398) is shared through that prototype whenever the parent creates it first. The old snapshot gave each route its own state. Fix: set kReplyCacheSerializeFns and kRequestCacheValidateFns as own null properties on _404Context, or confirm that sharing is intended.

   Failure scenario: A direct 404 request calls reply.compileSerializationSchema, which creates the WeakMap on the parent context. Later callNotFound replies from every route then read and write that same cache. Under the old snapshot each route kept its own.

3. 🟡 Nit `lib/four-oh-four.js:85`: Object.create(instance[kFourOhFourContext]) turns the not-found context into a V8 prototype object. Every hook and handler lookup on the callNotFound path now walks the prototype chain. This can move the context objects that serve the hot 404 path into prototype or dictionary mode. Fix: benchmark the 404 and callNotFound paths, or copy the hooks into the snapshot in the not-found preReady instead of relying on a prototype.

   Failure scenario: A high-volume 404 or callNotFound workload loses throughput because property access on the shared 404 context is no longer monomorphic.

4. 🟡 Nit `lib/four-oh-four.js:85`: Commit f67337e2 removed the `?? null` guard and says Object.create handles a missing context. That holds for null but not undefined: Object.create(undefined) throws a TypeError. With null, the result has no prototype, so preHandler is undefined, which passes the `!== null` check in reply.notFound and then crashes in preHandlerHookRunner. Fix: assert the context is non-null here, or have notFound treat a missing context as the basic 404.

   Failure scenario: Any path that reaches setContext while kFourOhFourContext is still null or undefined throws a TypeError during preReady (undefined), or crashes when callNotFound is used (null).

5. 🟡 Nit `test/404s.test.js:1286`: The new test covers only preHandler in the route-first order. errorHandler and the other lifecycle hooks set in the not-found preReady now behave differently in that order, and no test checks them. Fix: add a route-first test for a not-found errorHandler and for an array preHandler.

   Failure scenario: A later regression to snapshot semantics for errorHandler (for example, one that copies only preHandler) would pass the test suite unnoticed.
