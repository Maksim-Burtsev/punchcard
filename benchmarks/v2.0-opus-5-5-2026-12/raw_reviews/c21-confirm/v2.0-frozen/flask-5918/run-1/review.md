## 🟠 Ship after #1, #2, #3.

Fix #1, #2 and #3 before merge, because each one changes what a live OPTIONS request returns. #4–#7 can be fixed in this PR or filed. The risk comes from one shared endpoint, `_automatic_options`, that now answers OPTIONS for every route.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Blueprint hooks no longer run on OPTIONS, so CORS preflight headers disappear | `src/flask/sansio/app.py:660` |
| 2 | 🔴 BLOCKER | One shared endpoint lets werkzeug redirect OPTIONS to an unrelated route | `src/flask/sansio/app.py:660` |
| 3 | 🔴 BLOCKER | A view whose `required_methods` include OPTIONS now gets the OPTIONS requests itself | `src/flask/sansio/app.py:632` |
| 4 | 🟡 DESIGN | `flask routes` adds OPTIONS to the live rules, and OPTIONS then goes to the user's view | `src/flask/cli.py:1078` |
| 5 | 🟡 DESIGN | The sansio layer adds rules whose view only the WSGI `Flask` registers | `src/flask/app.py:362` |
| 6 | 🟡 DESIGN | `url_map` changes shape for everyone who reads it, with no changelog entry | `src/flask/sansio/app.py:660` |
| 7 | 🟡 DESIGN | The rerouted OPTIONS path has no test that fails if the change is reverted | `src/flask/sansio/app.py` |

---

### 🔴 1 · Blueprint hooks no longer run on OPTIONS, so CORS preflight headers disappear

`src/flask/sansio/app.py:660` · Any app that adds CORS or auth headers in a blueprint `after_request` stops sending them on preflight.

The diff registers the OPTIONS rule under one global endpoint, whatever endpoint the route itself has:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",   # ← "bp.items" becomes "_automatic_options"
                        **options,
                    )
                )
```

`Request.blueprint` at `src/flask/wrappers.py:173` works out the blueprint from the endpoint. That endpoint no longer has a dot, so the request belongs to no blueprint, and the blueprint's `before_request`, `after_request`, URL processors and error handlers are all skipped:

```python
        endpoint = self.endpoint

        if endpoint is not None and "." in endpoint:   # ← "_automatic_options" has no dot
            return endpoint.rpartition(".")[0]

        return None
```

The probe registers blueprint `bp` with a route at `/items` and an `after_request` that sets `Access-Control-Allow-Origin: *`. It then sends `client.options("/items")` and prints the status and that header:

```pycon
# main
200 *
# this PR
200 None
```

App-level hooks also see `request.endpoint == "_automatic_options"` instead of the route's own endpoint. Allow-lists that check `request.endpoint` therefore get a value they never matched before.

> 🔧 **Fix:** an automatic OPTIONS request keeps the matched route's endpoint and blueprint, so every hook that ran on main still runs; the Allow header and the 405 behaviour stay as they are.

---

### 🔴 2 · One shared endpoint lets werkzeug redirect OPTIONS to an unrelated route

`src/flask/sansio/app.py:660` · An OPTIONS request (a CORS preflight, for example) to one route can get a 308 redirect to a different route's URL.

The same line as #1 puts every route's OPTIONS rule, along with its copied `defaults=`, under the one endpoint `_automatic_options`. Werkzeug's default-redirect logic at `werkzeug/routing/map.py:730` treats rules with the same endpoint as the same resource:

```python
        for r in self.map._rules_by_endpoint[rule.endpoint]:   # ← now every route's OPTIONS rule
            # every rule that comes after this one, including ourself
            # has a lower priority for the defaults.  We order the ones
            # with the highest priority up for building.
            if r is rule:
                break
            if r.provides_defaults_for(rule) and r.suitable_for(values, method):
```

The probe registers `/a/` (endpoint `a`, `defaults={"page": 1}`) and `/b/<int:page>` (endpoint `b`). It then sends `client.options("/b/1")` and prints the status and `Location`:

```pycon
# main
200 None
# this PR
308 http://localhost/a/
```

Alias redirects (`alias=True`) are built from the same endpoint. One finder saw `OPTIONS /old` redirect to an unrelated earlier route (`/zzz`) instead of `/canon`. The same sharing also lets `url_for("_automatic_options", ...)` build whichever route's URL happens to fit the values.

> 🔧 **Fix:** werkzeug must never treat two routes' OPTIONS rules as the same endpoint; redirects for defaults and aliases resolve exactly as GET does for the same URL.

---

### 🔴 3 · A view whose `required_methods` include OPTIONS now gets the OPTIONS requests itself

`src/flask/sansio/app.py:632` · Views and extensions that set `required_methods = {"OPTIONS"}` stop getting Flask's automatic response, and their view now receives OPTIONS requests.

The diff merges `required_methods` into `methods` before the check that decides whether Flask answers OPTIONS. On main, that check ran on the explicit methods only:

```python
        # Methods that should always be added
        methods |= set(getattr(view_func, "required_methods", ()))   # ← merged first now

        if provide_automatic_options is None:
            provide_automatic_options = getattr(
                view_func, "provide_automatic_options", None
            )

            if provide_automatic_options is None:
                provide_automatic_options = (
                    "OPTIONS" not in methods                         # ← now False
                    and self.config["PROVIDE_AUTOMATIC_OPTIONS"]
                )
```

The probe registers view `v` at `/r`, with `v.required_methods = {"OPTIONS"}`, and sends `client.options("/r")`:

```pycon
# main
200 b'' HEAD, OPTIONS, GET
# this PR
200 b'VIEW RAN on OPTIONS' None
```

The PR description says it only moves the mechanism, so this behaviour change is unannounced. It has nothing to do with the routing change and should not share the diff.

> 🔧 **Fix:** `provide_automatic_options` is decided exactly as on main, from the explicit methods only; if the new behaviour is wanted, it ships separately with a changelog entry.

---

### 🟡 4 · `flask routes` adds OPTIONS to the live rules, and OPTIONS then goes to the user's view

`src/flask/cli.py:1078` · Once `routes` has run in a process, every automatic-OPTIONS route sends OPTIONS to the user's view, with no Allow header.

A command that only displays routes now writes into the shared rule objects. On main, `(rule.methods or set()) - ignored` built a new set:

```python
        methods = rule.methods or set()          # ← the rule's own set, not a copy

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")               # ← writes into rule.methods
```

Werkzeug reads `rule.methods` when it matches a request. After the command runs, the main rule accepts OPTIONS and matches before `_automatic_options`. The probe registers a GET view at `/v`, runs `routes_command` through `app.test_cli_runner()`, and sends `client.options("/v")`:

```pycon
# main
200 b'' GET, OPTIONS, HEAD
# this PR
200 b'VIEW RAN' None
```

`test_all_methods` runs `routes` twice on one app, so its second call already sees the changed sets.

> 🔧 **Fix:** `routes_command` leaves every rule's `methods` unchanged; the displayed method lists stay the same.

---

### 🟡 5 · The sansio layer adds rules whose view only the WSGI `Flask` registers

`src/flask/app.py:362` · Any other framework built on `flask.sansio.App` (Quart is the reason that layer exists) gets an `_automatic_options` rule with no view behind it, so every automatic OPTIONS request fails with a `KeyError`.

The rule is created in sansio `App.add_url_rule` (#1's snippet), but only `Flask.__init__` registers its view:

```python
        self.view_functions["_automatic_options"] = _options_view
```

`_options_view` at `src/flask/app.py:1625` is WSGI-only:

```python
def _options_view(**_: t.Any) -> Response:
    ctx = app_ctx._get_current_object()
    return ctx.app.make_default_options_response(ctx)
```

One finder ran a non-`Flask` sansio subclass and got `OPTIONS /k -> 500` on this PR versus 200 on main. A copy of the old `provide_automatic_options` check in a subclass's dispatch can no longer fire, because the matched `_automatic_options` rule never has that attribute. Quart itself is not installed, so the end-to-end Quart path was not run.

> 🔧 **Fix:** the layer that adds the `_automatic_options` rule also guarantees its view, so a sansio subclass dispatches OPTIONS without extra wiring; `Flask` keeps working unchanged.

---

### 🟡 6 · `url_map` changes shape for everyone who reads it, with no changelog entry

`src/flask/sansio/app.py:660` · Code that reads `url_map` (OpenAPI and sitemap generators, CORS extensions, `url_for(..., _method="OPTIONS")`) sees a different map, and the diff updates only Flask's own CLI and test for it.

Every automatic-OPTIONS route now has a second `_automatic_options` rule, and its main rule no longer lists OPTIONS. The diff's own `test_cli.py` change had to filter those rules out of `iter_rules()`, which is the same change every outside consumer now has to make. The probe registers `/x` (endpoint `x`) and calls `url_for("x", _method="OPTIONS")` inside a request context:

```pycon
# main
/x
# this PR
BuildError
```

Users can no longer name an endpoint `_automatic_options`: on this PR that raises `AssertionError: View function mapping is overwriting...`. The diff does not touch `CHANGES.rst`, and the `required_methods` docs in `docs/api.rst` no longer describe what ends up in `rule.methods`.

> 🔧 **Fix:** either a rule's `methods` keeps advertising OPTIONS and `url_for(..., _method="OPTIONS")` keeps building, or the changed shape gets a changelog entry naming every observable difference.

---

### 🟡 7 · The rerouted OPTIONS path has no test that fails if the change is reverted

`src/flask/sansio/app.py` and `src/flask/cli.py` change. On main the new `test_options_view_args` passes too, because the old dispatch replied before it looked up a view. The edited `test_cli.py` assertions also hold on main. Every existing test therefore passes with or without this change, and these cases have no test:

| Case | Input | Expected |
|---|---|---|
| blueprint hooks on automatic OPTIONS | blueprint `after_request` sets a header; `client.options` on a blueprint route | header present; `request.endpoint` is the route's endpoint |
| defaults on unrelated routes | `/a/` with `defaults={"page": 1}`, `/b/<int:page>`; `OPTIONS /b/1` | 200, no redirect |
| `required_methods` containing OPTIONS | `v.required_methods = {"OPTIONS"}`; `OPTIONS` to that route | behaviour matches the documented intent, asserted explicitly |
| `flask routes` leaves rules unchanged | invoke `routes`, then `client.options` on a GET route | `rule.methods` unchanged, automatic empty response with Allow header |
| `url_for` with an OPTIONS method | `url_for("x", _method="OPTIONS")` | `/x` or a documented error |
| a view with strict args is never called for OPTIONS | `/<a>/<b>` with a view taking only `a`; a `make_default_options_response` override | override runs, view is not called |

> 🔧 **Fix:** each row has a test that fails with the change reverted; the existing OPTIONS tests in `test_basic.py` and `test_views.py` keep passing.

---

Not raised: the `except Exception: pass` around adding the rule, because the PR description already explains it and says it will be narrowed to `DuplicateRuleError` once Werkzeug 3.2 is out.
