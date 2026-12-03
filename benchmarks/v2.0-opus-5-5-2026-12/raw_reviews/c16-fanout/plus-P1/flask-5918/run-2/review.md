## 🔴 Wrong shape. Talk before more code.

Sending every route's OPTIONS request to one shared `_automatic_options` endpoint is the cause of findings #1, #2, #4 and #5. Applications lose the real endpoint and blueprint on preflight requests, and an unrelated route's preflight can redirect to another view's URL. This needs a different mechanism before anyone works through the list below. #3 and #6 can be fixed on their own.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | OPTIONS requests lose their endpoint and blueprint, so blueprint hooks and endpoint-keyed checks stop running | `src/flask/sansio/app.py:660` |
| 2 | 🔴 BLOCKER | A shared endpoint lets an unrelated route's defaults redirect another route's preflight | `src/flask/sansio/app.py:663` |
| 3 | 🔴 BLOCKER | `flask routes` writes OPTIONS into the live rule, after which the user's view answers OPTIONS | `src/flask/cli.py:1078` |
| 4 | 🟡 DESIGN | Every reader of `url_map` now sees a phantom endpoint and no OPTIONS on the real rule | `src/flask/cli.py:1075` |
| 5 | 🟡 DESIGN | The shared `App` base adds rules that only the `Flask` subclass can serve | `src/flask/app.py:362` |
| 6 | 🟡 DESIGN | A view that lists OPTIONS itself now takes over the automatic response | `src/flask/sansio/app.py:630` |
| 7 | 🟡 DESIGN | The new routing has no test that fails without it | `tests/test_basic.py` |

---

### 🔴 1 · OPTIONS requests lose their endpoint and blueprint, so blueprint hooks and endpoint-keyed checks stop running

`src/flask/sansio/app.py:660` · Applications that add CORS headers in a blueprint `after_request`, or check `request.endpoint` in an app-level `before_request`, now handle every preflight request incorrectly.

The diff adds a second rule for each route, and every one of them has the same endpoint:

```python
if provide_automatic_options:
    try:
        self.url_map.add(
            self.url_rule_class(
                rule,
                methods={"OPTIONS"},
                endpoint="_automatic_options",   # ← no blueprint prefix, not the route's endpoint
                **options,
            )
        )
```

An OPTIONS request now matches that rule. So `request.endpoint` is `_automatic_options`, and `request.blueprint` / `request.blueprints` are empty. Flask chooses blueprint `url_value_preprocessor`, `before_request`, `after_request` and error handlers from `request.blueprints`, so none of them run.

I ran this against both trees. The app has blueprint `api` with `after_request` setting `Access-Control-Allow-Origin: *`, a route `/api/items`, a public route `/health`, and an app `before_request` that returns 401 unless `request.endpoint in {"health"}`:

```pycon
# main
OPTIONS /api/items -> 401 *
OPTIONS /health    -> 200 ['GET', 'HEAD', 'OPTIONS']
# this PR
OPTIONS /api/items -> 401 None
OPTIONS /health    -> 401 []
```

The finders also showed a blueprint `before_request` that aborts OPTIONS with 403 on main returning 200 on this PR, because it never runs. The PR description does not mention any of this.

> 🔧 **Fix:** during an automatic OPTIONS request, `request.endpoint`, `request.blueprint` and `request.url_rule` identify the route being asked about, the same as on main. The PR's goal of no per-request OPTIONS check in `dispatch_request` has to be met some other way.

---

### 🔴 2 · A shared endpoint lets an unrelated route's defaults redirect another route's preflight

`src/flask/sansio/app.py:663` · A CORS preflight to a route with an integer argument can get a 308 redirect to a different view's URL, and browsers fail a redirected preflight.

Every automatic rule is built with the same endpoint and copies the route's `options`, including `defaults`:

```python
self.url_rule_class(
    rule,
    methods={"OPTIONS"},
    endpoint="_automatic_options",
    **options,
)
```

Werkzeug's default redirect (`get_default_redirect` → `Rule.provides_defaults_for`) treats every rule with the same endpoint and the same argument names as one resource. So a route registered as `/a/` with `defaults={"page": 1}` now "provides defaults" for any other route that takes `<int:page>`.

I ran this against both trees with `listing` on `/a/` (`defaults={"page": 1}`) and `/b/<int:page>`, and a separate view `other` on `/c/<int:page>`:

```pycon
# main
OPTIONS /c/1 200 None
GET /c/1 200 None
# this PR
OPTIONS /c/1 308 http://localhost/a/
GET /c/1 200 None
```

> 🔧 **Fix:** an automatic OPTIONS rule is grouped only with the rules of its own route, so OPTIONS on `/c/1` answers `200` with `Allow`. The existing same-endpoint redirect, `/b/1` → `/a/`, still applies.

---

### 🔴 3 · `flask routes` writes OPTIONS into the live rule, after which the user's view answers OPTIONS

`src/flask/cli.py:1078` · Any process that runs the routes command and then serves requests on the same app loses automatic OPTIONS on every route, for example a test using `app.test_cli_runner()`.

The new loop in `routes_command` takes the rule's own `methods` set and adds to it in place:

```python
methods = rule.methods or set()        # ← the Rule's own set, not a copy

if getattr(rule, "provide_automatic_options", False):
    methods.add("OPTIONS")             # ← permanently widens the rule
```

Werkzeug checks `rule.methods` during matching. The real rule now accepts OPTIONS and is matched before the `_automatic_options` rule, and `dispatch_request` no longer has the special case that used to catch this.

I ran this against both trees with `@app.get("/r")` returning `"view ran"`, then `test_cli_runner().invoke(routes_command)`, then `client.options("/r").data`:

```pycon
# main
b''
# this PR
b'view ran'
```

> 🔧 **Fix:** displaying routes leaves every rule's `methods` unchanged, and `--all-methods` still lists OPTIONS for routes that get automatic options.

---

### 🟡 4 · Every reader of `url_map` now sees a phantom endpoint and no OPTIONS on the real rule

`src/flask/cli.py:1075` · Extensions and applications that walk `iter_rules()`, such as OpenAPI generators, sitemaps and CORS setup, or that build URLs by method, get a different rule map with no upgrade path.

The diff's own consumers already had to filter out the new rows. First, the routes command:

```python
if rule.endpoint == "_automatic_options":
    continue
```

Second, the match-order test at `tests/test_cli.py:485`:

```python
match_order = [
    r.endpoint
    for r in app.url_map.iter_rules()
    if r.endpoint != "_automatic_options"
]
```

Any code outside this repository that walks the rules gets one extra `_automatic_options` rule per route (the `static` route included), and none of them belongs to a blueprint. The real rule's `methods` no longer contain OPTIONS. The finders confirmed these effects on both trees:

- `url_for("api.x", _method="OPTIONS")` returned a URL on main and raises `BuildError` on this PR.
- `url_for("_automatic_options", ...)` now builds a URL.
- A user route with `endpoint="_automatic_options"` used to register and now raises `AssertionError`.

> 🔧 **Fix:** the shape of the rule map that applications can see stays as it was on main: one rule per route, with OPTIONS in its methods. If the shape must change, the release notes say so and the endpoint name is formally reserved.

---

### 🟡 5 · The shared `App` base adds rules that only the `Flask` subclass can serve

`src/flask/app.py:362` · Other frameworks built on `flask.sansio.app.App`, Quart in particular, now get an OPTIONS rule for every route but no view to serve it.

Only `Flask.__init__` registers the view behind the endpoint:

```python
self.view_functions["_automatic_options"] = _options_view
```

The rule itself is added in the base class, `sansio/app.py:660` (card #1). `_automatic_options` is now a string that has to match in `sansio/app.py`, `app.py`, `cli.py` and the tests, and in any subclass outside this repository.

A finder ran a minimal `App` subclass on this PR. Its OPTIONS request matched the `_automatic_options` rule, which has no `provide_automatic_options` attribute, and that endpoint is not in `view_functions`.

How this plays out in Quart is inferred from its source, not run, because Quart is not installed here. Its dispatch would skip its own automatic-options check, then fail with `KeyError` and return a 500.

> 🔧 **Fix:** the layer that adds the automatic OPTIONS rule also guarantees something can answer it. Subclasses of `sansio.App` need no new registration step to keep OPTIONS working.

---

### 🟡 6 · A view that lists OPTIONS itself now takes over the automatic response

`src/flask/sansio/app.py:630` · Two kinds of route that got the automatic OPTIONS response on main now run the user's view for OPTIONS, with no `Allow` header.

The diff moves the `required_methods` merge in front of the automatic-options decision:

```python
methods = {item.upper() for item in methods}
# Methods that should always be added
methods |= set(getattr(view_func, "required_methods", ()))
```

The first affected case is a view with `required_methods=["OPTIONS"]`. On main it still got automatic options. On this PR the `"OPTIONS" not in methods` default turns automatic options off.

The second case is a route with `methods=["GET", "OPTIONS"]` and `provide_automatic_options=True`. Here the real rule now matches OPTIONS before the automatic rule does.

The finders ran both cases against both trees. Main returned `200 b''` with `Allow: GET, HEAD, OPTIONS`. This PR returned the view's own body with no `Allow` header. The parameter's documentation (`sansio/scaffold.py:436`) still says it will "respond to `OPTIONS` requests automatically". This diff mixes that change in with the restructuring, and the PR description doesn't mention it.

> 🔧 **Fix:** explicit `provide_automatic_options=True` and `required_methods` give the same OPTIONS response as on main. If not, the change is documented as intended and tested.

---

### 🟡 7 · The new routing has no test that fails without it

The changes are in `src/flask/sansio/app.py`, `src/flask/app.py` and `src/flask/cli.py`. One finder ran the head branch's options, routes and gc tests against main's code, and all 17 passed. That includes the new `test_options_view_args`, because main never called a view for OPTIONS. None of these tests catches the behavior this change alters:

| Case | Input | Expected |
|---|---|---|
| blueprint hooks on preflight | blueprint with `after_request` setting a header; `OPTIONS /bp/x` | header present; `request.blueprint` is the blueprint's name |
| endpoint seen by app hooks | app `before_request` recording `request.endpoint`; OPTIONS to route `y` | records `y` |
| defaults redirect across routes | `/a/` with `defaults={"page":1}`, unrelated `/c/<int:page>`; `OPTIONS /c/1` | `200` with `Allow`, no redirect |
| routes command then request | invoke `routes`, then `OPTIONS /r` | automatic response with an empty body, and `rule.methods` unchanged |
| precedence when OPTIONS is listed | `required_methods=["OPTIONS"]`; `methods=["GET","OPTIONS"]` with `provide_automatic_options=True` | the intended responder, asserted |
| non-Flask `App` subclass | minimal `sansio.App` subclass with one route | OPTIONS can still be answered |

> 🔧 **Fix:** each row has a test that fails if the routing change is reverted, and the existing `test_options_*` and `TestRoutes` tests keep passing.
