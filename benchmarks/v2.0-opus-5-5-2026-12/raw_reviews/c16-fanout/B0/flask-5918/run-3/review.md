## 🟠 Ship after #1–#3.

Findings #1–#3 must be fixed before merge. Each one changes what an existing app's OPTIONS requests do. #1 and #2 have the same cause: every route's automatic rule shares the single endpoint `_automatic_options`. So fixing them may mean changing how that rule is identified, not just patching it. #4–#8 can follow in a later change.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Automatic OPTIONS requests lose their endpoint and blueprint, so blueprint hooks and endpoint checks stop applying | `src/flask/sansio/app.py:660` |
| 2 | 🔴 BLOCKER | One shared endpoint lets Werkzeug redirect OPTIONS from one route to an unrelated one | `src/flask/sansio/app.py:663` |
| 3 | 🔴 BLOCKER | `required_methods = ["OPTIONS"]` now silently turns automatic OPTIONS off | `src/flask/sansio/app.py:630` |
| 4 | 🟡 DESIGN | `flask routes` writes OPTIONS into the live rules and reroutes later OPTIONS requests | `src/flask/cli.py:1078` |
| 5 | 🟡 DESIGN | The sansio `App` adds a rule whose view only `Flask` provides | `src/flask/app.py:362` |
| 6 | 🟡 DESIGN | `rule.methods` and `url_map` change shape for every consumer except `flask routes` | `src/flask/sansio/app.py:645` |
| 7 | 🟡 DESIGN | The blanket `except Exception` turns a failed OPTIONS rule into a silent 405 | `src/flask/sansio/app.py:670` |
| 8 | 🟡 DESIGN | The `"_automatic_options"` endpoint is spelled out in three production modules | `src/flask/sansio/app.py:666` |
| 9 | 🟡 DESIGN | The rerouted OPTIONS paths have no test, and the new test passes without the change | `src/flask/sansio/app.py`, `src/flask/cli.py` |

---

### 🔴 1 · Automatic OPTIONS requests lose their endpoint and blueprint, so blueprint hooks and endpoint checks stop applying

`src/flask/sansio/app.py:660` · Any app whose blueprint `before_request`/`after_request` (CORS headers, auth), blueprint `url_value_preprocessor`, or endpoint-keyed `before_request` handles OPTIONS now behaves differently on preflight requests.

The diff gives each route a second rule with one global, dot-less endpoint:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",   # ← request.endpoint / request.blueprint now derive from this
                        **options,
                    )
                )
```

Before, the OPTIONS request matched the user's own rule, and the short-circuit happened inside `dispatch_request`. By then `request.endpoint` and `request.blueprints` already named the real view, so every hook was selected for it. Now the match itself goes to `_automatic_options`, and `request.blueprint` is `None`. To show this, I ran a script in both trees. It registers blueprint `api` at `/api` with a `GET /items` view and an `after_request` that sets `Access-Control-Allow-Origin: *`, then calls `client.options("/api/items")`:

```pycon
# main
bp 200 *
# this PR
bp 200 None
```

The finders found the same thing elsewhere. The blueprint's `url_value_preprocessor` and `before_request` no longer run. An app-level `before_request` with `if request.endpoint not in ALLOWED: abort(401)` now returns 401 for every automatic OPTIONS request it used to allow.

> 🔧 **Fix:** an automatic OPTIONS request must resolve to the matched route's own endpoint and blueprint, so the same app, blueprint and url-value hooks run as on main; the `Allow` response itself must stay unchanged.

---

### 🔴 2 · One shared endpoint lets Werkzeug redirect OPTIONS from one route to an unrelated one

`src/flask/sansio/app.py:663` · Clients sending OPTIONS to an ordinary route get a 308 to a different URL whenever some other route has `defaults` or is an `alias` with the same argument names.

To Werkzeug, an endpoint is the identity of a route. The diff files every route's automatic rule under the same identity:

```python
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",   # ← /bar/ and /foo/<x> are now "the same endpoint"
                        **options,
                    )
```

Werkzeug's default redirect (`Rule.provides_defaults_for`) and its alias redirect both pick their target by endpoint and argument names. A rule with defaults on `/bar/` therefore "provides defaults for" `/foo/<x>`. Same script as #1, with `/bar/` registered with `defaults={"x": "1"}` and `/foo/<x>` registered plainly, then `client.options("/foo/1")`:

```pycon
# main
foo 200 None
# this PR
foo 308 http://localhost/bar/
```

`GET /foo/1` still returns 200 in both trees. A finder showed the same thing for aliases: an alias rule's OPTIONS on `/old/3` redirected to `/users/3` instead of `/new/3`.

> 🔧 **Fix:** an automatic OPTIONS rule must never be treated as the same route as any other route's rule, so defaults and alias redirects for OPTIONS resolve exactly as they do for the route's other methods.

---

### 🔴 3 · `required_methods = ["OPTIONS"]` now silently turns automatic OPTIONS off

`src/flask/sansio/app.py:630` · A view that declares `required_methods = ["OPTIONS"]` now receives OPTIONS requests itself instead of the automatic response, with no `Allow` header.

The diff merges `required_methods` before the automatic-options default is decided. That default is `"OPTIONS" not in methods`:

```python
        methods = {item.upper() for item in methods}
        # Methods that should always be added
        methods |= set(getattr(view_func, "required_methods", ()))   # ← moved above the decision

        if provide_automatic_options is None:
            provide_automatic_options = getattr(
                view_func, "provide_automatic_options", None
            )

            if provide_automatic_options is None:
                provide_automatic_options = (
                    "OPTIONS" not in methods                         # ← now sees required OPTIONS → False
```

On main, `required_methods` was merged only after this decision, so it could not affect it. That reordering is a behavior change hidden inside a restructuring. Same script, with view `rq` carrying `required_methods = ["OPTIONS"]` at `/rq`, then `client.options("/rq")`:

```pycon
# main
rq 200 b'' HEAD, GET, OPTIONS
# this PR
rq 200 b'rq-view' None
```

> 🔧 **Fix:** `required_methods` must not affect whether automatic OPTIONS is provided, exactly as on main; an explicit `methods=["OPTIONS"]` must still turn it off.

---

### 🟡 4 · `flask routes` writes OPTIONS into the live rules and reroutes later OPTIONS requests

`src/flask/cli.py:1078` · Any process that runs the routes command and then keeps serving the app afterwards now sends OPTIONS to the user's view, without the automatic response. This includes test suites that use `CliRunner`.

The command takes the rule's own `methods` set and adds to it:

```python
        methods = rule.methods or set()          # ← the Rule's live set, not a copy

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")               # ← Werkzeug's matcher reads rule.methods on every match
```

A finder invoked `routes_command` and then called `client.options("/pub")`. On main it got `200 b''` with `Allow: OPTIONS, GET, HEAD`. On this PR it got `200 b'pub'` with no `Allow` header, and `rule.methods` had grown from `['GET', 'HEAD']` to `['GET', 'HEAD', 'OPTIONS']`. The printed table is the same in both trees, so no CLI test can see this.

> 🔧 **Fix:** displaying routes must not modify any `Rule`; OPTIONS requests after `flask routes` must still get the automatic response.

---

### 🟡 5 · The sansio `App` adds a rule whose view only `Flask` provides

`src/flask/app.py:362` · Other frameworks built on `flask.sansio.app.App` (Quart is the main one) now get an `_automatic_options` rule with no view function behind it.

The rule is added in the shared sansio layer (`src/flask/sansio/app.py:660`). The handler is registered only in the WSGI subclass:

```python
        self.view_functions["_automatic_options"] = _options_view
```

A finder matched OPTIONS on a bare `App` subclass. On main, OPTIONS matched the user rule with `provide_automatic_options=True`. On this PR it matched `_automatic_options`, which has no `provide_automatic_options` attribute, and `"_automatic_options" in view_functions` was `False`. The next step was not run against Quart itself. A subclass that kept the old check in its dispatcher would look the endpoint up in `view_functions` and get a `KeyError`. The rule and the code that serves it need to live in the same layer.

> 🔧 **Fix:** every rule the sansio layer adds must be dispatchable by any `App` subclass without that subclass registering a private view; Flask's own OPTIONS behavior stays as on main.

---

### 🟡 6 · `rule.methods` and `url_map` change shape for every consumer except `flask routes`

`src/flask/sansio/app.py:645` · Code that reads `url_map` or `request.url_rule.methods` now gets different data, and `url_for(..., _method="OPTIONS")` raises. Doc generators, CORS extensions and sitemap tools all read these.

User rules are now built without OPTIONS, and the extra rules appear in `iter_rules()`:

```python
        rule_obj = self.url_rule_class(
            rule, methods=methods, endpoint=endpoint, **options   # ← methods no longer include OPTIONS
        )
```

The finders' runs showed three changes. `url_for("pub", _method="OPTIONS")` returned `/pub` on main and raises `BuildError ... Did you mean to use methods ['GET', 'HEAD']?` on this PR. `iter_rules()` went from `['static','a2','b2']` to `['static','_automatic_options','_automatic_options','_automatic_options','a2','b2']`. `url_for("_automatic_options")` now builds an arbitrary URL. Only `flask routes` was adapted to this, and `CHANGES.rst` does not mention it.

> 🔧 **Fix:** either keep `rule.methods`/`url_for` reporting OPTIONS for routes that serve it, or treat this as a documented breaking change to the published routing shape, with a changelog entry.

---

### 🟡 7 · The blanket `except Exception` turns a failed OPTIONS rule into a silent 405

`src/flask/sansio/app.py:670` · An app with a custom `url_rule_class` or `Map` that rejects the extra rule loses automatic OPTIONS for that route, and nothing reports it.

The diff catches everything around the second `add`:

```python
            except Exception:
                pass
```

The PR description already explains this as a placeholder for `DuplicateRuleError`, so this card is not about the placeholder itself. With the installed Werkzeug 3.1.9 there is no duplicate error, so this handler can only catch errors that are not duplicates. A finder used a `url_rule_class` that rejects endpoints starting with `_`. On main, OPTIONS returned 200 with `Allow: OPTIONS, GET, HEAD`. On this PR it returned 405, while `rule.provide_automatic_options` was still `True` and `flask routes` still listed OPTIONS.

> 🔧 **Fix:** only the duplicate-rule case may be ignored; any other failure to add the automatic rule must surface at registration, as the first `add` does.

---

### 🟡 8 · The `"_automatic_options"` endpoint is spelled out in three production modules

`src/flask/sansio/app.py:666` · Renaming the endpoint or making it per-route, as #1 and #2 may require, means editing three modules that all have to stay in sync. Nothing enforces that.

The sansio layer creates the endpoint name at `src/flask/sansio/app.py:666`:

```python
                        endpoint="_automatic_options",
```

The WSGI app registers its view under the same string at `src/flask/app.py:362`:

```python
        self.view_functions["_automatic_options"] = _options_view
```

The CLI filters on it at `src/flask/cli.py:1075`:

```python
        if rule.endpoint == "_automatic_options":
```

`tests/test_cli.py` repeats the name a fourth time. The name is also reserved now: a user rule registered with `endpoint="_automatic_options"` raises `AssertionError` on this PR and works on main.

> 🔧 **Fix:** the name of the automatic-options endpoint must be defined in one place that the sansio layer, the WSGI app and the CLI all read.

---

### 🟡 9 · The rerouted OPTIONS paths have no test, and the new test passes without the change

`src/flask/sansio/app.py` and `src/flask/cli.py` change, and no test covers these cases. A finder ran the scenario of the new `test_options_view_args` against main: it printed the same `(200, ['GET','HEAD','OPTIONS'])`, so that test does not pin this change. The cases that #1–#3's fixes require are not repeated here.

| Case | Input | Expected |
|---|---|---|
| `flask routes` leaves routing alone | `invoke(["routes"])`, then `client.options("/y")` on a GET/POST route | automatic response with a non-empty `Allow`; the view does not run; `rule.methods` unchanged |
| routing shape for OPTIONS | route `/pub`, then `url_for("pub", _method="OPTIONS")` | builds `/pub`, or the documented new behavior is asserted |
| two views on one URL | `@app.get("/d")` and `@app.post("/d")` with different functions | `Allow` is `GET, HEAD, OPTIONS, POST`, and at most one automatic rule exists for `/d` |
| rejected automatic rule | `url_rule_class` that raises for the extra rule | registration fails loudly instead of OPTIONS returning 405 |

> 🔧 **Fix:** each row has a test that goes red with this change's defect present; the existing OPTIONS and CLI tests keep passing.
