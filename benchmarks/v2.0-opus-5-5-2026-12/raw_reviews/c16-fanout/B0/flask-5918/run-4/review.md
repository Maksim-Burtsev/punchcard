## 🟠 Ship after #1, #2.

The new design makes every automatic OPTIONS request match one shared internal endpoint. Findings #1 and #2 are the results: blueprint hooks no longer run on OPTIONS, and OPTIONS to one URL can redirect to a different route. Both must be fixed before merge. #3–#6 can be handled in this PR or filed separately.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | OPTIONS requests on blueprint routes skip the blueprint's hooks and error handlers | `src/flask/sansio/app.py:660` |
| 2 | 🔴 BLOCKER | One shared endpoint lets an unrelated route's defaults redirect OPTIONS requests | `src/flask/sansio/app.py:663` |
| 3 | 🟡 DESIGN | The `_automatic_options` contract is split across three files and two layers | `src/flask/app.py:362` |
| 4 | 🟡 DESIGN | User rules silently stop advertising OPTIONS to everything that reads them | `src/flask/sansio/app.py:645` |
| 5 | 🟡 DESIGN | A failure adding the internal rule silently turns OPTIONS into 405 | `src/flask/sansio/app.py:670` |
| 6 | 🟡 DESIGN | Merging `required_methods` earlier silently turns off automatic OPTIONS | `src/flask/sansio/app.py:630` |
| 7 | 🟡 DESIGN | The rerouted OPTIONS path has no test for what it changed | `src/flask/sansio/app.py`, `src/flask/cli.py` |

---

### 🔴 1 · OPTIONS requests on blueprint routes skip the blueprint's hooks and error handlers

`src/flask/sansio/app.py:660` · Every app with a blueprint is affected. A preflight to a blueprint route loses the blueprint's `after_request` headers (for example CORS). A blueprint `before_request` that refuses the request no longer refuses OPTIONS.

The diff registers a second rule for every route, under an endpoint that belongs to no blueprint:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",   # ← no "bp." prefix, so request.blueprint is None
                        **options,
                    )
                )
```

`preprocess_request` at `src/flask/app.py:1370` picks which hooks to run from that endpoint. Blueprint `url_value_preprocessors`, `before_request`, `after_request` and error handlers are now skipped for OPTIONS:

```python
        names = (None, *reversed(req.blueprints))   # ← now just (None,) for every OPTIONS request
```

I ran this against both trees. The app has a blueprint `api` at `/api` with an `after_request` that sets `Access-Control-Allow-Origin: *` and a `before_request` that aborts 403 when `X-Deny` is present:

```pycon
# main
>>> c.options("/api/items").headers.get("Access-Control-Allow-Origin")
'*'
>>> c.options("/api/items", headers={"X-Deny": "1"}).status_code
403
# this PR
>>> c.options("/api/items").headers.get("Access-Control-Allow-Origin")
None
>>> c.options("/api/items", headers={"X-Deny": "1"}).status_code
200
```

The same change shows up in app-level hooks. Inside them, `request.endpoint` is now `'_automatic_options'` for every OPTIONS request, where it used to be the route's own endpoint. Allow-lists, rate limiters and metrics keyed on endpoint all see that one shared name.

> 🔧 **Fix:** an OPTIONS request still resolves to the route's own endpoint and blueprint, so blueprint hooks, URL value preprocessors and error handlers run as before. The `Allow` header stays the same.

---

### 🔴 2 · One shared endpoint lets an unrelated route's defaults redirect OPTIONS requests

`src/flask/sansio/app.py:663` · An app where one route has `defaults` and another route has the same argument names is affected. OPTIONS to the second route answers 308 to the first route's URL, and browsers fail a redirected preflight.

All internal rules share one endpoint name:

```python
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",   # ← every route's OPTIONS rule, same key
                        **options,                       # ← including that route's `defaults`
                    )
```

Werkzeug finds default redirects through `_rules_by_endpoint`, in `get_default_redirect` at `werkzeug/routing/map.py:730`:

```python
        for r in self.map._rules_by_endpoint[rule.endpoint]:
            # every rule that comes after this one, including ourself
            # has a lower priority for the defaults.  We order the ones
            # with the highest priority up for building.
            if r is rule:
                break
            if r.provides_defaults_for(rule) and r.suitable_for(values, method):
```

`provides_defaults_for` at `werkzeug/routing/rules.py:855` compares only the endpoint and the argument names. Two unrelated routes now pass that check:

```python
        return bool(
            not self.build_only
            and self.defaults
            and self.endpoint == rule.endpoint   # ← always true between internal rules
            and self != rule
            and self.arguments == rule.arguments
        )
```

I ran it with `@app.route("/x/", defaults={"page": 1})` on one view and `@app.route("/y/<int:page>")` on a different view:

```pycon
# main
>>> r = c.options("/y/1"); r.status_code, r.headers.get("Location")
(200, None)
# this PR
>>> r = c.options("/y/1"); r.status_code, r.headers.get("Location")
(308, 'http://localhost/x/')
```

The same shared index also breaks URL building. While handling OPTIONS `/b/5`, `url_for(request.endpoint, **request.view_args)` builds `/a/5`, because it picks the first internal rule that accepts the same values.

> 🔧 **Fix:** the endpoint identity Werkzeug indexes on (default redirects, URL building) stays unique per route. Redirects to a route's own defaults still work.

---

### 🟡 3 · The `_automatic_options` contract is split across three files and two layers

`src/flask/app.py:362` · The sansio `App` adds a rule whose view only the `Flask` subclass registers. Any other `App` subclass (Quart is built on sansio) gets OPTIONS rules that point at an endpoint with no view.

The view is registered only in `Flask.__init__`:

```python
        self.view_functions["_automatic_options"] = _options_view
```

`App.add_url_rule` at `src/flask/sansio/app.py:666` emits `endpoint="_automatic_options"`, and `src/flask/cli.py:1075` filters on the same literal string. That is one magic value in three files.

On a minimal `App` subclass, OPTIONS now matches `('_automatic_options', {})` and that endpoint is not in `view_functions`. On main it matched the route's own endpoint. A dispatcher that looks up `view_functions[rule.endpoint]` would raise `KeyError`; I did not run Quart itself.

The name is also now reserved. `@app.route("/u", endpoint="_automatic_options")` registered fine on main and raises `AssertionError: View function mapping is overwriting an existing endpoint function` on this PR.

> 🔧 **Fix:** the layer that adds the rule also owns its view and its name, so every `App` subclass gets working OPTIONS. Existing user endpoint names stay valid.

---

### 🟡 4 · User rules silently stop advertising OPTIONS to everything that reads them

`src/flask/sansio/app.py:645` · Code that introspects routes or builds URLs gets different answers. The PR description only accounts for `flask routes`.

OPTIONS is no longer added to the route's own rule:

```python
        rule_obj = self.url_rule_class(
            rule, methods=methods, endpoint=endpoint, **options
        )
        rule_obj.provide_automatic_options = provide_automatic_options  # type: ignore[attr-defined]
```

Effects I observed:

- `url_for("other", page=1, _method="OPTIONS")` returned `/y/1` on main and raises `BuildError` on this PR.
- `rule.methods` drops OPTIONS.
- `url_map.iter_rules()` returns one extra `_automatic_options` rule per route.
- Setting `rule.provide_automatic_options` after registration no longer changes anything at request time. On main, `dispatch_request` read that attribute.

Sitemap and OpenAPI generators that walk the map see the extra rules and lose OPTIONS. `flask routes` is the only consumer this diff fixes up.

> 🔧 **Fix:** each route's rule still reports OPTIONS when automatic options are on, and URL building with `_method="OPTIONS"` still works. If that is a deliberate break, it gets a changelog entry.

---

### 🟡 5 · A failure adding the internal rule silently turns OPTIONS into 405

`src/flask/sansio/app.py:670` · An app with a custom `url_rule_class` that rejects the internal rule loses automatic OPTIONS on every route without any error. Preflights start failing with no trace of why.

The guard swallows every exception, not just duplicates:

```python
            except Exception:
                pass
```

A finder ran a `Rule` subclass that rejects endpoints starting with `_`. OPTIONS returned `200` with `Allow: HEAD, OPTIONS, GET` on main and `405` on this PR. The description acknowledges the broad `except` as temporary until Werkzeug 3.2. This consequence is a different one: the swallow can hide a real failure, not only a harmless duplicate.

> 🔧 **Fix:** only a duplicate rule is ignored. Any other failure while registering automatic OPTIONS reaches the caller of `add_url_rule`.

---

### 🟡 6 · Merging `required_methods` earlier silently turns off automatic OPTIONS

`src/flask/sansio/app.py:630` · A view that lists OPTIONS in `required_methods` used to get automatic OPTIONS. Now its own body runs for OPTIONS and returns no `Allow` header.

The restructure moved the merge ahead of the default check:

```python
        methods = {item.upper() for item in methods}
        # Methods that should always be added
        methods |= set(getattr(view_func, "required_methods", ()))
```

The `"OPTIONS" not in methods` test at line 641 now sees `required_methods`. On main it did not. A finder ran it: main answered `200 b''` with `Allow: HEAD, OPTIONS, GET`; this PR answered with the view's own body and no `Allow` header. The description doesn't mention this change, and it arrives inside a reshuffle that looks mechanical.

> 🔧 **Fix:** `required_methods` affects whether automatic options are enabled exactly as before, or the change is stated and covered by a test.

---

### 🟡 7 · The rerouted OPTIONS path has no test for what it changed

`src/flask/sansio/app.py` and `src/flask/cli.py` change. The only new test, `test_options_view_args`, also passes on main (a finder checked), and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| `required_methods` includes OPTIONS | view with `required_methods = ["OPTIONS"]`, OPTIONS request | the behavior chosen in #6, asserted on the `Allow` header |
| `flask routes` run in-process, then a request | invoke `routes`, then `client.options("/zzz_post")` | automatic response with a non-empty `Allow`; `rule.methods` unchanged |
| internal rule registration fails | `url_rule_class` that raises for `_automatic_options` | the error reaches the caller instead of a later 405 |
| sansio `App` subclass | non-`Flask` `App` subclass, OPTIONS match | the matched endpoint has a registered view |

> 🔧 **Fix:** each row has a test that goes red with the change reverted or the defect present. The existing OPTIONS tests in `tests/test_basic.py` and `tests/test_views.py` keep passing.

---

Out of scope, but look at `src/flask/cli.py:1078`: `methods = rule.methods or set()` followed by `methods.add("OPTIONS")` edits the live rule. After `flask routes` runs in-process, OPTIONS requests go to the user's view instead of the automatic response.
