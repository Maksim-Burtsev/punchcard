## 🟠 Ship after #1, #2, #3.

Findings #1–#3 must be fixed before merge. All three are routing regressions: OPTIONS requests now go to the wrong place, or skip their blueprint's hooks. #4–#6 change documented contracts and the layer boundary and can follow, and #7 lists the missing tests.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | OPTIONS requests lose their endpoint, so blueprint hooks (including CORS headers) no longer run | `src/flask/sansio/app.py:660` |
| 2 | 🔴 BLOCKER | A shared endpoint makes Werkzeug redirect OPTIONS requests to another view's URL | `src/flask/sansio/app.py:660` |
| 3 | 🔴 BLOCKER | `flask routes` writes OPTIONS into the live rule, and later OPTIONS requests reach the user's view | `src/flask/cli.py:1078` |
| 4 | 🟡 DESIGN | `required_methods = ["OPTIONS"]` now silently turns automatic OPTIONS off | `src/flask/sansio/app.py:630` |
| 5 | 🟡 DESIGN | OPTIONS is gone from each route's own rule, and nothing documents it | `src/flask/sansio/app.py:645` |
| 6 | 🟡 DESIGN | The sans-IO layer now emits an endpoint that only `Flask` knows how to serve | `src/flask/sansio/app.py:660` |
| 7 | 🟡 DESIGN | The routing move has no test that fails without it | `src/flask/sansio/app.py`, `src/flask/cli.py` |

---

### 🔴 1 · OPTIONS requests lose their endpoint, so blueprint hooks (including CORS headers) no longer run

`src/flask/sansio/app.py:660` · Any app whose blueprint hooks or endpoint checks must apply to preflight requests now gets OPTIONS responses that skip them.

Every route's automatic OPTIONS rule is registered under one global endpoint name. The blueprint prefix (`bp.x`) is dropped:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",   # ← same name for every route, blueprint or not
                        **options,
                    )
                )
```

`Request.blueprint` is derived from the endpoint name, so on OPTIONS it is now `None`. Flask then selects no blueprint `url_value_preprocessor`, `before_request` or `after_request` functions. This is `src/flask/wrappers.py:173`:

```python
        endpoint = self.endpoint

        if endpoint is not None and "." in endpoint:
            return endpoint.rpartition(".")[0]
```

In the probe, a blueprint registered at `/bp` serves `GET /x`, and its `after_request` sets `Access-Control-Allow-Origin: *`. Calling `app.test_client().options("/bp/x")` gave:

```pycon
# main
1 200 *
# this PR
1 200 None
```

Pass 1 also showed the same effect at app level. An app `before_request` that exempts endpoint `api` from an auth check returns 403 on `OPTIONS /api` with this PR, where main returned 200. The reason is that `request.endpoint` is now `_automatic_options`.

> 🔧 **Fix:** an OPTIONS request answered automatically must keep the route's own endpoint and blueprint, so that `request.endpoint`, `request.blueprint` and every blueprint hook behave as they do on main. Each route must still get one automatic response with the full `Allow` set.

---

### 🔴 2 · A shared endpoint makes Werkzeug redirect OPTIONS requests to another view's URL

`src/flask/sansio/app.py:660` · Any app that uses `defaults=` on two views whose URL arguments have the same names now sends OPTIONS clients to the wrong view's URL.

Werkzeug's default-redirect logic searches the rules registered under the matched rule's endpoint. It assumes that an endpoint means a single view (`werkzeug/routing/map.py:717`, Werkzeug 3.1.9):

```python
    def get_default_redirect(
        ...
        for r in self.map._rules_by_endpoint[rule.endpoint]:   # ← now every view's OPTIONS rule
            ...
            if r.provides_defaults_for(rule) and r.suitable_for(values, method):
                values.update(r.defaults)  # type: ignore
                domain_part, path = r.build(values)  # type: ignore
                return self.make_redirect_url(path, query_args, domain_part=domain_part)
```

`Rule.provides_defaults_for` (`werkzeug/routing/rules.py:855`) only compares endpoint and argument names. Every OPTIONS rule now carries `_automatic_options`, so `/users/` with `defaults={"page": 1}` counts as the defaults provider for `/posts/page/<int:page>`. The probe registers `/users/` + `/users/page/<int:page>` and `/posts/` + `/posts/page/<int:page>`, then reads `Location` for `/posts/page/1`:

```pycon
# main
2 GET http://localhost/posts/
2 OPTIONS http://localhost/posts/
# this PR
2 GET http://localhost/posts/
2 OPTIONS http://localhost/users/
```

> 🔧 **Fix:** the automatic OPTIONS rule must be redirect-equivalent to its own route: an OPTIONS request redirects wherever a GET to the same URL would. GET redirects must stay as they are.

---

### 🔴 3 · `flask routes` writes OPTIONS into the live rule, and later OPTIONS requests reach the user's view

`src/flask/cli.py:1078` · Any process that runs `routes` in-process (`CliRunner` in a test suite, a shell, a management script) changes how its app answers OPTIONS from then on.

The command takes the rule's own `methods` set rather than a copy, and adds to it:

```python
        methods = rule.methods or set()

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")   # ← mutates Rule.methods, which the matcher reads
```

After that, the user's rule matches OPTIONS directly, ahead of the `_automatic_options` sibling. `dispatch_request` no longer checks the flag, so the user's view runs. The probe registers `@app.post("/p")`, runs `routes_command` through `app.test_cli_runner()`, then sends `OPTIONS /p`:

```pycon
# main
3 before ['OPTIONS', 'POST']
3 after ['OPTIONS', 'POST']
3 OPTIONS b'' POST, OPTIONS
# this PR
3 before ['POST']
3 after ['OPTIONS', 'POST']
3 OPTIONS b'view' None
```

> 🔧 **Fix:** listing routes must never change the url_map it reads. After `routes` runs, `OPTIONS /p` still returns the automatic response with `Allow: POST, OPTIONS`.

---

### 🟡 4 · `required_methods = ["OPTIONS"]` now silently turns automatic OPTIONS off

`src/flask/sansio/app.py:630` · A view or decorator that declares `required_methods = ["OPTIONS"]` now has its own body served on OPTIONS, where main served the automatic response.

The diff merges `required_methods` into `methods` before the default for `provide_automatic_options` is computed. On main they were added afterwards, so they could not affect that decision:

```python
        methods = {item.upper() for item in methods}
        # Methods that should always be added
        methods |= set(getattr(view_func, "required_methods", ()))   # ← now precedes the check below

        if provide_automatic_options is None:
            ...
            if provide_automatic_options is None:
                provide_automatic_options = (
                    "OPTIONS" not in methods
```

The probe sets `r2.required_methods = ["OPTIONS"]` on a plain GET view registered at `/r2`, then sends `OPTIONS /r2`:

```pycon
# main
5 b'' GET, HEAD, OPTIONS
# this PR
5 b'view' None
```

The PR description presents the change as moving the OPTIONS handling from dispatch into routing, and does not mention this reordering. If the new semantics are intended, they need a changelog entry. Otherwise, restore the old order.

> 🔧 **Fix:** `required_methods` only adds methods and has no say in whether OPTIONS is automatic, as on main. If that decision is deliberately changed, it needs a CHANGES entry and a test.

---

### 🟡 5 · OPTIONS is gone from each route's own rule, and nothing documents it

`src/flask/sansio/app.py:645` · Code that introspects `rule.methods`, or builds URLs with `url_for(..., _method="OPTIONS")`, breaks after upgrading, and no CHANGES entry warns about it.

The user's rule is now built from `methods` alone. OPTIONS lives only on the sibling `_automatic_options` rule:

```python
        rule_obj = self.url_rule_class(
            rule, methods=methods, endpoint=endpoint, **options
        )
```

In the probe, `@app.get("/g")` followed by `url_for("g", _method="OPTIONS")` inside a request context printed:

```pycon
# main
4 /g
# this PR
4 BuildError
```

`docs/api.rst:634` still says that "``OPTIONS`` is implicitly added and handled by the standard request handling". The diff does not touch `CHANGES.rst`.

> 🔧 **Fix:** either each route's own rule still reports OPTIONS for building and introspection, or the API docs and changelog state the new contract. `url_for` with a GET `_method` must keep working either way.

---

### 🟡 6 · The sans-IO layer now emits an endpoint that only `Flask` knows how to serve

`src/flask/sansio/app.py:660` · Alternative implementations built on `sansio.App`, such as Quart, inherit rules for `_automatic_options` but not the view behind them.

The sans-IO layer adds the rule unconditionally, as shown in #1. The view for that endpoint is registered only in the IO-side subclass, `src/flask/app.py:362`:

```python
        self.view_functions["_automatic_options"] = _options_view
```

`src/flask/sansio/README.md` describes this folder as code "used by alternative Flask implementations, for example Quart". Any such subclass that keeps its own `dispatch_request` now matches OPTIONS to an endpoint missing from its `view_functions`. Its old `provide_automatic_options` check no longer runs either, because the matched rule lacks that attribute. This was traced by reading only; Quart is not installed here.

> 🔧 **Fix:** the layer that adds the `_automatic_options` rule must also guarantee it can be served, or leave it to the subclass. Every `sansio.App` subclass must still answer OPTIONS automatically.

---

### 🟡 7 · The routing move has no test that fails without it

`src/flask/sansio/app.py` and `src/flask/cli.py` change, and no test covers these cases. The new `test_options_view_args` and the edited `TestRoutes` tests were run against main's source, and all 8 passed. So none of them pins this change.

| Case | Input | Expected |
|---|---|---|
| `required_methods` containing OPTIONS | a view with `required_methods = ["OPTIONS"]` at `/r2`, then `OPTIONS /r2` | the response that #4 decides on, asserted explicitly |
| building a URL for OPTIONS | `url_for("g", _method="OPTIONS")` for a GET route | builds `/g`, or the documented replacement behavior |
| `routes` hides the internal endpoint | `flask routes --all-methods` | no row has endpoint `_automatic_options`, and each auto-options route lists OPTIONS |
| repeated registration on one URL | `@app.get("/x")`, `@app.post("/x")` | `OPTIONS /x` returns `Allow` with GET, HEAD, POST, OPTIONS, and the count of internal rules is asserted |

> 🔧 **Fix:** each row has a test that goes red when the routing move is reverted. `test_options_view_args` and the existing OPTIONS tests in `test_basic.py` and `test_views.py` stay in place.
