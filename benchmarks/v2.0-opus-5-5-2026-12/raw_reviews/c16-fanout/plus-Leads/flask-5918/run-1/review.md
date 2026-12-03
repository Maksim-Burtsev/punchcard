## 🟠 Ship after #1, #2, #3.

Findings #1–#3 are regressions in how Flask answers OPTIONS requests and must be fixed before merge. #4–#7 can be fixed in this PR or tracked separately, and #8 lists the tests to add with the fixes.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | OPTIONS requests no longer belong to their blueprint or endpoint | `src/flask/sansio/app.py:660` |
| 2 | 🔴 BLOCKER | OPTIONS on one route can redirect to an unrelated route | `src/flask/sansio/app.py:660` |
| 3 | 🔴 BLOCKER | A view that requires OPTIONS loses its automatic OPTIONS response | `src/flask/sansio/app.py:630` |
| 4 | 🟡 DESIGN | `flask routes` adds OPTIONS to the live rule it prints | `src/flask/cli.py:1078` |
| 5 | 🟡 DESIGN | Code reading `url_map` sees internal rules, and `rule.methods` no longer lists OPTIONS | `src/flask/sansio/app.py:645` |
| 6 | 🟡 DESIGN | The sansio layer adds rules for an endpoint only `Flask` can serve | `src/flask/sansio/app.py:666` |
| 7 | 🟡 DESIGN | `except Exception: pass` turns a failed OPTIONS rule into a silent 405 | `src/flask/sansio/app.py:670` |
| 8 | 🟡 DESIGN | The rerouted OPTIONS behavior has no test that goes red | `src/flask/sansio/app.py` |

---

### 🔴 1 · OPTIONS requests no longer belong to their blueprint or endpoint

`src/flask/sansio/app.py:660` · Blueprint hooks, blueprint error handlers and anything keyed on `request.endpoint` stop seeing OPTIONS requests, so CORS preflights served by a blueprint lose their headers.

Every route's OPTIONS request now matches one shared internal rule, added in `add_url_rule` at `src/flask/sansio/app.py:660`:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",  # ← the real endpoint is gone for OPTIONS
                        **options,
                    )
                )
```

Before this change, the check in `dispatch_request` ran after the user's own rule had matched. That meant `request.endpoint` was `api.x` and `request.blueprint` was `api`, so the blueprint's `before_request`, `after_request`, URL value preprocessors and error handlers all ran. Now `request.endpoint` is `"_automatic_options"` and `request.blueprint` is `None`, so only app-level hooks run. This setup was run in both trees: a blueprint `api` mounted at `/api`, with a `/x` route and an `after_request` hook that sets `Access-Control-Allow-Origin: *`:

```pycon
# main
>>> c.options("/api/x").headers.get("Access-Control-Allow-Origin")
'*'
# this PR
>>> c.options("/api/x").headers.get("Access-Control-Allow-Origin")
None
```

The finders also ran two related cases. A blueprint `before_request` that calls `abort(401)` gave 401 on main and 200 on this PR. An app-level allowlist on `request.endpoint` let OPTIONS through on main (200) and rejected it on this PR (401).

> 🔧 **Fix:** An OPTIONS request should see the same `request.endpoint`, `request.blueprint` and blueprint hooks as other methods on that route. The automatic `Allow` response and `test_options_on_multiple_rules` must keep working.

---

### 🔴 2 · OPTIONS on one route can redirect to an unrelated route

`src/flask/sansio/app.py:660` · A preflight to `/b/1` now gets a 308 redirect to `/a/`, a different view. The cause is that every internal rule shares one endpoint and copies the route's `defaults` through `**options`.

Werkzeug's default-redirect logic treats rules with the same endpoint as interchangeable. Its `get_default_redirect` at `werkzeug/routing/map.py:730` (installed Werkzeug 3.1.9) does this:

```python
        for r in self.map._rules_by_endpoint[rule.endpoint]:  # ← every route's OPTIONS rule is in this list
            # every rule that comes after this one, including ourself
            # has a lower priority for the defaults.  We order the ones
            # with the highest priority up for building.
            if r is rule:
                break
            if r.provides_defaults_for(rule) and r.suitable_for(values, method):
                values.update(r.defaults)  # type: ignore
                domain_part, path = r.build(values)  # type: ignore
                return self.make_redirect_url(path, query_args, domain_part=domain_part)
```

Before this PR, the two views below had separate endpoints, so neither could supply defaults for the other. Now both of their OPTIONS rules live under `_automatic_options`. The app has `@app.route("/a/", defaults={"page": 1})` on view `first` and `@app.route("/b/<int:page>")` on view `second`; this was run in both trees:

```pycon
# main
>>> r = c.options("/b/1"); r.status_code, r.headers.get("Location")
(200, None)
# this PR
>>> r = c.options("/b/1"); r.status_code, r.headers.get("Location")
(308, 'http://localhost/a/')
```

> 🔧 **Fix:** A route's OPTIONS rule must never be treated as interchangeable with another route's rule. An OPTIONS request to a route with default values must still return 200 with the `Allow` header.

---

### 🔴 3 · A view that requires OPTIONS loses its automatic OPTIONS response

`src/flask/sansio/app.py:630` · A view with `required_methods = {"OPTIONS"}` now has its own function called for OPTIONS requests, with no `Allow` header. This behavior change sits inside what looks like a reordering.

The diff now merges `required_methods` before the "is OPTIONS already declared?" check, where main merged them after it (`src/flask/sansio/app.py:630`):

```python
        methods = {item.upper() for item in methods}
        # Methods that should always be added
        methods |= set(getattr(view_func, "required_methods", ()))  # ← merged before the check

        if provide_automatic_options is None:
            provide_automatic_options = getattr(
                view_func, "provide_automatic_options", None
            )

            if provide_automatic_options is None:
                provide_automatic_options = (
                    "OPTIONS" not in methods  # ← now False for required_methods={"OPTIONS"}
                    and self.config["PROVIDE_AUTOMATIC_OPTIONS"]
                )
```

The view `v` returns `"view:" + request.method`, has `v.required_methods = {"OPTIONS"}`, and is registered at `/v`. Run in both trees:

```pycon
# main
>>> r = c.options("/v"); r.get_data(as_text=True), r.headers.get("Allow")
('', 'GET, OPTIONS, HEAD')
# this PR
>>> r = c.options("/v"); r.get_data(as_text=True), r.headers.get("Allow")
('view:OPTIONS', None)
```

> 🔧 **Fix:** Whether a route gets automatic OPTIONS should depend only on the methods the route declares, not on `required_methods`. Required methods must still be added to the rule.

---

### 🟡 4 · `flask routes` adds OPTIONS to the live rule it prints

`src/flask/cli.py:1078` · After `routes` runs in a process, that process's app sends OPTIONS requests to the user's view instead of the automatic response.

`routes_command` takes the rule's own `methods` set and adds to it, at `src/flask/cli.py:1078`:

```python
        methods = rule.methods or set()  # ← the Rule's own set, not a copy

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")  # ← changes the routing table
```

Werkzeug reads `rule.methods` each time it matches a request, so the real rule now accepts OPTIONS ahead of the internal one. All three finders reproduced this. On this PR, `rule.methods` went from `['GET', 'HEAD']` to `['GET', 'HEAD', 'OPTIONS']`, and the next OPTIONS request returned the view's body with no `Allow` header. On main the set was unchanged. A one-shot CLI process never notices, but a `CliRunner` test that then sends requests, or any in-process invocation, does.

> 🔧 **Fix:** Rendering the routes table must not modify any `Rule`. The output of `routes` and `routes --all-methods` stays the same.

---

### 🟡 5 · Code reading `url_map` sees internal rules, and `rule.methods` no longer lists OPTIONS

`src/flask/sansio/app.py:645` · The published URL map changes shape, and `flask routes` is the only reader this PR updates.

User rules are now built without OPTIONS (`src/flask/sansio/app.py:645`):

```python
        rule_obj = self.url_rule_class(
            rule, methods=methods, endpoint=endpoint, **options
        )
```

A finder ran `url_for("bp.x", _method="OPTIONS")`: it returned `/bp/x` on main and raised `BuildError ... Did you mean to use methods ['GET', 'HEAD', 'POST']?` on this PR. `url_for("_automatic_options")` now builds a URL where main raised. Anything iterating `url_map.iter_rules()` (API spec generators, sitemaps, debug toolbars) now gets one extra rule per user route plus one for static. The CLI had to filter these out, and so did its own test at `tests/test_cli.py:485`. A user endpoint named `_automatic_options` now fails at registration with `AssertionError`, after its rule has already been added to the map.

> 🔧 **Fix:** Either keep the internal rules out of what `iter_rules()` and `url_for` expose, or document the new map shape as a breaking change in CHANGES. `url_for(..., _method="OPTIONS")` should keep building for routes with automatic OPTIONS.

---

### 🟡 6 · The sansio layer adds rules for an endpoint only `Flask` can serve

`src/flask/sansio/app.py:666` · Any other subclass of `sansio.App` gets `_automatic_options` rules with no view function behind them, and the endpoint name is now hard-coded in three modules.

The shared base class creates the rule (`src/flask/sansio/app.py:666`):

```python
                        endpoint="_automatic_options",
```

Only the WSGI `Flask` class registers the view for it, in `__init__` at `src/flask/app.py:362`:

```python
        self.view_functions["_automatic_options"] = _options_view
```

`routes_command` repeats the name as a third copy at `src/flask/cli.py:1075`. On main, the entire automatic-OPTIONS mechanism lived in `dispatch_request`, so every layer that dispatched requests handled it. Now the sansio layer depends on its WSGI subclass to register the view. A non-`Flask` subclass was not executed (Quart is not installed).

> 🔧 **Fix:** Define the endpoint name once, and register its view in the same layer that adds the rules. `flask routes` keeps hiding the internal endpoint.

---

### 🟡 7 · `except Exception: pass` turns a failed OPTIONS rule into a silent 405

`src/flask/sansio/app.py:670` · When the internal rule fails to build or register for any reason, the route silently loses automatic OPTIONS.

The `try` around building and adding the rule catches everything (`src/flask/sansio/app.py:670`):

```python
            except Exception:
                pass
```

The description says this is meant to catch Werkzeug 3.2's `DuplicateRuleError`. But the installed and supported Werkzeug 3.1.9 has no such check, so on 3.1.x the `except` never deduplicates anything and only hides real errors. A finder used a custom `url_rule_class` that rejects `methods={"OPTIONS"}`: OPTIONS returned 200 on main and 405 with no warning on this PR. On 3.1.x, `@app.get`/`@app.post`/`@app.put` on one URL also leaves three identical internal rules (finder output: `n_auto_rules_for_/m 3`).

> 🔧 **Fix:** Only the duplicate-rule case should be ignored; any other error must still reach the caller. Registering several methods on one URL must keep working on both Werkzeug 3.1 and 3.2.

---

### 🟡 8 · The rerouted OPTIONS behavior has no test that goes red

`src/flask/sansio/app.py`, `src/flask/cli.py` and `src/flask/app.py` change. The only new test, `test_options_view_args`, also passes on main (a finder ran it there: `1 passed`), so it does not pin what this PR changes. No test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| Blueprint hooks on OPTIONS | blueprint route with `before_request` and `after_request` hooks, then `OPTIONS` | both hooks run, `request.endpoint` is the blueprint endpoint |
| Routes with defaults | `/a/` with `defaults={"page": 1}`, plus a separate view at `/b/<int:page>`, then `OPTIONS /b/1` | 200 with `Allow`, no redirect |
| `required_methods` containing OPTIONS | view with `required_methods = {"OPTIONS"}` | automatic `Allow` response, view not called |
| `routes` leaves rules unchanged | `@app.get("/m")`, run `routes --all-methods`, then `OPTIONS /m` | `rule.methods` unchanged, automatic response |
| One URL, several methods | `@app.get("/x")` and `@app.post("/x")` | exactly one internal OPTIONS rule for `/x` |
| `url_for` with OPTIONS | `url_for("ep", _method="OPTIONS")` on an auto-OPTIONS route | builds the URL |

> 🔧 **Fix:** Each row needs a test that fails with the change reverted or the bug present. `test_options_on_multiple_rules` and the existing `TestRoutes` cases must keep passing.

Out of scope, but worth a look: `_static_view` now serves files from whichever app is handling the request (`app_ctx.app`), not the app that owns the view. Mounting one app's `static` view on another app now serves the second app's folder (a finder ran it: `b'one'` on main, `b'two'` on this PR).
