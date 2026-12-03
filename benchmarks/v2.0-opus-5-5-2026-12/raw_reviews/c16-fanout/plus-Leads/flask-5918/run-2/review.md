## 🟠 Ship after #1, #2, #3.

Findings #1–#3 must be fixed before merge. All three come from OPTIONS now matching one shared synthetic route, and each one makes a real request return a different response than it does on main. #4–#6 can follow, #7 needs an answer from the author, and #8 lists the missing tests.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | OPTIONS on one route redirects to an unrelated route's URL | `src/flask/sansio/app.py:660` |
| 2 | 🔴 BLOCKER | Blueprint hooks no longer run on OPTIONS, so auth and CORS hooks are skipped | `src/flask/wrappers.py:173` |
| 3 | 🔴 BLOCKER | `flask routes` rewrites the live rule's methods and changes how OPTIONS is dispatched | `src/flask/cli.py:1078` |
| 4 | 🟡 DESIGN | The sans-IO layer adds a route that only the WSGI `Flask` class can serve | `src/flask/app.py:362` |
| 5 | 🟡 DESIGN | A route's own rule no longer lists OPTIONS, which breaks `url_for(..., _method="OPTIONS")` | `src/flask/sansio/app.py:645` |
| 6 | 🟡 DESIGN | `except Exception: pass` turns any rule-construction error into a silent 405 | `src/flask/sansio/app.py:660` |
| 7 | 🔵 QUESTION | `required_methods=["OPTIONS"]` now turns automatic OPTIONS off | `src/flask/sansio/app.py:632` |
| 8 | 🟡 DESIGN | The dispatch move has no test that fails on main | `tests/test_basic.py` |

---

### 🔴 1 · OPTIONS on one route redirects to an unrelated route's URL

`src/flask/sansio/app.py:660` · A CORS preflight to one URL can now get a 308 redirect to a different resource. This happens whenever any other route has `defaults` and URL arguments with the same names, or is an `alias=True` rule.

Every route with automatic OPTIONS now gets a second rule. All of these rules share one endpoint, and each one carries the route's `**options`, including `defaults`:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",   # ← one endpoint for every route in the app
                        **options,                       # ← carries each route's `defaults`
                    )
                )
```

Werkzeug treats the endpoint as the identity of a group of rules. Its default-redirect check in `werkzeug/routing/rules.py:860` considers any rule with the same endpoint and argument names a "canonical" version of the matched rule:

```python
        return bool(
            not self.build_only
            and self.defaults
            and self.endpoint == rule.endpoint   # ← now true across unrelated routes
            and self != rule
            and self.arguments == rule.arguments
        )
```

I ran the same input against both trees. The app has `/users/` with `defaults={"page": 1}` and an unrelated `/posts/<int:page>`, and the request is `OPTIONS /posts/1`:

```pycon
# main
>>> r = app.test_client().options("/posts/1"); r.status_code, r.headers.get("Location")
(200, None)
# this PR
>>> r = app.test_client().options("/posts/1"); r.status_code, r.headers.get("Location")
(308, 'http://localhost/users/')
```

The alias redirect goes through the same endpoint. The finders showed `OPTIONS /old` redirecting to `/zzz` (an unrelated route) instead of `/new`, and blueprint `url_defaults` produce the same cross-route redirect. GET is unaffected in every case.

> 🔧 **Fix:** The internal OPTIONS rule for a URL must never be grouped by endpoint with another route's rules. An OPTIONS request to a route with `defaults`, an alias, or blueprint `url_defaults` must redirect exactly where its GET does, or not at all.

---

### 🔴 2 · Blueprint hooks no longer run on OPTIONS, so auth and CORS hooks are skipped

`src/flask/wrappers.py:173` · A blueprint's `before_request`, `after_request`, URL value preprocessors and error handlers no longer run for OPTIONS requests. Auth checks are bypassed, and CORS headers that a blueprint hook adds disappear from preflight responses.

Flask works out the request's blueprint from the matched endpoint, in `Request.blueprint` at `src/flask/wrappers.py:173`:

```python
        endpoint = self.endpoint

        if endpoint is not None and "." in endpoint:
            return endpoint.rpartition(".")[0]
```

The matched endpoint for OPTIONS is now always `_automatic_options`, which has no dot, so `request.blueprint` is `None`. Every hook registry keyed by blueprint is skipped. I ran an `admin` blueprint whose `before_request` aborts with 403, requesting `GET /admin/users` and then `OPTIONS /admin/users`:

```pycon
# main
>>> c.get("/admin/users").status_code, c.options("/admin/users").status_code
(403, 403)
# this PR
>>> c.get("/admin/users").status_code, c.options("/admin/users").status_code
(403, 200)
```

The finders also showed that a blueprint `after_request` header (`X-BP-CORS`) is present on main and missing on this PR. App-level hooks and `dispatch_request` overrides now see `request.endpoint == "_automatic_options"` instead of the route's endpoint.

> 🔧 **Fix:** An OPTIONS request must be attributed to the matched route's own endpoint and blueprint, so the same before, after, preprocessor and error-handler chain runs as on main. Non-blueprint routes must keep answering OPTIONS automatically.

---

### 🔴 3 · `flask routes` rewrites the live rule's methods and changes how OPTIONS is dispatched

`src/flask/cli.py:1078` · Running `flask routes` in the same process as the app (for example through a test CLI runner) adds OPTIONS to the real rule. After that, OPTIONS requests reach the user's view instead of the automatic response, with no `Allow` header.

The diff assigns the rule's own `methods` set and then adds to it in place, in `routes_command` at `src/flask/cli.py:1078`:

```python
        methods = rule.methods or set()          # ← the live set, not a copy

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")               # ← mutates the URL map's rule
```

I ran an app with `/v` returning `"VIEW"`, invoked `routes_command`, and then requested `OPTIONS /v`:

```pycon
# main
>>> r = app.test_client().options("/v"); r.status_code, r.data, r.headers.get("Allow")
(200, b'', 'HEAD, OPTIONS, GET')
# this PR
>>> r = app.test_client().options("/v"); r.status_code, r.data, r.headers.get("Allow")
(200, b'VIEW', None)
```

The edited `test_all_methods` cannot catch this, because its second invocation passes `--all-methods`, which shows OPTIONS either way.

> 🔧 **Fix:** `flask routes` must leave every rule in `url_map` unchanged. A route with automatic OPTIONS must still list OPTIONS under `--all-methods`.

---

### 🟡 4 · The sans-IO layer adds a route that only the WSGI `Flask` class can serve

`src/flask/app.py:362` · Other implementations built on `flask.sansio.App`, such as Quart, inherit an `_automatic_options` rule for every route but no view for it. Their OPTIONS handling breaks on upgrade.

`src/flask/sansio/README.md` describes the shared layer's contract:

```markdown
This folder contains code that can be used by alternative Flask
implementations, for example Quart.
```

The rule is added in the shared `App.add_url_rule` (`src/flask/sansio/app.py:660`, shown in #1). The view it points to is registered only in the WSGI subclass, in `Flask.__init__` at `src/flask/app.py:362`:

```python
        self.view_functions["_automatic_options"] = _options_view
```

A finder confirmed that a sans-IO subclass ends up with the `('/j', '_automatic_options', ['OPTIONS'])` rule and no matching view. The route's own rule also no longer lists OPTIONS, so a dispatcher that still checks `provide_automatic_options` on the matched rule can only match the internal rule. Quart isn't installed in the venv, so I traced the downstream failure by reading, not by running it.

> 🔧 **Fix:** Whatever layer adds the internal OPTIONS rule must also guarantee that something can serve it, so every `App` subclass answers OPTIONS without registering a Flask-private endpoint itself.

---

### 🟡 5 · A route's own rule no longer lists OPTIONS, which breaks `url_for(..., _method="OPTIONS")`

`src/flask/sansio/app.py:645` · `rule.methods` is a public shape that `url_for`, `request.url_rule.methods`, extensions and API-doc generators read. It changes here with no notice to those consumers.

The diff builds the route's rule without OPTIONS, at `src/flask/sansio/app.py:645`:

```python
        rule_obj = self.url_rule_class(
            rule, methods=methods, endpoint=endpoint, **options
        )
```

A finder ran `url_for("a", x=1, _method="OPTIONS")`. On main it returns `/a/1`. On this PR it raises `BuildError ... Did you mean to use methods ['GET', 'HEAD']?`, while `url_for("_automatic_options")` now builds some arbitrary route's URL. The PR fixes this up for one consumer only: `flask routes` adds OPTIONS back (see #3). Every consumer outside the repository sees the new shape.

> 🔧 **Fix:** Either a route's own rule keeps advertising OPTIONS when automatic OPTIONS is on, or the change is announced in the changelog as a breaking change to `rule.methods`. In both cases `url_for(endpoint, _method="OPTIONS")` keeps building for such routes.

---

### 🟡 6 · `except Exception: pass` turns any rule-construction error into a silent 405

`src/flask/sansio/app.py:660` · With a custom `url_rule_class` that rejects the internal rule, OPTIONS quietly becomes 405 and nothing is reported at registration time.

The description says this catch is meant for Werkzeug 3.2's duplicate-rule error. The installed Werkzeug 3.1.9 has no such check: `Map.add` just appends, which matches the description's own "nothing breaks if the rule is added multiple times". So in this version the catch can only swallow genuine errors (snippet in #1, lines 661–671). A finder registered a `Rule` subclass that asserts its endpoint is on an allowlist. OPTIONS returned `200` with `Allow: HEAD, OPTIONS, GET` on main and `405` with `Allow: GET, HEAD` on this PR, with no exception raised anywhere.

> 🔧 **Fix:** Only the duplicate-rule condition may be absorbed. Any other error building or adding the internal rule must reach the caller of `add_url_rule`.

---

### 🔵 7 · `required_methods=["OPTIONS"]` now turns automatic OPTIONS off

`src/flask/sansio/app.py:632` · This reorder changes behavior, and neither the description nor the changelog mentions it.

The diff now merges `required_methods` into `methods` before `provide_automatic_options` is computed from `"OPTIONS" not in methods`, at `src/flask/sansio/app.py:632`:

```python
        methods |= set(getattr(view_func, "required_methods", ()))
```

A finder ran a view with `required_methods = ["OPTIONS"]`. On main, `OPTIONS /r` returns the automatic response (`b''`, `Allow: GET, HEAD, OPTIONS`). On this PR it calls the view (`b'VIEW:OPTIONS'`, no `Allow` header). The new behavior is arguably more sensible, but it arrives inside a change described as "the same behavior, dispatched differently".

> 🔧 **Fix:** Either restore main's behavior for `required_methods` that include OPTIONS, or state the change in the description and changelog and pin it with a test.

---

### 🟡 8 · The dispatch move has no test that fails on main

`src/flask/app.py`, `src/flask/sansio/app.py` and `src/flask/cli.py` change, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| The new `test_options_view_args` passes on main too (verified by running it there), so nothing pins what #5916 reports | the reproduction from #5916 | a test that is red on main and green on this PR |
| `--all-methods` for a route with automatic OPTIONS turned off | `add_url_rule("/x", view_func=v, provide_automatic_options=False)`, then `flask routes --all-methods` | the `/x` row does not list OPTIONS |

> 🔧 **Fix:** Each row has a test that goes red with the change reverted, and the existing `provide_automatic_options` tests keep passing.
