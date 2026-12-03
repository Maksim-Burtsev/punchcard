## 🟠 Ship after #1, #2.

Findings #1 and #2 must be fixed before merge. Automatic OPTIONS requests no longer belong to the route they hit: blueprint hooks are skipped, and some requests redirect to an unrelated URL. #3–#7 can be fixed in this PR or filed.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | OPTIONS requests lose their endpoint, so blueprint hooks and endpoint-based checks stop running for them | `src/flask/sansio/app.py:660` |
| 2 | 🔴 BLOCKER | One shared endpoint for every OPTIONS rule makes Werkzeug redirect OPTIONS to another route | `src/flask/sansio/app.py:664` |
| 3 | 🟡 DESIGN | The sansio layer adds a rule whose view only the WSGI subclass registers | `src/flask/app.py:362` |
| 4 | 🟡 DESIGN | `flask routes` writes OPTIONS into the live rule's method set | `src/flask/cli.py:1078` |
| 5 | 🟡 DESIGN | `except Exception: pass` silently loses automatic OPTIONS, and the duplicate check it relies on doesn't exist in Werkzeug 3.1 | `src/flask/sansio/app.py:670` |
| 6 | 🔵 QUESTION | Views that already list OPTIONS now handle it themselves instead of getting the automatic response | `src/flask/sansio/app.py:630` |
| 7 | 🟡 DESIGN | The new tests pass with the change reverted, and the changed OPTIONS behavior is untested | `src/flask/sansio/app.py`, `src/flask/cli.py` |

---

### 🔴 1 · OPTIONS requests lose their endpoint, so blueprint hooks and endpoint-based checks stop running for them

`src/flask/sansio/app.py:660` · Any app that relies on blueprint `after_request`/`before_request`, blueprint error handlers or `request.endpoint` checks now gets a different preflight response.

The diff routes every automatic OPTIONS request to a sibling rule with the fixed endpoint `_automatic_options`:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",   # ← no blueprint prefix, not the user's endpoint
                        **options,
                    )
                )
```

`request.blueprints` comes from `request.endpoint`, so it is now empty. Every blueprint-scoped hook lookup then misses, for example the after-request loop in `src/flask/app.py:1403`:

```python
        for name in chain(ctx.request.blueprints, (None,)):
            if name in self.after_request_funcs:
```

I ran this against both trees: a blueprint `api` at `/api` with one GET view `items` at `/items`, plus a blueprint `after_request` that sets `Access-Control-Allow-Origin: *`.

```pycon
# main
>>> rv = app.test_client().options("/api/items"); rv.status_code, rv.headers.get("Access-Control-Allow-Origin")
(200, '*')
# this PR
>>> rv = app.test_client().options("/api/items"); rv.status_code, rv.headers.get("Access-Control-Allow-Origin")
(200, None)
```

The same probes showed three more effects:
- Blueprint `url_value_preprocessor`s and `before_request` hooks no longer run.
- A blueprint `errorhandler(401)` no longer handles an `abort(401)` raised during OPTIONS.
- A common app-level pattern, `before_request` that checks `view_functions[request.endpoint]` for a "public" marker, now returns 401 instead of 200 on a public view's preflight.

The PR description doesn't mention any of this.

> 🔧 **Fix:** During an automatic OPTIONS request, `request.endpoint`, `request.blueprint(s)` and `request.url_rule` still identify the user's route, so blueprint hooks and error handlers run as before. The existing allowed-methods response stays unchanged.

---

### 🔴 2 · One shared endpoint for every OPTIONS rule makes Werkzeug redirect OPTIONS to another route

`src/flask/sansio/app.py:664` · OPTIONS requests to one route can get a 308 redirect to a different route that has `defaults=`.

Every internal rule is created with the same endpoint, and it copies the user's `defaults`:

```python
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",   # ← every route's OPTIONS rule shares one endpoint
                        **options,                       # ← including the user's defaults
```

Werkzeug treats rules with the same endpoint as variants of one route. `MapAdapter.get_default_redirect` (`werkzeug/routing/map.py:730`) redirects to any earlier same-endpoint rule that "provides defaults for" the matched one:

```python
        for r in self.map._rules_by_endpoint[rule.endpoint]:
            # every rule that comes after this one, including ourself
            # has a lower priority for the defaults.  We order the ones
            # with the highest priority up for building.
            if r is rule:
                break
            if r.provides_defaults_for(rule) and r.suitable_for(values, method):
```

I ran this against both trees with `@app.get("/users/", defaults={"page": 1})` on view `users` and `@app.get("/posts/<int:page>")` on view `posts`:

```pycon
# main
>>> c.get("/posts/1").status_code, c.options("/posts/1").status_code
(200, 200)
# this PR
>>> c.get("/posts/1").status_code, c.options("/posts/1").status_code
(200, 308)
>>> c.options("/posts/1").headers["Location"]
'http://localhost/users/'
```

The same shared bucket also makes `url_for("_automatic_options", ...)` build a URL. Separately, because the user's rule no longer lists OPTIONS, `url_for(endpoint, _method="OPTIONS")` now raises `BuildError`.

> 🔧 **Fix:** No internal OPTIONS rule takes part in Werkzeug's default-redirect or build logic for another route. GET, OPTIONS and `url_for` of every user endpoint behave as on main.

---

### 🟡 3 · The sansio layer adds a rule whose view only the WSGI subclass registers

`src/flask/app.py:362` · Any `flask.sansio.App` subclass other than `Flask` now has `_automatic_options` rules with no view behind them, so its OPTIONS dispatch fails.

The rule comes from the shared, transport-neutral `App.add_url_rule` (finding #1). Its view is registered only in `Flask.__init__`:

```python
        self.view_functions["_automatic_options"] = _options_view
```

Before this change, the sansio layer only recorded `provide_automatic_options` on the rule and left dispatch to the subclass. Now it decides how dispatch happens but leaves the matching half to each subclass. A finder built a minimal `App` subclass that keeps the old dispatch. On main, OPTIONS matched endpoint `index` and returned the automatic response. With this PR it matched `_automatic_options`, whose rule has no `provide_automatic_options` attribute, and dispatch raised `KeyError: '_automatic_options'`.

> 🔧 **Fix:** The layer that adds the internal rule also guarantees its handler, or the internal rule moves into `Flask`. Either way, a sansio subclass that dispatches the main-branch way still answers OPTIONS.

---

### 🟡 4 · `flask routes` writes OPTIONS into the live rule's method set

`src/flask/cli.py:1078` · After `flask routes` runs in a process that also serves requests (the CLI test runner, embedded use), OPTIONS reaches the user's view instead of the automatic response.

The display code aliases the rule's own set and then adds to it:

```python
        methods = rule.methods or set()

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")   # ← mutates Rule.methods, which the matcher reads at match time
```

A finder ran `routes_command` through `app.test_cli_runner()` and then sent OPTIONS:
- On main, the rule's methods stayed `['GET', 'HEAD']` and the response was empty, with `Allow: OPTIONS, HEAD, GET`.
- With this PR, the methods became `['GET', 'HEAD', 'OPTIONS']`, and OPTIONS returned the view body with no `Allow` header.

`TestRoutes.test_all_methods` already calls the command twice on one app, but it never checks the rule afterwards.

> 🔧 **Fix:** Rendering the routes table doesn't change any rule in `url_map`. `--all-methods` still shows OPTIONS for routes that have automatic options.

---

### 🟡 5 · `except Exception: pass` silently loses automatic OPTIONS, and the duplicate check it relies on doesn't exist in Werkzeug 3.1

`src/flask/sansio/app.py:670` · When the internal rule fails to build, the route answers OPTIONS with 405, while the main rule still claims `provide_automatic_options=True`.

The handler swallows everything:

```python
            except Exception:
                pass
```

The PR description says this catch is temporary and depends on Werkzeug's duplicate check. The installed Werkzeug 3.1.9 has no such check: `Map.add` only appends. So today the catch dedupes nothing, and two routes on one path add two identical OPTIONS rules. The only thing it does catch is real failures. A finder used a custom `url_rule_class` that requires GET in `methods`: OPTIONS returned 200 on main and 405 with this PR, with no error raised.

> 🔧 **Fix:** A failure to add the internal rule reaches the developer at registration time. Only the specific "rule already exists" case is tolerated, and multiple routes on one path keep working.

---

### 🔵 6 · Views that already list OPTIONS now handle it themselves instead of getting the automatic response

`src/flask/sansio/app.py:630` · Is it intended that an OPTIONS from `required_methods`, or an explicit `provide_automatic_options=True` combined with OPTIONS in `methods`, now sends OPTIONS to the user's view?

The diff now merges `required_methods` before computing the default:

```python
        methods = {item.upper() for item in methods}
        # Methods that should always be added
        methods |= set(getattr(view_func, "required_methods", ()))

        if provide_automatic_options is None:
            provide_automatic_options = getattr(
                view_func, "provide_automatic_options", None
            )

            if provide_automatic_options is None:
                provide_automatic_options = (
                    "OPTIONS" not in methods   # ← now sees required_methods
                    and self.config["PROVIDE_AUTOMATIC_OPTIONS"]
                )
```

On main, `required_methods` was merged after this check. The old dispatch branch also answered OPTIONS automatically whenever the flag was True. A finder's probe for both cases gave `200 b''` with `Allow: GET, HEAD, OPTIONS` on main. With this PR it gave `200 b'VIEW-A'` and `200 b'VIEW-B'` with no `Allow` header. The PR describes the change as moving the mechanism, not changing who wins.

> 🔧 **Fix:** Either keep main's precedence for these two cases, or state the new precedence in the changelog with a test for each.

---

### 🟡 7 · The new tests pass with the change reverted, and the changed OPTIONS behavior is untested

`src/flask/sansio/app.py` and `src/flask/cli.py` change. `test_options_view_args` and the edited `test_all_methods` both pass when run against main's `src`, so neither pins this change. No test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| blueprint hooks on automatic OPTIONS | blueprint route with `after_request` setting a header, `OPTIONS` to it | header present; `request.endpoint`/`request.blueprint` are the blueprint's |
| endpoint-based app hook on OPTIONS | `before_request` reading `request.endpoint`, `OPTIONS` to a route | sees the user's endpoint |
| `defaults=` on another route | `/users/` with `defaults={"page": 1}`, `/posts/<int:page>`, `OPTIONS /posts/1` | 200 with `Allow`, no redirect |
| `routes` leaves rules unchanged | run `routes` via the CLI runner, then `OPTIONS` | `rule.methods` unchanged; automatic response, view not called |
| internal rule fails to build | custom `url_rule_class` that rejects `methods={"OPTIONS"}` | error at registration, not a silent 405 |
| `required_methods=["OPTIONS"]` / explicit flag plus OPTIONS in `methods` | `OPTIONS` to such a view | whichever precedence #6 settles on |

> 🔧 **Fix:** Each row has a test that fails on the changed code it covers. The existing `test_options_*` and `TestRoutes` tests keep passing.
