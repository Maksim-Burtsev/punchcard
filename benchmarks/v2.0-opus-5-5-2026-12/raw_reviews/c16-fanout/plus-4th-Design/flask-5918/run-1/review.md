## 🔴 Wrong shape. Talk before more code.

Don't merge this yet. Every automatic OPTIONS request now goes to one shared `_automatic_options` endpoint, and that one choice causes #1 and #2, so the mechanism needs rethinking, not patching. #3 and #4 are smaller regressions that block on their own, and #5–#7 can follow.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Automatic OPTIONS responses skip every blueprint hook and lose their endpoint | `src/flask/sansio/app.py:660` |
| 2 | 🔴 BLOCKER | One shared endpoint for every OPTIONS rule makes werkzeug redirect preflights to unrelated routes | `src/flask/sansio/app.py:662` |
| 3 | 🔴 BLOCKER | `flask routes` writes OPTIONS into the live rule and takes over OPTIONS dispatch | `src/flask/cli.py:1078` |
| 4 | 🔴 BLOCKER | A view that declares OPTIONS loses the automatic response it was promised | `src/flask/sansio/app.py:630` |
| 5 | 🟡 DESIGN | The shared sansio layer now emits a route that only the WSGI `Flask` class can serve | `src/flask/app.py:362` |
| 6 | 🟡 DESIGN | Every `url_map` consumer now has to know about the `_automatic_options` rules | `src/flask/cli.py:1075` |
| 7 | 🟡 DESIGN | The new test does not reproduce what the change fixes | `tests/test_basic.py` |

---

### 🔴 1 · Automatic OPTIONS responses skip every blueprint hook and lose their endpoint

`src/flask/sansio/app.py:660` · Apps that answer CORS preflights from a blueprint's `after_request` stop sending those headers, and any app-level `before_request` keyed on `request.endpoint` sees the wrong endpoint.

The diff matches OPTIONS against a second rule whose endpoint has no blueprint prefix:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",   # ← no "bp." prefix, whatever registered the route
```

`Request.blueprint` at `src/flask/wrappers.py:173` works out the blueprint from that endpoint, so it is now `None`:

```python
        endpoint = self.endpoint

        if endpoint is not None and "." in endpoint:
            return endpoint.rpartition(".")[0]
```

`process_response` at `src/flask/app.py:1403` walks `request.blueprints`, so the blueprint's `after_request` never runs. The same holds for its `before_request`, `url_value_preprocessor`, teardown and error handlers:

```python
        for name in chain(ctx.request.blueprints, (None,)):
            if name in self.after_request_funcs:
```

I ran a blueprint route `/items` whose `after_request` sets `Access-Control-Allow-Origin: *`, plus the routes for #2 and #3, against both trees:

```pycon
# main
OPTIONS /items 200 *
# this PR
OPTIONS /items 200 None
```

A finder also showed an app-level allowlist `if request.endpoint not in {"pub"}: abort(401)` returning 200 on main and 401 on this PR for `OPTIONS /pub`.

> 🔧 **Fix:** An automatic OPTIONS response must run with the matched route's own endpoint, blueprint and hooks, as it did before. The `#5916` view-args case must still work.

---

### 🔴 2 · One shared endpoint for every OPTIONS rule makes werkzeug redirect preflights to unrelated routes

`src/flask/sansio/app.py:662` · A preflight to one route can get a 308 to a different view's URL, and browsers fail preflights that redirect.

Every route's OPTIONS rule is added under the same endpoint and copies that route's `**options`, including `defaults` and `alias`:

```python
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",
                        **options,                       # ← defaults/alias copied onto a shared endpoint
```

Werkzeug's default-redirect and alias logic treat every rule under one endpoint as interchangeable spellings of the same view. With `@app.route("/a/", defaults={"page": 1})` and an unrelated `@app.route("/b/<int:page>")`, here are the runs:

```pycon
# main
OPTIONS /b/1 200 None
# this PR
OPTIONS /b/1 308 http://localhost/a/
```

A finder reproduced the alias case too: `OPTIONS /old` (an `alias=True` rule for `/new`) redirects to `/new` on main and to an unrelated `/z` on this PR. Werkzeug 3.1.9 has no duplicate-rule check (`Map.add` only appends), so the `except Exception: pass` never fires. One `_automatic_options` rule piles up per `add_url_rule` call, and the endpoint pool grows with the app. The description calls this "just messy", but it does not mention these redirects.

> 🔧 **Fix:** An OPTIONS match for a route must never resolve, redirect or build against another route's rule. Routes with `defaults`, `alias` and `redirect_to` must keep their current OPTIONS behavior.

---

### 🔴 3 · `flask routes` writes OPTIONS into the live rule and takes over OPTIONS dispatch

`src/flask/cli.py:1078` · After `flask routes` runs in-process (CliRunner tests, a shell), OPTIONS requests reach the user's GET view with no `Allow` header.

The routes command takes the rule's own method set and adds to it:

```python
        methods = rule.methods or set()          # ← aliases the live Rule.methods

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")               # ← mutates the url_map
```

Werkzeug reads `rule.methods` at match time, so the user rule now matches OPTIONS before the internal rule does. I ran this after invoking `routes_command` on an app with `@app.get("/x")`:

```pycon
# main
OPTIONS /x after `flask routes` 200 b'' OPTIONS, GET, HEAD
# this PR
OPTIONS /x after `flask routes` 200 b'x-view' None
```

> 🔧 **Fix:** Listing routes must not change any rule in the app's `url_map`. The `routes` output must stay as it is in this PR.

---

### 🔴 4 · A view that declares OPTIONS loses the automatic response it was promised

`src/flask/sansio/app.py:630` · A view with `required_methods = ["OPTIONS"]`, or one registered with `methods=["GET", "OPTIONS"], provide_automatic_options=True`, now has its own body answer OPTIONS instead of the automatic response.

The diff merges `required_methods` into `methods` before the default is computed. On main, the merge came after:

```python
        methods = {item.upper() for item in methods}
        # Methods that should always be added
        methods |= set(getattr(view_func, "required_methods", ()))
```

So the default check at `src/flask/sansio/app.py:640` now sees OPTIONS and turns automatic options off:

```python
                provide_automatic_options = (
                    "OPTIONS" not in methods
                    and self.config["PROVIDE_AUTOMATIC_OPTIONS"]
                )
```

For the explicit `provide_automatic_options=True` case, OPTIONS stays in the user rule, which is added first and wins the match. The dispatch-time check that used to override it has been removed. I ran both:

```pycon
# main
/r 200 b'' GET, HEAD, OPTIONS
/e 200 b'' GET, HEAD, OPTIONS
# this PR
/r 200 b'view:OPTIONS' None
/e 200 b'explicit-view' None
```

> 🔧 **Fix:** When `provide_automatic_options` resolves to true, explicitly or through `required_methods`, OPTIONS must get the automatic response. Views that only list OPTIONS in `methods` must still handle it themselves.

---

### 🟡 5 · The shared sansio layer now emits a route that only the WSGI `Flask` class can serve

`src/flask/app.py:362` · Any other `sansio.App` subclass, Quart for example, matches OPTIONS to an endpoint it has no view for and returns a 500.

`sansio/App.add_url_rule` creates the `_automatic_options` rule (see #1), but the view behind it is registered only in `Flask.__init__`:

```python
        self.view_functions["_automatic_options"] = _options_view
```

`src/flask/sansio/README.md` says that this folder "can be used by alternative Flask implementations, for example Quart". A finder ran a minimal `App` subclass with main's dispatch logic: on main it handled OPTIONS, and on this PR it raised `KeyError: '_automatic_options'`. Quart itself is not installed, so that exact run was not done against Quart.

> 🔧 **Fix:** The routing that sansio produces must be servable by any `sansio.App` subclass without Flask-only registration. Flask's own OPTIONS handling must keep working.

---

### 🟡 6 · Every `url_map` consumer now has to know about the `_automatic_options` rules

`src/flask/cli.py:1075` · Extensions and tools that walk `app.url_map` see an extra pseudo-route per registration and user rules without OPTIONS. Only Flask's own CLI was taught to hide this.

The CLI has to filter the literal:

```python
        if rule.endpoint == "_automatic_options":
            continue
```

The test at `tests/test_cli.py:485` has to filter it too:

```python
        match_order = [
            r.endpoint
            for r in app.url_map.iter_rules()
            if r.endpoint != "_automatic_options"
        ]
```

The string now appears at four sites across `sansio/app.py`, `app.py`, `cli.py` and `test_cli.py`, and every third-party reader of `iter_rules()` would need a fifth copy. A finder also showed that `rule.methods` drops OPTIONS, so `url_for("y", _method="OPTIONS")` now raises `BuildError` where main returned `/y`. The changelog does not mention this change to a public shape.

> 🔧 **Fix:** Internal rules must stay invisible to code that enumerates `url_map`, or the change must be documented as a published break. `flask routes` must keep showing OPTIONS for routes that provide it.

---

### 🟡 7 · The new test does not reproduce what the change fixes

`src/flask/sansio/app.py`, `src/flask/cli.py` and `src/flask/app.py` change. A finder ran `test_options_view_args` against main's code and it printed `1 passed`, so no test in the diff goes red if the change is reverted:

| Case | Input | Expected |
|---|---|---|
| the #5916 symptom itself | the request from the issue that failed on main | it fails on main and passes here |
| automatic OPTIONS routed as a route | an app `before_request` recording `request.endpoint` and `request.url_rule.methods` on an OPTIONS request | the value the design intends, asserted explicitly |

> 🔧 **Fix:** At least one test goes red with this change reverted, and the existing OPTIONS tests in `test_basic.py` and `test_views.py` keep passing.

Out of scope, but look at this: `_static_view` is now one function shared by every app, so `A.view_functions["static"]` called while app B is active serves B's static folder.
