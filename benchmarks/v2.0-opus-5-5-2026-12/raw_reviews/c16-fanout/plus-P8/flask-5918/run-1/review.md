## 🟠 Ship after #1, #2, #3.

Findings #1–#3 must be fixed before merge. Each one changes what an OPTIONS request returns, or whether it works at all. #4–#6 can follow, but they are cheap to close in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | OPTIONS requests lose their route's identity, so blueprint hooks stop running on preflights | `src/flask/sansio/app.py:660` |
| 2 | 🔴 BLOCKER | One shared endpoint makes Werkzeug redirect OPTIONS to an unrelated route | `src/flask/sansio/app.py:665` |
| 3 | 🔴 BLOCKER | The sans-IO layer adds a rule whose view only the WSGI `Flask` registers | `src/flask/app.py:362` |
| 4 | 🟡 DESIGN | `flask routes` writes OPTIONS into the live rule's method set | `src/flask/cli.py:1078` |
| 5 | 🟡 DESIGN | `except Exception: pass` hides real registration failures and never deduplicates on the supported Werkzeug | `src/flask/sansio/app.py:660` |
| 6 | 🟡 DESIGN | The new routing behaviour has no test that fails if the change is reverted | `src/flask/sansio/app.py` |

---

### 🔴 1 · OPTIONS requests lose their route's identity, so blueprint hooks stop running on preflights

`src/flask/sansio/app.py:660` · A blueprint's `before_request`, `after_request` and `url_value_preprocessor` no longer run for automatic OPTIONS. CORS headers added in a blueprint `after_request` vanish from preflight responses, and auth checks in a blueprint `before_request` are skipped.

The diff registers every automatic OPTIONS rule under one bare endpoint name, with no blueprint prefix, in `App.add_url_rule` at `src/flask/sansio/app.py:660`:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",   # ← no "bp." prefix, no link to the user's endpoint
```

`Request.blueprint` at `src/flask/wrappers.py:161` works out the blueprint from the matched endpoint, so for OPTIONS it now returns `None`:

```python
    def blueprint(self) -> str | None:
        ...
        endpoint = self.endpoint

        if endpoint is not None and "." in endpoint:
            return endpoint.rpartition(".")[0]
```

`preprocess_request` at `src/flask/app.py:1359`, and `process_response` in the same way, choose which hooks to run from that list:

```python
        req = ctx.request
        names = (None, *reversed(req.blueprints))   # ← [] for OPTIONS now
```

Two finders ran a blueprint with a URL value preprocessor, a `before_request` and an `after_request` against both trees. On main, `OPTIONS /bp/en/item/3` ran all three hooks with `request.endpoint == "bp.item"`. On this PR none of them ran: `request.endpoint` was `_automatic_options` and `request.blueprint` was `None`. App-level hooks also see `_automatic_options`, so an endpoint allow-list now acts differently on OPTIONS. The user's rule also no longer contains OPTIONS, so `url_for("y", _method="OPTIONS")`, which returned `/y` on main, now raises `BuildError`.

> 🔧 **Fix:** an automatic OPTIONS response must run the same app and blueprint hooks as before, with `request.endpoint`, `request.blueprint` and `request.url_rule` naming the route that was hit; `allow` and the view-args handling from `test_options_view_args` must keep working.

---

### 🔴 2 · One shared endpoint makes Werkzeug redirect OPTIONS to an unrelated route

`src/flask/sansio/app.py:665` · An OPTIONS request, including a CORS preflight, to one route can get a 308 redirect to a different view's URL. GET to the same URL is unaffected.

Every automatic rule copies the original rule's `**options`, `defaults` included, under the single name `endpoint="_automatic_options"` at `src/flask/sansio/app.py:665`. Werkzeug's `MapAdapter.get_default_redirect` (`werkzeug/routing/map.py`) looks for a redirect target among all rules that share the matched rule's endpoint:

```python
        for r in self.map._rules_by_endpoint[rule.endpoint]:   # ← now every automatic rule in the app
            ...
            if r.provides_defaults_for(rule) and r.suitable_for(values, method):
                values.update(r.defaults)  # type: ignore
                domain_part, path = r.build(values)  # type: ignore
                return self.make_redirect_url(path, query_args, domain_part=domain_part)
```

Two finders reproduced this independently. Setup: routes `/users/` with `defaults={"page": 1}`, `/users/page/<int:page>`, and an unrelated `/other/<int:page>`. On main, OPTIONS to `/other/1` returned `200` with `Allow: GET, OPTIONS, HEAD`. On this PR it returned `308` to `http://localhost/users/`. Rules piling up (#5) make more such collisions possible.

> 🔧 **Fix:** redirect-to-defaults for an OPTIONS request may only consider rules of the route that was hit, exactly as for GET; existing same-route default redirects keep working.

---

### 🔴 3 · The sans-IO layer adds a rule whose view only the WSGI `Flask` registers

`src/flask/app.py:362` · Any implementation built on `flask.sansio` gets an `_automatic_options` rule for every route but no view for it. `src/flask/sansio/README.md` names Quart as such an implementation. If it still uses the old dispatch check, every automatic OPTIONS request fails with a 500 from `KeyError: '_automatic_options'`.

The shared `App.add_url_rule` in `src/flask/sansio/app.py` adds the rule (see #1), but only `Flask.__init__` at `src/flask/app.py:362` maps it to a view:

```python
        self.view_functions["_automatic_options"] = _options_view
```

The old short-circuit read `provide_automatic_options` from the matched rule. The new OPTIONS rule never gets that attribute, so a subclass that kept the check falls through to `view_functions["_automatic_options"]`. A finder simulated this with a sans-IO subclass that uses the old dispatch: main answered `200` with `Allow: HEAD, OPTIONS, GET`; this PR raised `KeyError: '_automatic_options'` and returned `500`. Quart itself is not installed here and was not run. The change set has no counterpart release for Quart.

> 🔧 **Fix:** the sans-IO layer must not create a rule whose handling depends on something only the WSGI subclass sets up; either the layer owns the whole contract, or the change ships with a coordinated plan for its other implementations.

---

### 🟡 4 · `flask routes` writes OPTIONS into the live rule's method set

`src/flask/cli.py:1078` · After `flask routes` runs in a process (`test_cli_runner`, an embedded CLI), automatic OPTIONS for every listed route is quietly sent to the user's view instead.

The routes listing at `src/flask/cli.py:1078` adds to the `Rule`'s own set rather than a copy:

```python
        methods = rule.methods or set()

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")   # ← mutates rule.methods, which the matcher reads per request
```

Two finders ran the same app before and after invoking `routes`. On main, OPTIONS `/r` returned `200 b''` both times. On this PR, `rule.methods` went from `['GET', 'HEAD']` to `['GET', 'HEAD', 'OPTIONS']`, and OPTIONS `/r` returned the view's body, `b'VIEW method=OPTIONS'`. A display command should not own any part of the router's state.

> 🔧 **Fix:** `routes` must leave every rule's methods unchanged; its output, with and without `--all-methods`, stays the same.

---

### 🟡 5 · `except Exception: pass` hides real registration failures and never deduplicates on the supported Werkzeug

`src/flask/sansio/app.py:660` · A failure while building the OPTIONS rule leaves the route registered without automatic OPTIONS. Requests then get a `405` and nobody is told why.

The try block at `src/flask/sansio/app.py:660` (quoted in #1) ends with:

```python
            except Exception:
                pass
```

`pyproject.toml` allows `werkzeug>=3.1.0`, and Werkzeug 3.1.9's `Map.add` has no duplicate check. So the clause never catches a duplicate: five `add_url_rule` calls on `/same` left five `_automatic_options` rules, against zero on main. The rule count of a small app doubled, from 6 to 12. What the clause does catch is everything else. With a custom `url_rule_class` that rejects OPTIONS-only rules, main answered OPTIONS with `200`, while this PR returned `405` with `Allow: GET, HEAD`, and nothing was logged or raised. The PR description already accepts the duplicates as "messy". The hidden failure is a separate consequence it does not mention.

> 🔧 **Fix:** only a known duplicate-rule condition may be ignored; any other failure to register the OPTIONS rule must reach the caller of `add_url_rule`, as a failure of the main rule does.

---

### 🟡 6 · The new routing behaviour has no test that fails if the change is reverted

`src/flask/sansio/app.py`, `src/flask/cli.py` and `tests/test_basic.py` change. A finder ran this PR's `test_basic.py` and `test_cli.py` against the main-branch source, filtered to the options, routes and freed-app tests: 14 passed, including the new `test_options_view_args`. None of these cases is covered:

| Case | Input | Expected |
|---|---|---|
| duplicate automatic rules | `@app.get("/x")` and `@app.post("/x")` | the number of `_automatic_options` rules for `/x` is the intended one |
| explicit flag on a view that handles OPTIONS | `methods=["GET", "OPTIONS"], provide_automatic_options=True` | which handler answers is pinned: main answers automatically, this PR runs the user's view |
| building a URL for OPTIONS | `@app.get("/w")`, `url_for("w", _method="OPTIONS")` | `/w` as on main, or a documented `BuildError` |
| OPTIONS under host matching | `host_matching=True`, the same path on `a.test` and `b.test` | `Allow` lists OPTIONS on each host; an unknown host gets 404 |

> 🔧 **Fix:** each row has a test that fails with the change reverted, or one that pins the newly chosen behaviour; the existing options and routes tests keep passing.

---

Out of scope, but look at `_static_view`: it now serves from whichever app is current rather than the app that registered it. This only shows when one app's view function is reused in another.
