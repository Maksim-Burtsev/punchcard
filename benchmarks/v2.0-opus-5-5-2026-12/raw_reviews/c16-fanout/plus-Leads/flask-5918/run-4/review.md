## 🟠 Ship after #1, #2, #3.

Findings #1–#3 must be fixed before merge. All three are wrong responses to real OPTIONS requests. #4–#6 can follow, but they come from the same choice as #1 and #2: one global endpoint for every automatic OPTIONS rule. That makes it worth reconsidering the mechanism before patching around it.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Blueprint `before_request`, `after_request` and error handlers no longer run for OPTIONS | `src/flask/sansio/app.py:660` |
| 2 | 🔴 BLOCKER | One shared endpoint lets one route's `defaults` redirect another route's OPTIONS | `src/flask/sansio/app.py:660` |
| 3 | 🔴 BLOCKER | `flask routes` writes OPTIONS into the live rule and reroutes later OPTIONS requests | `src/flask/cli.py:1078` |
| 4 | 🟡 DESIGN | `except Exception: pass` turns a real failure into a silent 405 | `src/flask/sansio/app.py:660` |
| 5 | 🟡 DESIGN | The sansio layer adds rules whose view only the `Flask` subclass supplies | `src/flask/app.py:362` |
| 6 | 🟡 DESIGN | User rules stop listing OPTIONS, so `url_for(..., _method="OPTIONS")` now raises | `src/flask/sansio/app.py:645` |
| 7 | 🟡 DESIGN | The new routing of OPTIONS has no test for what it changed | `src/flask/sansio/app.py`, `src/flask/cli.py` |

---

### 🔴 1 · Blueprint `before_request`, `after_request` and error handlers no longer run for OPTIONS

`src/flask/sansio/app.py:660` · A blueprint whose `before_request` refuses a request, or whose `after_request` adds CORS headers to preflight responses, is now skipped for every automatic OPTIONS request.

The diff adds the OPTIONS rule under a fixed endpoint that has no blueprint prefix:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",   # ← no "bp." prefix, whatever registered the route
                        **options,
                    )
                )
            except Exception:
                pass
```

`Request.blueprint` is computed from the endpoint at `src/flask/wrappers.py:173`. For `_automatic_options` it is `None`:

```python
        endpoint = self.endpoint

        if endpoint is not None and "." in endpoint:
            return endpoint.rpartition(".")[0]
```

`preprocess_request` at `src/flask/app.py:1370` therefore runs only the app-level hooks:

```python
        names = (None, *reversed(req.blueprints))   # ← (None,) for every automatic OPTIONS request
```

In the test app below, the blueprint `bp` is mounted at `/b`, and its `before_request` returns `"denied by bp", 403` for OPTIONS:

```pycon
# main
OPTIONS /b/x -> 403 b'denied by bp'
# this PR
OPTIONS /b/x -> 200 b''
```

A finder's run also showed a blueprint `after_request` setting `Access-Control-Allow-Origin`: `*` on main, `None` on this PR. Handlers registered on the blueprint with `url_value_preprocessor` and `errorhandler` are skipped the same way. App-level hooks still run, but they see `request.endpoint == "_automatic_options"` and `request.url_rule.methods == {"OPTIONS"}` instead of the user's route.

> 🔧 **Fix:** an automatic OPTIONS request must resolve to the same blueprint chain and the same `request.endpoint` as the route it answers for. Automatic OPTIONS on routes with view args (the case this PR adds) must keep working.

---

### 🔴 2 · One shared endpoint lets one route's `defaults` redirect another route's OPTIONS

`src/flask/sansio/app.py:660` · An OPTIONS request to one route can get a 308 redirect to a different, unrelated route.

Werkzeug treats every rule with the same endpoint as a form of the same resource. `MapAdapter.get_default_redirect` checks the other rules of the matched endpoint to see whether one of them supplies the request's values as `defaults`. Every automatic rule now shares the endpoint `_automatic_options` (the snippet in #1), so a `defaults=` on one route applies to every other route that has the same argument names. In the test app below, `users` is registered at `/users/` with `defaults={"page": 1}` and also at `/users/<int:page>`, and an unrelated `other` view is at `/other/<int:page>`:

```pycon
# main
OPTIONS /other/1 -> 200 None
# this PR
OPTIONS /other/1 -> 308 http://localhost/users/
```

For the same reason, `url_for("_automatic_options")` now builds a URL taken from whichever route happens to match first. On main it raised `BuildError`.

> 🔧 **Fix:** the rule that answers OPTIONS for a route must not share its endpoint with any other route's rule, so that Werkzeug's per-endpoint logic (default redirects, building) cannot mix routes. OPTIONS on routes that use `defaults` must keep returning the Allow response.

---

### 🔴 3 · `flask routes` writes OPTIONS into the live rule and reroutes later OPTIONS requests

`src/flask/cli.py:1078` · After `flask routes` has run in-process (`app.test_cli_runner()`, or any embedded use of the CLI), OPTIONS requests reach the user's view function and the response has no `Allow` header.

The diff adds OPTIONS to the set it gets from the rule:

```python
        methods = rule.methods or set()      # ← the Rule's own set, not a copy

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")           # ← changes rule.methods in place
```

Werkzeug's matcher reads `rule.methods` on every request. Once the user's rule contains OPTIONS, it matches before the `_automatic_options` rule. A finder's run on this PR, with a `GET` view on `/c` returning `"g"`, showed `before cli ['GET','HEAD']`, `after cli ['GET','HEAD','OPTIONS']`, then `OPTIONS /c after cli 200 None b'g'`. Main returned `200 HEAD, OPTIONS, GET b''`. A command that only reports on the URL map should never write to it.

> 🔧 **Fix:** `routes_command` must not change any rule. The listing should still show OPTIONS for routes that have automatic options when `--all-methods` is given.

---

### 🟡 4 · `except Exception: pass` turns a real failure into a silent 405

`src/flask/sansio/app.py:660` · If the second rule cannot be added, the route loses OPTIONS support with no error anywhere. The user's route has already been added at that point, so the map is left with half of what was asked for.

The PR description says the handler relies on Werkzeug's duplicate check. Werkzeug 3.1.9, the version installed here, has no such check: `Map.add` only binds and appends. So the `except` never catches a duplicate. `@app.get("/a")` plus `@app.post("/a")` produced two identical `_automatic_options` rules, which the description accepts as harmless. That leaves genuine errors as the only thing it catches. A finder used a custom `url_rule_class` that rejects an OPTIONS-only rule: main answered `OPTIONS /y 200`, and this PR answered `OPTIONS /y 405` with no trace of why.

> 🔧 **Fix:** only an expected duplicate may be ignored. Any other failure to add the OPTIONS rule must reach the caller of `add_url_rule`, as it would for the main rule. Duplicate registrations must keep working.

---

### 🟡 5 · The sansio layer adds rules whose view only the `Flask` subclass supplies

`src/flask/app.py:362` · Any `sansio.App` subclass other than `Flask` gets `_automatic_options` rules with no view. Any user endpoint named `_automatic_options` now fails with an `AssertionError`.

The rule is created in sansio `App.add_url_rule` (the snippet in #1). The view for it is registered only in `Flask.__init__`:

```python
        self.view_functions["_automatic_options"] = _options_view
```

`dispatch_request` looks up `self.view_functions[rule.endpoint]`. Another framework built on sansio `App` (Quart is the obvious one) would raise `KeyError` on every automatic OPTIONS request. I did not run this. The string `"_automatic_options"` also now has to match in three files: `sansio/app.py:666`, `app.py:362` and `cli.py:1075`. A finder's run confirmed that registering a user endpoint with that name now raises `View function mapping is overwriting an existing endpoint function: _automatic_options`.

> 🔧 **Fix:** the endpoint name should be defined in one place, and the rule and its view should be registered by the same layer. Existing `Flask` apps must keep their automatic OPTIONS behaviour.

---

### 🟡 6 · User rules stop listing OPTIONS, so `url_for(..., _method="OPTIONS")` now raises

`src/flask/sansio/app.py:645` · Code outside Flask that reads `rule.methods` no longer sees OPTIONS. That includes API spec generators, CORS helpers, and calls to `url_for` that pass `_method="OPTIONS"`. The description does not mention this change.

The diff builds the user's rule without adding OPTIONS:

```python
        rule_obj = self.url_rule_class(
            rule, methods=methods, endpoint=endpoint, **options
        )
```

A finder's run with a `GET` route `u` at `/u`:

```pycon
# main
/u
# this PR
BuildError Could not build url for endpoint 'u' ('OPTIONS'). Did you mean to use methods ['GET', 'HEAD']?
```

`rule.methods` for the same route went from `['GET','HEAD','OPTIONS']` on main to `['GET','HEAD']`. This is part of Flask's public interface and changes with no deprecation and no changelog entry. #3 shows the CLI already had to patch over it.

> 🔧 **Fix:** either `rule.methods` keeps reporting OPTIONS for routes with automatic options, or the change is announced in `CHANGES.rst` as a compatibility break. Building a URL with `_method="OPTIONS"` should either keep working or be listed in that break.

---

### 🟡 7 · The new routing of OPTIONS has no test for what it changed

`src/flask/sansio/app.py` and `src/flask/cli.py` change, and no test covers these cases. A finder ran the added `test_options_view_args` against main's source and it passed there too, so it does not reproduce #5916.

| Case | Input | Expected |
|---|---|---|
| Blueprint hooks on OPTIONS | Blueprint with a `before_request` that returns 403 and an `after_request` that sets a header; `client.options("/b/x")` | Status 403, and the header is present when the hook allows the request |
| Defaults on another route | `/users/` with `defaults={"page": 1}`, plus `/other/<int:page>`; `OPTIONS /other/1` | 200 with an `Allow` header, not 308 |
| `flask routes`, then a request | `invoke(["routes"])`, then `client.options(...)` on a route with automatic options | `"OPTIONS" not in rule.methods`; the response comes from the automatic OPTIONS view |
| Failure adding the OPTIONS rule | A `url_rule_class` that raises for the OPTIONS rule | The error reaches the caller of `add_url_rule` |
| `_automatic_options` hidden from `routes -s match` | `invoke(["routes", "-s", "match"])` | `_automatic_options` is not in the output (`expect_order` ignores extra rows) |
| The #5916 regression | The input from the issue | Fails on main, passes on this PR |

> 🔧 **Fix:** each row has a test that fails with the change reverted, and the existing OPTIONS and `routes` tests keep passing.

---

Out of scope, but look at `_static_view` (`src/flask/app.py:1621`). It now serves files from whichever app is current rather than the app that registered the route. A finder showed app1's view serving app2's static file when called under app2's context.
