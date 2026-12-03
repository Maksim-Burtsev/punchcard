## 🟠 Ship after #1…#4.

Findings #1–#4 change what existing apps send back on OPTIONS requests and must be fixed before merge. #5–#7 can wait for a later change. #8 lists the tests that would pin all of this down.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | OPTIONS requests lose their endpoint, so blueprint hooks and endpoint checks skip preflight | `src/flask/sansio/app.py:660` |
| 2 | 🔴 BLOCKER | One shared endpoint makes OPTIONS redirect to an unrelated route's URL | `src/flask/sansio/app.py:663` |
| 3 | 🔴 BLOCKER | A view with `required_methods = ["OPTIONS"]` silently loses automatic OPTIONS | `src/flask/sansio/app.py:632` |
| 4 | 🔴 BLOCKER | Explicit `provide_automatic_options=True` is ignored when OPTIONS is also listed | `src/flask/sansio/app.py:645` |
| 5 | 🟡 DESIGN | `flask routes` writes OPTIONS into the live rule and changes later dispatch | `src/flask/cli.py:1078` |
| 6 | 🟡 DESIGN | `url_map` and `Rule.methods` change shape for every consumer with no account of it | `src/flask/sansio/app.py:645` |
| 7 | 🟡 DESIGN | `"_automatic_options"` is one magic endpoint split across sansio, `Flask` and the CLI | `src/flask/app.py:362` |
| 8 | 🟡 DESIGN | The new OPTIONS routing has no tests for what it changed | `src/flask/sansio/app.py` |

---

### 🔴 1 · OPTIONS requests lose their endpoint, so blueprint hooks and endpoint checks skip preflight

`src/flask/sansio/app.py:660` · Apps that answer CORS preflight or do auth in blueprint hooks, or that check `request.endpoint`, stop doing it for OPTIONS requests.

Every route now gets a second rule, and that rule's endpoint is the shared `_automatic_options`, not the route's own:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",  # ← request.endpoint for every OPTIONS
                        **options,
                    )
                )
            except Exception:
                pass
```

On an OPTIONS request, `request.endpoint` is now `_automatic_options` and `request.blueprint` is `None`. Flask picks which blueprint's `before_request`, `after_request` and `url_value_preprocessor` to run from `request.blueprint`, so none of them run. The old check sat inside `dispatch_request`, after those hooks had already run with the real endpoint.

To show this, I used an app whose blueprint `api` (prefix `/api`) has an `after_request` that sets `Access-Control-Allow-Origin: *` and a route `items` at `/items`. I ran it against both trees:

```pycon
# main
>>> r = client.options("/api/items"); r.headers.get("Access-Control-Allow-Origin")
'*'
>>> request.endpoint, request.blueprint   # inside test_request_context("/api/items", method="OPTIONS")
('api.items', 'api')
# this PR
>>> r = client.options("/api/items"); r.headers.get("Access-Control-Allow-Origin")
None
>>> request.endpoint, request.blueprint
('_automatic_options', None)
```

One finder ran an app-level allowlist check (`if request.endpoint in ("static", "public"): return`, otherwise `abort(401)`): `OPTIONS /public` went from 200 to 401.

> 🔧 **Fix:** during an OPTIONS request, `request.endpoint` and `request.blueprint` stay those of the matched route, so blueprint hooks and endpoint checks see the same values as before; the automatic Allow response itself must keep working.

---

### 🔴 2 · One shared endpoint makes OPTIONS redirect to an unrelated route's URL

`src/flask/sansio/app.py:663` · OPTIONS requests can get a 308 redirect to another view's URL. That breaks CORS preflight, because preflight requests do not follow redirects.

All the OPTIONS rules the change adds share one endpoint:

```python
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",
                        **options,
                    )
```

Werkzeug's default-redirect check, `Map.get_default_redirect` at `werkzeug/routing/map.py:730`, compares the matched rule only against other rules with the same endpoint:

```python
        for r in self.map._rules_by_endpoint[rule.endpoint]:  # ← now every route's OPTIONS rule
```

To show this, I used an app where `xa` is registered at `/x/` with `defaults={"page": 1}` and at `/x/<int:page>`, and `yb` is an unrelated view at `/y/<int:page>`:

```pycon
# main
>>> r = client.options("/y/1"); r.status_code, r.headers.get("Location")
(200, None)
# this PR
>>> r = client.options("/y/1"); r.status_code, r.headers.get("Location")
(308, 'http://localhost/x/')
```

Alias rules break the same way. A finder registered `/z`, then `/p1` (alias) and `/p2` on the same view: `OPTIONS /p1` redirects to `/z` instead of `/p2`.

> 🔧 **Fix:** an OPTIONS request is only ever redirected along its own route's endpoint (defaults or alias), never along another view's.

---

### 🔴 3 · A view with `required_methods = ["OPTIONS"]` silently loses automatic OPTIONS

`src/flask/sansio/app.py:632` · Views that declare `required_methods = ["OPTIONS"]` now get OPTIONS requests in their own body instead of the automatic response.

The diff moves the `required_methods` merge above the default for `provide_automatic_options`:

```python
        methods |= set(getattr(view_func, "required_methods", ()))  # ← runs first now

        if provide_automatic_options is None:
            ...
            if provide_automatic_options is None:
                provide_automatic_options = (
                    "OPTIONS" not in methods  # ← now sees the required methods
```

On main, `required_methods` was kept separate and merged only after this check. So "OPTIONS required" used to mean "OPTIONS is allowed and answered automatically", and now it means "OPTIONS goes to your view". This reordering came along with the refactor and is not mentioned in the description.

To show this, I used a view `legacy` that returns `"view:" + request.method`, has `legacy.required_methods = ["OPTIONS"]`, and is registered at `/legacy`:

```pycon
# main
>>> r = client.options("/legacy"); r.data, r.headers.get("Allow")
(b'', 'HEAD, OPTIONS, GET')
# this PR
>>> r = client.options("/legacy"); r.data, r.headers.get("Allow")
(b'view:OPTIONS', None)
```

> 🔧 **Fix:** the default for `provide_automatic_options` is decided from the methods the user passed, before `required_methods` are merged in, as it was on main; a view that lists OPTIONS in `methods` itself still opts out.

---

### 🔴 4 · Explicit `provide_automatic_options=True` is ignored when OPTIONS is also listed

`src/flask/sansio/app.py:645` · A route that sets `provide_automatic_options=True` explicitly now runs its own view for OPTIONS, which breaks what the parameter's docstring promises.

The user's rule is built with the user's methods unchanged and is added before the OPTIONS-only rule:

```python
        rule_obj = self.url_rule_class(
            rule, methods=methods, endpoint=endpoint, **options  # ← still contains OPTIONS
        )
```

The user's rule is added to the map first and its methods include OPTIONS, so Werkzeug matches it before the new `_automatic_options` rule. The removed check in `dispatch_request` used to override that. Nothing does now.

To show this, I used `@app.route("/explicit", methods=["GET", "OPTIONS"], provide_automatic_options=True)` on a view that returns `"view:" + request.method`:

```pycon
# main
>>> r = client.options("/explicit"); r.data, r.headers.get("Allow")
(b'', 'HEAD, OPTIONS, GET')
# this PR
>>> r = client.options("/explicit"); r.data, r.headers.get("Allow")
(b'view:OPTIONS', None)
```

> 🔧 **Fix:** a rule with `provide_automatic_options=True` answers OPTIONS automatically whatever else is in `methods`; leaving the flag unset still lets a view that lists OPTIONS handle it.

---

### 🟡 5 · `flask routes` writes OPTIONS into the live rule and changes later dispatch

`src/flask/cli.py:1078` · Anything that runs `flask routes` in-process (for example `app.test_cli_runner()` in a test suite) then sends OPTIONS requests to the user's views.

The new code holds the rule's own set, not a copy, and adds OPTIONS to it:

```python
        methods = rule.methods or set()  # ← the live Rule.methods

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")  # ← writes into the url_map
```

Werkzeug reads `rule.methods` on every match. After the command runs, the user's rule matches OPTIONS ahead of the automatic rule. With `yb` from #2 (which returns `"y"`), I ran the command through `FlaskCliRunner(app).invoke(routes_command)` against both trees:

```pycon
# main
>>> sorted(rule.methods); FlaskCliRunner(app).invoke(routes_command); sorted(rule.methods), client.options("/y/2").data
['GET', 'HEAD', 'OPTIONS']
(['GET', 'HEAD', 'OPTIONS'], b'')
# this PR
>>> sorted(rule.methods); FlaskCliRunner(app).invoke(routes_command); sorted(rule.methods), client.options("/y/2").data
['GET', 'HEAD']
(['GET', 'HEAD', 'OPTIONS'], b'y')
```

> 🔧 **Fix:** `flask routes` only reads the URL map and never changes it; its output stays the same.

---

### 🟡 6 · `url_map` and `Rule.methods` change shape for every consumer with no account of it

`src/flask/sansio/app.py:645` · Code that inspects routes (OpenAPI generators, route listers, `url_for(..., _method="OPTIONS")` callers) now sees a different map, and `CHANGES.rst` says nothing about it.

The user's rule is now built without OPTIONS, and a second rule is added for every route:

```python
        rule_obj = self.url_rule_class(
            rule, methods=methods, endpoint=endpoint, **options
        )
```

Three changes are visible from outside, and a finder ran each one against both trees. `rule.methods` drops OPTIONS on every route, including `static`. `iter_rules()` returns an extra `_automatic_options` rule for each route; the probe app from #2 had 6 of them. `url_for("c_", _method="OPTIONS")` went from `/c` to `BuildError ... Did you mean to use methods ['GET', 'HEAD']?`. Flask's own `tests/test_cli.py` had to start filtering `_automatic_options` out of `iter_rules()`, and any third-party code that walks the map has to do the same.

> 🔧 **Fix:** the change to the public `url_map` / `Rule.methods` shape is either avoided or documented as a breaking change in `CHANGES.rst`, with how consumers should tell the internal rules apart.

---

### 🟡 7 · `"_automatic_options"` is one magic endpoint split across sansio, `Flask` and the CLI

`src/flask/app.py:362` · Any app built on `sansio.App` but not on `Flask` gets OPTIONS rules with no view behind them. Separately, any `Flask` app that already uses this endpoint name now fails at startup.

The rule is added in the shared sansio layer (`src/flask/sansio/app.py:666`), but only the WSGI `Flask.__init__` registers its view:

```python
        self.view_functions["_automatic_options"] = _options_view
```

The same string is repeated in `src/flask/cli.py:1075` and `tests/test_cli.py`, and nothing ties these copies together. A finder ran a `sansio.App` subclass: `OPTIONS /h` matched `_automatic_options`, and that endpoint was missing from `view_functions` (dispatch itself was not run). A `Flask` app with `@app.route("/k", endpoint="_automatic_options")` worked on main and now raises `AssertionError: View function mapping is overwriting an existing endpoint function`.

> 🔧 **Fix:** the internal endpoint is defined once, and whatever layer adds its rule also guarantees its view; user endpoints that worked on main keep working.

---

### 🟡 8 · The new OPTIONS routing has no tests for what it changed

`src/flask/sansio/app.py`, `src/flask/app.py` and `src/flask/cli.py` change, and no test reaches these cases. The one added test, `test_options_view_args`, passes on main too (a finder ran it against base), so it pins the new view's signature rather than the change:

| Case | Input | Expected |
|---|---|---|
| blueprint hooks on OPTIONS | blueprint `after_request` sets a header; `OPTIONS` to a blueprint route | header present; `request.endpoint` is the route's endpoint |
| no cross-route redirect | `/x/` with `defaults`, unrelated `/y/<int:page>`; `OPTIONS /y/1` | 200 with the route's Allow header, no redirect |
| `required_methods` | view with `required_methods = ["OPTIONS"]` | automatic response with Allow header |
| explicit opt-in | `methods=["GET","OPTIONS"], provide_automatic_options=True` | automatic response with Allow header |
| routes command leaves map unchanged | `invoke(["routes"])`, then `client.options(...)` | `rule.methods` unchanged; automatic response still served |
| static view | `app1.view_functions["static"]` reused on another app | serves `app1`'s folder (or the new behaviour is stated) |

> 🔧 **Fix:** each row has a test that fails with the dispatch change reverted or broken; the existing OPTIONS tests in `tests/test_basic.py` and `tests/test_views.py` keep passing.

---

Out of scope, but look at `except Exception: pass` at `src/flask/sansio/app.py:670`. Werkzeug 3.1.9 has no duplicate-rule error, so for now this catch can only hide other failures. A finder showed it turning OPTIONS into a 405 with no warning when a custom rule class rejects an OPTIONS-only rule.
