Both cards are drafted from code I've read, so I'm writing up the review now.

## 🟠 Reshape #1 before merge.

Before merging, change how the index decides which routes it can skip. Right now it uses the concrete route type and the declared `path` string, not the `matches()` method that subclasses already override. The index structure itself can stay.

The PR adds a lookup index in front of `Router.app`. The router works out each route's index group from `isinstance` checks plus `route.path` and `route.param_convertors`. `RouteIndex` then parses path syntax a second time to choose a prefix segment. The first card is the blocking one. The second is non-blocking design debt.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Router skips routes based on declared `path`, overriding the `matches()` contract that subclasses rely on | `starlette/routing.py:679` |
| 2 | 🟡 DESIGN NOTE | Index classification is split across Router and RouteIndex, and the "scan everything" signal is a length coincidence | `starlette/routing.py:690` |

---

### 🟠 1 · Router skips routes based on declared `path`, overriding the `matches()` contract that subclasses rely on

`starlette/routing.py:679` · *Principle:* **Count observable behavior as part of the contract** — Titus Winters, Tom Manshreck & Hyrum Wright (*Software Engineering at Google*), Dave Thomas & Andy Hunt (*The Pragmatic Programmer*).

**Who pays:** anyone with an existing `Route`, `WebSocketRoute` or `Mount` subclass whose `matches()` accepts paths outside its literal `path`. Their routes will stop being consulted for those paths, with no error.

**What changed:**
- Until now, `BaseRoute.matches()` (`starlette/routing.py:169`) was the only place that knew which scopes a route accepts. `Router` just asked every route in order.
- Now the generic `Router` makes that decision itself, before calling `matches()`. It looks at `isinstance(route, (Route, WebSocketRoute))` / `Mount` and reads `route.path` and `route.param_convertors`.
- So the matching rule now lives in two places, and the polymorphic one no longer has the final say.
- The PR handles this by adding a new rule for subclass authors to the docs (`docs/routing.md:279-281`: "It must not match paths outside its declared `path`."). That admits the contract got narrower. It doesn't justify it: subclasses in downstream packages can't be changed in the same PR.

`starlette/routing.py:678-687`:

```python
for index, route in enumerate(routes):
    if isinstance(route, (Route, WebSocketRoute)):     # ← matches subclasses too
        if route.param_convertors:
            route_index.add_prefix(index, route.path)   # ← declared string, not matches(), decides reachability
        else:
            route_index.add_exact(index, route.path)
    elif isinstance(route, Mount):
        route_index.add_prefix(index, route.path)
    else:
        route_index.add_fallback(index)
```

The method the index now overrides is `Route.matches` (`starlette/routing.py:243-247`). It is the documented override point, and it matches against `self.path_regex`, not `self.path`:

```python
def matches(self, scope: Scope) -> tuple[Match, Scope]:
    ...
        route_path = get_route_path(scope)
        match = self.path_regex.match(route_path)   # ← the authoritative matching rule
```

> 🧭 **Alternative:** Only index a route when its matching rule is known to be Starlette's own. For example, index only when `type(route).matches` is `Route.matches`, `WebSocketRoute.matches` or `Mount.matches`, and send anything else to `add_fallback`. A cleaner option is to let each route publish its own index key through a `BaseRoute` method whose default means "check me for every path". Starlette's built-in classes would return their static key, and a subclass that overrides `matches()` would get the safe default unless it opts in.
>
> Either way, the existing `matches()` contract keeps working for current subclasses, and the new `docs/routing.md` rule is no longer needed. Registration order (first registered wins) and the speed-up for built-in routes both stay as they are.

---

### 🟡 2 · Index classification is split across Router and RouteIndex, and the "scan everything" signal is a length coincidence

`starlette/routing.py:690` · *Principle:* **Each module boundary should hide a nameable secret** — John Ousterhout (*A Philosophy of Software Design*), Steve McConnell (*Code Complete*).

**Who pays:** whoever next changes how routes are grouped (for example, a trie or a different prefix rule). They will have to edit `Router` and `RouteIndex` together, because neither one owns the indexing rule.

**How the knowledge is split:**
- `Router` decides "exact vs. prefix vs. fallback" from route types.
- `RouteIndex.add_prefix` makes a second decision: it reads path syntax with `"{" in segment` (`starlette/_route_index.py:24`). That repeats knowledge `compile_path` already holds in `PARAM_REGEX` (`starlette/routing.py:109`).
- The caller has to call `add_*` in registration order and then swap `self._route_index` itself.

`starlette/_route_index.py:22-27`:

```python
def add_prefix(self, index: int, path: str) -> None:
    segment = path.lstrip("/").partition("/")[0]
    if not segment or "{" in segment:          # ← second parser of path-param syntax
        self._fallback.append(index)
```

Going the other way, `Router` reaches into the result's type and size to work out what `match()` meant. `starlette/routing.py:689-691`:

```python
candidates = self._route_index.match(get_route_path(scope))
if isinstance(candidates, Sequence) and len(candidates) == len(routes):   # ← "all routes" inferred from list-vs-heapq type and length
    return iter(routes)
```

> 🧭 **Alternative:** Move all classification into `RouteIndex`, for example a `RouteIndex.build(routes)` classmethod. It would take the parsed `param_convertors` and `path_format` from each route (or the per-route key from card #1) instead of looking for `"{"` in raw path strings.
>
> Have `match()` return an explicit value meaning "check every route", such as `None`, instead of a list whose length happens to equal `len(routes)`. `Router._candidate_routes` then just asks whether the index is stale, rebuilds it if so, and iterates the result. It no longer needs to know the add-methods or the return types.