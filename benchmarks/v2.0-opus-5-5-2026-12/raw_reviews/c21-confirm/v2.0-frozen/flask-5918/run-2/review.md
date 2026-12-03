## 🟠 Ship after #1, #2.

Every automatic OPTIONS request is now handled by one shared internal endpoint. Because of that, blueprint hooks stop running on CORS preflights, and preflights can be redirected to an unrelated route. Fix both before merge. #3–#6 can follow, ideally in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | OPTIONS requests lose their endpoint, so blueprint hooks, blueprint error handlers and endpoint checks are skipped | `src/flask/app.py:362` |
| 2 | 🔴 BLOCKER | One endpoint shared by every route lets Werkzeug redirect an OPTIONS request to an unrelated URL | `src/flask/sansio/app.py:663` |
| 3 | 🟡 DESIGN | `flask routes` changes the live rule, and after that OPTIONS runs the user's view | `src/flask/cli.py:1078` |
| 4 | 🟡 DESIGN | `except Exception: pass` silently drops automatic OPTIONS for any failure, not just duplicates | `src/flask/sansio/app.py:660` |
| 5 | 🟡 DESIGN | The sans-io `App` adds a rule whose view only `flask.Flask` registers | `src/flask/sansio/app.py:660` |
| 6 | 🟡 DESIGN | `url_map` changes shape for every consumer, but only `flask routes` was adjusted | `src/flask/sansio/app.py:645` |
| 7 | 🟡 DESIGN | The new routing has no test that fails without it | `src/flask/sansio/app.py` |

---

### 🔴 1 · OPTIONS requests lose their endpoint, so blueprint hooks, blueprint error handlers and endpoint checks are skipped

`src/flask/app.py:362` · CORS headers that a blueprint adds in `after_request` vanish from preflight responses, and auth guards keyed on blueprint or endpoint change their answer for OPTIONS.

On main, the OPTIONS short-circuit ran inside `dispatch_request` (base `src/flask/app.py:984`). By that point `request.url_rule` was the user's rule, so every hook had already seen the real endpoint:

```python
        # if we provide automatic options for this URL and the
        # request came with the OPTIONS method, reply automatically
        if (
            getattr(rule, "provide_automatic_options", False)
            and req.method == "OPTIONS"
        ):
            return self.make_default_options_response(ctx)
```

The PR replaces this with one view registered under a single global endpoint, in `Flask.__init__` at `src/flask/app.py:362`:

```python
        self.view_functions["_automatic_options"] = _options_view
```

`Request.blueprint` at `src/flask/wrappers.py:173` takes the blueprint from the matched endpoint. On OPTIONS that endpoint is now `_automatic_options`, so `request.blueprints` is `[]`. As a result, `preprocess_request`, `process_response` and error-handler lookup all skip the blueprint.

```python
        endpoint = self.endpoint

        if endpoint is not None and "." in endpoint:
            return endpoint.rpartition(".")[0]
```

In the session below, `app` has a blueprint `api` whose `after_request` sets `Access-Control-Allow-Origin: *` on its route `/api/item`, and `c` is `app.test_client()`:

```pycon
# main
>>> r = c.options("/api/item"); r.status_code, r.headers.get("Access-Control-Allow-Origin")
(200, '*')
# this PR
>>> r = c.options("/api/item"); r.status_code, r.headers.get("Access-Control-Allow-Origin")
(200, None)
```

The finders reproduced three more effects on both trees:
- A blueprint `before_request` that returns 401 no longer runs for OPTIONS (main returns 401, this PR returns 200).
- An app-level allowlist `if request.endpoint not in {...}: abort(401)` now rejects preflights to public routes (main returns 200, this PR returns 401).
- `bp.errorhandler` no longer handles errors raised during OPTIONS.

> 🔧 **Fix:** During an automatic OPTIONS request, `request.endpoint`, `request.blueprint` and `request.blueprints` must still name the matched user route. Blueprint `before_request`, `after_request`, `url_value_preprocessor` and error handlers must run exactly as on main, and the `Allow` header must stay the same.

---

### 🔴 2 · One endpoint shared by every route lets Werkzeug redirect an OPTIONS request to an unrelated URL

`src/flask/sansio/app.py:663` · A CORS preflight to `/posts/1` gets a 308 to `/` whenever some other route has defaults that match the URL's values.

Every internal rule is built with the same endpoint name and the user's `**options`, including `defaults`, at `src/flask/sansio/app.py:663`:

```python
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",
                        **options,
                    )
```

Werkzeug treats rules that share an endpoint as alternative URLs for one view. `MapAdapter.get_default_redirect` (`werkzeug/routing/map.py:730`) searches that group for a rule whose defaults match the request's values, and `redirect_defaults` is on by default:

```python
        for r in self.map._rules_by_endpoint[rule.endpoint]:
            # every rule that comes after this one, including ourself
            # has a lower priority for the defaults.  We order the ones
            # with the highest priority up for building.
            if r is rule:
                break
            if r.provides_defaults_for(rule) and r.suitable_for(values, method):
```

In the session below, `app` defines `@app.get("/", defaults={"page": 1})` and a separate `@app.get("/posts/<int:page>")`, and `c` is `app.test_client()`:

```pycon
# main
>>> r = c.options("/posts/1"); r.status_code, r.headers.get("Location")
(200, None)
# this PR
>>> r = c.options("/posts/1"); r.status_code, r.headers.get("Location")
(308, 'http://localhost/')
```

> 🔧 **Fix:** An OPTIONS request is only ever redirected to a URL of the same user endpoint, as GET is. Unrelated routes must never share a redirect group, and the intended same-endpoint defaults redirect must keep working.

---

### 🟡 3 · `flask routes` changes the live rule, and after that OPTIONS runs the user's view

`src/flask/cli.py:1078` · Any process that runs `routes` in-process and then serves requests stops getting automatic OPTIONS on every route; `test_cli_runner` and tooling that invokes the command both do this.

The CLI takes the rule's own `methods` set and adds to it, at `src/flask/cli.py:1078`:

```python
        methods = rule.methods or set()

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")
```

Werkzeug's matcher reads `rule.methods` at match time. Once OPTIONS is in the user's rule, that rule wins over the internal one, and `dispatch_request` no longer has a short-circuit to catch it. The pass-2 finder ran `routes` and then OPTIONS on a GET route. On main the methods were `['GET','HEAD','OPTIONS']` before and after, and the response was `200 b''` with the view never called. On this PR the methods went from `['GET','HEAD']` to `['GET','HEAD','OPTIONS']`, and OPTIONS returned the view's body `b'ran view'` with no `Allow` header.

> 🔧 **Fix:** Listing routes must not change any `Rule`. Automatic OPTIONS must keep working after `flask routes` runs in the same process.

---

### 🟡 4 · `except Exception: pass` silently drops automatic OPTIONS for any failure, not just duplicates

`src/flask/sansio/app.py:660` · When anything other than a duplicate-rule check makes the second `add` fail, OPTIONS returns 405 and nothing is raised or logged.

The guard at `src/flask/sansio/app.py:660`:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
```

The description says this is meant to become `except DuplicateRuleError` once Werkzeug 3.2 is out. Until then it also swallows errors from a custom `url_rule_class` or `Map` subclass. The pass-2 finder tested a rule class that rejects `methods={"OPTIONS"}`: main returned `200` with `Allow: HEAD, OPTIONS, GET`, and this PR returned `405` with `Allow: HEAD, GET`. On main, the only rule construction that could fail was the user's own, and that failure raised. Nothing records when the broad catch is supposed to be narrowed.

> 🔧 **Fix:** Only the expected duplicate condition may be ignored, and any other failure to register the internal rule must propagate. Record the plan to narrow the catch to Werkzeug's duplicate-rule error in the code, not only in the PR text.

---

### 🟡 5 · The sans-io `App` adds a rule whose view only `flask.Flask` registers

`src/flask/sansio/app.py:660` · Any other `App` subclass, such as Quart, gets an `_automatic_options` rule for every route but no view behind it. By reading, every automatic OPTIONS request there would hit a missing `view_functions` entry.

The rule is added in the sans-io base class at `src/flask/sansio/app.py:660`, shown in #4. The view it points to is registered only in `flask.app.Flask.__init__` at `src/flask/app.py:362`, shown in #1; the pass-2 finder confirmed `App.__init__` does not register it. That puts policy in the shared layer and makes it depend on one concrete subclass to complete it. A subclass that kept main's dispatch, which checks `provide_automatic_options` on the matched rule, now matches the internal rule. That rule carries no such attribute, so the subclass falls through to `view_functions["_automatic_options"]`. Quart is not installed here, so the resulting failure is inferred, not executed.

> 🔧 **Fix:** The layer that adds the internal rule also guarantees its view exists. Alternatively, the rule is added only where the view is. Either way, an `App` subclass that does not opt in must keep its current OPTIONS behavior.

---

### 🟡 6 · `url_map` changes shape for every consumer, but only `flask routes` was adjusted

`src/flask/sansio/app.py:645` · Extensions and user code that walk `url_map`, such as OpenAPI generators, CORS helpers and sitemaps, now see the routes differently.

The user's rule is now built without OPTIONS, at `src/flask/sansio/app.py:645`:

```python
        rule_obj = self.url_rule_class(
            rule, methods=methods, endpoint=endpoint, **options
        )
```

The finders measured these differences:
- `rule.methods` for a GET route was `['GET','HEAD','OPTIONS']` on main and is `['GET','HEAD']` on this PR.
- `iter_rules()` gains an `_automatic_options` rule for every route, static included. On Werkzeug 3.1.9 (the installed version) it gains two for a path registered with both `@app.get` and `@app.post`.
- `url_for("api.thing", id=1, _method="OPTIONS")` built `/api/thing/1` on main and raises `BuildError` on this PR.
- `url_for("_automatic_options", id=1)` now builds `/api/thing/1`; which route's URL comes back depends on rule order.
- An app endpoint named `_automatic_options` now raises `AssertionError` on registration.

The diff needed to filter `_automatic_options` both in `cli.py` and in `tests/test_cli.py`. Every other consumer outside this repository will have to do the same.

> 🔧 **Fix:** Document the new `url_map` shape in `CHANGES.rst` as a behavior change, with what consumers must filter or check. Alternatively, keep `rule.methods`, `url_for(..., _method="OPTIONS")` and `iter_rules()` behaving as on main.

---

### 🟡 7 · The new routing has no test that fails without it

`src/flask/sansio/app.py` and `src/flask/cli.py` change. The added `test_options_view_args` passes on main too (run on the base tree: `1 passed`), so nothing pins the new dispatch. These cases have no test:

| Case | Input | Expected |
|---|---|---|
| explicit `provide_automatic_options=True` with OPTIONS in `methods` | `@app.route("/z", methods=["GET","OPTIONS"], provide_automatic_options=True)`, then OPTIONS `/z` | either main's automatic response (`Allow` set, view not called) or a documented change; today the view runs and `Allow` is missing |
| `required_methods = {"OPTIONS"}` on a view | view with that attribute, then OPTIONS | the decided behavior is asserted; main gave the automatic response, this PR calls the view |
| the same path registered twice | `@app.get("/d")` + `@app.post("/d")` | exactly one internal rule for `/d`, `Allow` lists all methods |
| `routes` run in-process | invoke `routes`, then OPTIONS a GET route | `rule.methods` unchanged, automatic `Allow` response |
| internal rule fails to register for a non-duplicate reason | a `url_rule_class` that rejects `methods={"OPTIONS"}` | the error surfaces at registration |
| host-matching static route | `host_matching=True, static_host="s.test"`, OPTIONS the static URL on that host | `200` with the `Allow` header |

> 🔧 **Fix:** Each row has a test that goes red against this diff's current behavior or with the change reverted, and the existing OPTIONS `Allow` tests in `tests/test_basic.py` and `tests/test_views.py` keep passing.
