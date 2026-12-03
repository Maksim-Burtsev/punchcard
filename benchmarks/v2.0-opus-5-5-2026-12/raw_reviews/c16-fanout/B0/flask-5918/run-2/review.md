## 🟠 Ship after #1…#4.

Fix #1 to #4 before merging: each one changes what an existing app sends back for OPTIONS. #5 to #7 cost more on every later change and should be fixed in this PR or tracked separately.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | OPTIONS requests on blueprint routes stop running the blueprint's hooks | `src/flask/app.py:1625` |
| 2 | 🔴 BLOCKER | One shared `_automatic_options` endpoint lets Werkzeug redirect OPTIONS to an unrelated route | `src/flask/sansio/app.py:663` |
| 3 | 🔴 BLOCKER | The automatic OPTIONS response no longer wins when the view also accepts OPTIONS | `src/flask/sansio/app.py:632` |
| 4 | 🔴 BLOCKER | `flask routes` writes OPTIONS into the live rules, which reroutes later requests | `src/flask/cli.py:1078` |
| 5 | 🟡 DESIGN | The sansio layer adds a rule whose view only the `Flask` subclass registers | `src/flask/app.py:362` |
| 6 | 🟡 DESIGN | `url_map` changes its public shape, and only `flask routes` was updated | `src/flask/cli.py:1075` |
| 7 | 🟡 DESIGN | `except Exception: pass` turns a failed OPTIONS rule into a silent 405 | `src/flask/sansio/app.py:660` |

---

### 🔴 1 · OPTIONS requests on blueprint routes stop running the blueprint's hooks

`src/flask/app.py:1625` · A blueprint that adds CORS headers in `after_request` stops sending them on preflight requests, so browsers reject the cross-origin call that follows.

An OPTIONS request now matches the internal rule. That makes `request.endpoint` equal `_automatic_options` and `request.blueprint` equal `None`, and the view that answers knows nothing about the route:

```python
def _options_view(**_: t.Any) -> Response:
    ctx = app_ctx._get_current_object()
    return ctx.app.make_default_options_response(ctx)
```

Flask picks which `before_request`, `after_request`, `url_value_preprocessor` and error handlers to run from `request.blueprints`, so all the blueprint-scoped ones are skipped. Code that checks `request.endpoint`, such as an exemption list, also sees the internal name. The test app has a blueprint `api` with a GET route `/items` and an `after_request` that sets `Access-Control-Allow-Origin: *`; `c` is its test client:

```pycon
# main
>>> r = c.options("/items"); r.status_code, r.headers.get("Access-Control-Allow-Origin")
(200, '*')
# this PR
>>> r = c.options("/items"); r.status_code, r.headers.get("Access-Control-Allow-Origin")
(200, None)
```

> 🔧 **Fix:** An automatic OPTIONS request must keep the matched route's endpoint and blueprint, so blueprint hooks run as before. Add a test with a blueprint `after_request` header on an OPTIONS request.

---

### 🔴 2 · One shared `_automatic_options` endpoint lets Werkzeug redirect OPTIONS to an unrelated route

`src/flask/sansio/app.py:663` · An OPTIONS request (including a CORS preflight, which never follows redirects) can get a 308 to a different route's URL instead of a 200 with an `Allow` header.

Every route with automatic options now adds a rule under the same endpoint name:

```python
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",
                        **options,
```

Werkzeug treats rules that share an endpoint as alternative URLs for the same view. `Rule.provides_defaults_for` only compares the endpoint and the argument names. So a route with `defaults` (here `/page/` with `defaults={"page": 1}`) is treated as the default URL for any other route with a `page` argument (here `/post/<int:page>`), and `MapAdapter.get_default_redirect` sends the request there. GET on `/post/1` returns 200 in both versions; only OPTIONS diverges:

```pycon
# main
>>> r = c.options("/post/1"); r.status_code, r.headers.get("Location")
(200, None)
# this PR
>>> r = c.options("/post/1"); r.status_code, r.headers.get("Location")
(308, 'http://localhost/page/')
```

> 🔧 **Fix:** An automatic OPTIONS rule must never be grouped with another route's rules for defaults redirects or URL building. Add a test where a route with `defaults` and an unrelated route share an argument name.

---

### 🔴 3 · The automatic OPTIONS response no longer wins when the view also accepts OPTIONS

`src/flask/sansio/app.py:632` · Views that both list OPTIONS and set `provide_automatic_options=True` now handle OPTIONS themselves, and the response has no `Allow` header.

On main, a `provide_automatic_options` check in `dispatch_request` (`src/flask/app.py:986` on base) answered OPTIONS before any view ran. Now matching decides. The user's rule accepts OPTIONS and was added before the internal rule, so it wins. The diff also moves the merge of `required_methods` above the default decision:

```python
        methods |= set(getattr(view_func, "required_methods", ()))

        if provide_automatic_options is None:
            provide_automatic_options = getattr(
                view_func, "provide_automatic_options", None
            )

            if provide_automatic_options is None:
                provide_automatic_options = (
                    "OPTIONS" not in methods
```

As a result, a view whose `required_methods` contains OPTIONS now defaults to `provide_automatic_options=False`; on main it got the automatic response. The probe app has `@app.route("/explicit", methods=["GET", "OPTIONS"], provide_automatic_options=True)` returning `"user view"`:

```pycon
# main
>>> r = c.options("/explicit"); r.data, r.headers.get("Allow")
(b'', 'GET, OPTIONS, HEAD')
# this PR
>>> r = c.options("/explicit"); r.data, r.headers.get("Allow")
(b'user view', None)
```

> 🔧 **Fix:** `provide_automatic_options=True` must still take priority over a view that accepts OPTIONS, and the default must again be decided before `required_methods` is merged in. Add tests for both cases.

---

### 🔴 4 · `flask routes` writes OPTIONS into the live rules, which reroutes later requests

`src/flask/cli.py:1078` · After `flask routes` runs in the same process (for example a `CliRunner` test followed by test-client calls), OPTIONS requests go to the user's view instead of the automatic response.

`rule.methods` is the rule's own set, and the display code adds to it directly:

```python
        methods = rule.methods or set()

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")
```

Werkzeug's matcher reads `rule.methods` on every request. Once OPTIONS is in it, the user's rule matches before the internal one. Here `/m` accepts GET and POST and returns `"user m"`, and the command was run through `CliRunner` between app setup and the request:

```pycon
# main
>>> r = c.options("/m"); r.data, r.headers.get("Allow")
(b'', 'GET, OPTIONS, POST, HEAD')
# this PR
>>> r = c.options("/m"); r.data, r.headers.get("Allow")
(b'user m', None)
```

> 🔧 **Fix:** The routes command must not change any rule in `url_map`. Add a test that runs `routes` and then sends OPTIONS and gets the automatic response.

---

### 🟡 5 · The sansio layer adds a rule whose view only the `Flask` subclass registers

`src/flask/app.py:362` · Any other subclass of `flask.sansio.app.App` (Quart is the known one) gets `_automatic_options` rules with no view behind them, so an OPTIONS request ends in a `KeyError` and a 500.

`App.add_url_rule` in `sansio/app.py` adds the internal rule for every route. The view for it is registered only in `Flask.__init__`:

```python
        self.view_functions["_automatic_options"] = _options_view
```

The user's own rule also no longer lists OPTIONS, so a subclass that keeps the old check in its own `dispatch_request` cannot fall back to it. The demonstration used a minimal `App` subclass whose dispatch copies main's check, not Quart itself (Quart isn't installed here). On main it returned `auto-options`; on this PR it raised `KeyError '_automatic_options'`.

> 🔧 **Fix:** The layer that adds the `_automatic_options` rule must also make sure its handler exists, or document it as a requirement for subclasses. Confirm with Quart's maintainers before release.

---

### 🟡 6 · `url_map` changes its public shape, and only `flask routes` was updated

`src/flask/cli.py:1075` · Tools that walk `url_map`, such as sitemap and OpenAPI generators or tests that count rules, now see one extra `_automatic_options` rule per route and user rules without OPTIONS.

This PR updates the CLI and its own test to filter out the new rows:

```python
        if rule.endpoint == "_automatic_options":
            continue
```

Every other consumer gets the new shape without warning. A probe app's rule count went from 4 to 7. `url_for("y", _method="OPTIONS")` returned `/y` on main and now raises `BuildError ... Did you mean to use methods ['GET', 'HEAD']?`. `url_for("_automatic_options")` now builds a URL taken from whichever route was registered first.

> 🔧 **Fix:** Either keep the internal rules out of what `url_map` users can see and build, or document the new shape in CHANGES as a breaking change. Keep `url_for(endpoint, _method="OPTIONS")` working for routes with automatic options.

---

### 🟡 7 · `except Exception: pass` turns a failed OPTIONS rule into a silent 405

`src/flask/sansio/app.py:660` · If the second rule can't be built, for example because a custom `url_rule_class` rejects it, the route quietly answers OPTIONS with 405 while `flask routes` still lists OPTIONS for it.

The handler swallows every error, not just the duplicate-rule case the description mentions:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",
                        **options,
                    )
                )
            except Exception:
                pass
```

With Werkzeug 3.1.9, `Map.add` doesn't raise on duplicates. Narrowing the handler to `ZeroDivisionError` still passed every `options`/`static` test in `test_basic.py`, `test_views.py` and `test_blueprints.py`, so the only errors this branch catches today are real ones. With a `Rule` subclass that refuses the internal endpoint, OPTIONS returned 200 on main and 405 on this PR. The display code at `cli.py:1080` still adds OPTIONS for that route because it reads `provide_automatic_options` from the user rule.

> 🔧 **Fix:** Only an expected duplicate may be ignored. Any other failure to add the OPTIONS rule must reach whoever registered the route.

---

Each case was run against both the base and head commits in throwaway worktrees, which have been removed; your checkout wasn't touched.
