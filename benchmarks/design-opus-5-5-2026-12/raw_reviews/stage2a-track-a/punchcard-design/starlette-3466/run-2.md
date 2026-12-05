## 🟠 Reshape #1 before merge.

Before this goes to `/punchcard`, move the "which paths can this route match" decision onto the route classes. The Router should stop working it out from the concrete class and the `path` string.

### 🟠 1 · Router re-derives each route's match set from class identity and `path`, outside the route that owns matching

`starlette/routing.py:679` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Dave Thomas & Andy Hunt (*The Pragmatic Programmer*).

Today, which paths a route accepts is decided in one place: the route's own `path_regex` and its `matches()` method (`starlette/routing.py:243`, `:328`, `:395`). This diff adds a second decider. The Router now sorts routes into index groups by checking `isinstance` against three concrete classes. That raises two costs:

- **Every new path-routed class needs a Router edit.** Anything not on the list silently falls into the fallback group, where it is checked on every request.
- **Subclasses of the public route classes get a new restriction.** Before this change they could override `matches()` freely. Now, a subclass that matches more than its declared `path` (case-insensitive matching, alias paths, a custom `path_regex`) is silently never offered requests outside its index bucket.

The Router decides the index group like this, in `starlette/routing.py:678-687`:

```python
for index, route in enumerate(routes):
    if isinstance(route, (Route, WebSocketRoute)):   # ← Router branches on route class
        if route.param_convertors:                    # ← re-reads route internals to pick exact vs prefix
            route_index.add_prefix(index, route.path)
        else:
            route_index.add_exact(index, route.path)
    elif isinstance(route, Mount):
        route_index.add_prefix(index, route.path)
    else:
        route_index.add_fallback(index)
```

`RouteIndex.add_prefix` then reads the path template a second time, alongside `compile_path`/`PARAM_REGEX` (`starlette/routing.py:109`). See `starlette/_route_index.py:23-24`:

```python
segment = path.lstrip("/").partition("/")[0]
if not segment or "{" in segment:   # ← second parse of the path-template syntax
```

The diff admits the cost by adding a usage restriction to the published docs (`docs/routing.md:279-281`): subclasses "must not match paths outside [their] declared `path`". That doc note is the finding, not a defence of it. Starlette is a published package, and the subclasses it binds live outside this repo.

The split also shows at the index boundary. `_candidate_routes` checks what kind of object the index returned so it can take a shortcut (`isinstance(candidates, Sequence) and len(candidates) == len(routes)`, `starlette/routing.py:690`). So the Router has to know how the index stores its candidates.

> 🧭 **Alternative:** Let each route state its own index key. Add a method to `BaseRoute` that by default means "fallback, consider me for every path". `Route`, `WebSocketRoute` and `Mount` override it and return an exact path or a static first segment, taken from their own `compile_path` output (`path_format`/`param_convertors`), not by re-parsing for `"{"`. A subclass that changes how matching works then overrides that one method next to its `matches()`, so the `docs/routing.md` restriction can go. `Host` and custom `BaseRoute` subclasses (for example `CustomRoute` in `tests/middleware/test_opentelemetry.py:304`) keep the fallback default. `RouteIndex` takes the route list, asks each route for its key, and always returns an iterator of routes. Then the Router loop in `app()` contains no `isinstance` checks and no checks on the type of the index's result. First-registered-wins ordering across the exact, prefix and fallback groups must keep working.