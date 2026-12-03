## 🟠 Ship after #1, #2.

Two things must be fixed before merge. All automatic OPTIONS matches now share one synthetic endpoint, which loses the blueprint the request belongs to (#1) and links unrelated URLs together (#2). #3–#6 can be fixed in this PR or filed.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | OPTIONS requests no longer run blueprint hooks, so preflights lose CORS headers and skip auth | `src/flask/sansio/app.py:660` |
| 2 | 🔴 BLOCKER | One shared endpoint lets an OPTIONS request redirect to an unrelated route's URL | `src/flask/sansio/app.py:660` |
| 3 | 🟡 DESIGN | `flask routes` writes OPTIONS into the live rules and turns automatic OPTIONS off for the process | `src/flask/cli.py:1078` |
| 4 | 🟡 DESIGN | The sansio `App` adds rules for a view only `Flask` registers | `src/flask/app.py:362` |
| 5 | 🟡 DESIGN | User rules no longer list OPTIONS, so `url_for(..., _method="OPTIONS")` now raises | `src/flask/sansio/app.py:645` |
| 6 | 🟡 DESIGN | Views that declare OPTIONS themselves silently lose the automatic response | `src/flask/sansio/app.py:632` |
| 7 | 🟡 DESIGN | The new dispatch path has no test that fails on revert | `src/flask/sansio/app.py`, `src/flask/cli.py` |

---

### 🔴 1 · OPTIONS requests no longer run blueprint hooks, so preflights lose CORS headers and skip auth

`src/flask/sansio/app.py:660` · Any blueprint that sets CORS headers or refuses requests in its hooks now serves preflights without those headers and without its checks.

The diff registers the extra rule for every URL under one endpoint name, whatever blueprint the URL belongs to:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",   # ← no "bp." prefix, so request.blueprints == []
                        **options,
                    )
                )
```

Flask picks which blueprint hooks to run from the matched endpoint, as `process_response` does at `src/flask/app.py:1403`:

```python
        for name in chain(ctx.request.blueprints, (None,)):
            if name in self.after_request_funcs:
```

The same applies to `before_request`, `url_value_preprocessor` and the blueprint's error handlers. In the run below, `app` has a blueprint route `/x` whose `after_request` sets `Access-Control-Allow-Origin: *`:

```pycon
# main
>>> r = c.options("/x"); r.status_code, r.headers.get("Access-Control-Allow-Origin")
(200, '*')
# this PR
>>> r = c.options("/x"); r.status_code, r.headers.get("Access-Control-Allow-Origin")
(200, None)
```

A finder also confirmed two related effects. A blueprint `before_request` that calls `abort(403)` on OPTIONS returned 403 on main and returns 200 on this PR. An app-level hook that allow-lists by endpoint now sees `request.endpoint == "_automatic_options"`, so a preflight to a public endpoint went from 200 to 401.

> 🔧 **Fix:** an automatic OPTIONS request must keep the matched user rule's endpoint and blueprint, so app and blueprint hooks see the same `request.endpoint`, `request.blueprints` and `request.view_args` they see on GET; a test with a blueprint `after_request` and a blueprint `before_request` abort on OPTIONS pins this.

---

### 🔴 2 · One shared endpoint lets an OPTIONS request redirect to an unrelated route's URL

`src/flask/sansio/app.py:660` · An app with a defaulted route and a different route that uses the same argument name now answers OPTIONS on the second route with a 308 redirect to the first.

Werkzeug's default redirect looks for sibling rules by endpoint (`werkzeug/routing/map.py:730`):

```python
        for r in self.map._rules_by_endpoint[rule.endpoint]:
            ...
            if r.provides_defaults_for(rule) and r.suitable_for(values, method):
```

`provides_defaults_for` (`werkzeug/routing/rules.py:860`) compares only the endpoint and the argument names. Every automatic rule is now `_automatic_options`, so every defaulted route in the app counts as a sibling of every other route:

```python
        return bool(
            not self.build_only
            and self.defaults
            and self.endpoint == rule.endpoint   # ← true for every automatic-options rule in the app
            and self != rule
            and self.arguments == rule.arguments
        )
```

In the run below, `app` registers `/a/` with `defaults={"n": 1}`, `/a/<int:n>` on endpoint `a`, and `/b/<int:n>` on endpoint `b`:

```pycon
# main
>>> r = c.options("/b/1"); r.status_code, r.headers.get("Location")
(200, None)
# this PR
>>> r = c.options("/b/1"); r.status_code, r.headers.get("Location")
(308, 'http://localhost/a/')
```

GET `/b/1` returns 200 on both.

> 🔧 **Fix:** the automatic OPTIONS rules must not share routing identity across user endpoints, so redirect-defaults resolution only ever looks at the route's own siblings; OPTIONS on `/b/1` returns 200 with the `Allow` header.

---

### 🟡 3 · `flask routes` writes OPTIONS into the live rules and turns automatic OPTIONS off for the process

`src/flask/cli.py:1078` · After `routes` runs in-process (for example `app.test_cli_runner().invoke(routes_command)`), OPTIONS requests go to the user's view, with no automatic response and no `Allow` header.

The new row code takes the rule's own set rather than a copy, then adds to it:

```python
        methods = rule.methods or set()

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")   # ← mutates the Rule that Werkzeug matches against
```

A finder ran this on a route `/m` with `methods=["POST"]`. Before `routes`, OPTIONS got the automatic response `OPTIONS, POST`. After `routes`, the rule's methods were `['OPTIONS', 'POST']` and OPTIONS returned the view body `m-view:OPTIONS` with no `Allow` header; main leaves the rule unchanged. The diff's own `test_all_methods` calls `routes` twice on one app, so the second call reads rules the first one changed.

> 🔧 **Fix:** the routes command only reads the URL map; a rule's methods after `flask routes` are exactly what they were before, and OPTIONS still gets the automatic response.

---

### 🟡 4 · The sansio `App` adds rules for a view only `Flask` registers

`src/flask/app.py:362` · Any non-`Flask` subclass of the sansio `App`, which is the layer Quart builds on, gets `_automatic_options` rules with no view behind them, so automatic OPTIONS fails with `KeyError` there.

The rule is added in `flask/sansio/app.py`, but its view is registered only in `Flask.__init__`:

```python
        self.view_functions["_automatic_options"] = _options_view
```

The rule is now owned by the framework-neutral layer and the view by the WSGI layer. Any subclass that dispatches through `view_functions[rule.endpoint]` must also know this private name. The synthetic rule also has no `provide_automatic_options` attribute, so a subclass that still uses the old check never triggers it. A minimal `App` subclass with main's dispatch logic printed `auto options response` on main and raised `KeyError '_automatic_options'` on this PR. Quart is not installed, so this was not run against real Quart.

> 🔧 **Fix:** the layer that adds the automatic-options rule also guarantees it can be dispatched, so every `App` subclass answers automatic OPTIONS without knowing a private endpoint name; `Flask`'s behaviour is unchanged.

---

### 🟡 5 · User rules no longer list OPTIONS, so `url_for(..., _method="OPTIONS")` now raises

`src/flask/sansio/app.py:645` · Code that builds URLs for OPTIONS, or reads `rule.methods` from `url_map.iter_rules()`, sees a different routing table without being told.

The user rule is now built with only the declared and required methods:

```python
        rule_obj = self.url_rule_class(
            rule, methods=methods, endpoint=endpoint, **options
        )
```

In the run below, `app` has route `/b/<int:n>` on endpoint `b`, called inside `app.test_request_context()`:

```pycon
# main
>>> flask.url_for("b", n=1, _method="OPTIONS")
'/b/1'
# this PR
>>> flask.url_for("b", n=1, _method="OPTIONS")
BuildError
```

`iter_rules()` now also yields one extra `_automatic_options` rule per route, static included. The diff's `test_sort` edit filters these out, which shows that rule-listing consumers outside this repository will need the same filter. The change notes say nothing about either effect.

> 🔧 **Fix:** either a user rule keeps advertising OPTIONS when automatic options are on, or this public routing change is documented in `CHANGES.rst` with a test pinning the new `url_for` behaviour.

---

### 🟡 6 · Views that declare OPTIONS themselves silently lose the automatic response

`src/flask/sansio/app.py:632` · A view with `required_methods = ["OPTIONS"]`, or one registered with `methods=[..., "OPTIONS"], provide_automatic_options=True`, used to get the automatic response and now has OPTIONS passed to its own body.

The reshuffle now merges `required_methods` before the default is computed. On main the `"OPTIONS" not in methods` check came first:

```python
        methods |= set(getattr(view_func, "required_methods", ()))

        if provide_automatic_options is None:
```

On main, an explicit `provide_automatic_options=True` was also enforced per request in `dispatch_request`. Now the user rule still has OPTIONS in its methods and matches before the synthetic one. Finders confirmed both cases. Main returned `200 b''` with `Allow: GET, HEAD, OPTIONS`. This PR returned the view's own body with no `Allow` header. The description presents this as a restructuring and does not mention these behaviour changes.

> 🔧 **Fix:** a view whose `required_methods` contains OPTIONS, and a rule with an explicit `provide_automatic_options=True`, keep getting the automatic response; if the change is intended, it is called out and tested.

---

### 🟡 7 · The new dispatch path has no test that fails on revert

`src/flask/sansio/app.py` and `src/flask/cli.py` change. A finder copied this PR's test files onto main and ran the relevant tests, including the new `test_options_view_args`; all 25 passed, so none of them detects a revert. These cases have no test:

| Case | Input | Expected |
|---|---|---|
| `flask routes` leaves rules unchanged | invoke `routes`, then `client.options("/")` | `Allow` header present; the user view is not called |
| `required_methods` contains OPTIONS | a view with `required_methods = ["OPTIONS"]`, then `client.options(url)` | automatic response with an `Allow` header |
| explicit `provide_automatic_options=True` with OPTIONS in methods | `methods=["GET", "OPTIONS"], provide_automatic_options=True` | automatic response, view not called |
| `url_for` with `_method="OPTIONS"` | `url_for("index", _method="OPTIONS")` | the decided behaviour, asserted |

> 🔧 **Fix:** each row has a test that fails with the change reverted, and the existing OPTIONS tests in `tests/test_basic.py` and `tests/test_views.py` keep passing.

---

Out of scope, but look at this too: `_static_view` now serves from whichever app is active, so a static view function reused on a second app (`app_b.add_url_rule(..., view_func=app_a.view_functions["static"])`) serves `app_b`'s static folder, or returns a 500 if it has none, instead of `app_a`'s files.
