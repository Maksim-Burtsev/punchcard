## 🟠 Ship after #1, #2, #3.

Findings #1–#3 change what real OPTIONS requests return and must be fixed before merge. #4–#7 can be fixed in this PR or filed as follow-ups.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | OPTIONS requests stop running their blueprint's hooks, so a blueprint's access check no longer applies to them | `src/flask/sansio/app.py:660` |
| 2 | 🔴 BLOCKER | Every route's OPTIONS rule shares one endpoint, so Werkzeug redirects OPTIONS to an unrelated route | `src/flask/sansio/app.py:660` |
| 3 | 🔴 BLOCKER | Setting `provide_automatic_options=True` no longer forces automatic OPTIONS, despite the docs | `src/flask/sansio/app.py:632` |
| 4 | 🟡 DESIGN | `flask routes` writes OPTIONS into the live rule and changes how requests are dispatched | `src/flask/cli.py:1078` |
| 5 | 🟡 DESIGN | The sansio layer adds rules whose view only the `Flask` subclass registers | `src/flask/app.py:362` |
| 6 | 🟡 DESIGN | `url_map` changes shape and the internal endpoint name leaks to every consumer | `src/flask/cli.py:1075` |
| 7 | 🟡 DESIGN | The rerouted OPTIONS path has no test that fails on base | `src/flask/sansio/app.py` |

---

### 🔴 1 · OPTIONS requests stop running their blueprint's hooks, so a blueprint's access check no longer applies to them

`src/flask/sansio/app.py:660` · On every blueprint route, OPTIONS requests now skip the blueprint's `before_request`, `after_request`, URL-value preprocessors and error handlers.

The diff sends every automatic OPTIONS request to one endpoint, and that endpoint name has no blueprint prefix:

```python
if provide_automatic_options:
    try:
        self.url_map.add(
            self.url_rule_class(
                rule,
                methods={"OPTIONS"},
                endpoint="_automatic_options",   # ← request.endpoint for every OPTIONS; request.blueprints == []
                **options,
            )
        )
```

Flask chooses which blueprint hooks to run from `request.blueprints`, which is worked out from the endpoint. For example, the after-request loop at `src/flask/app.py:1403`:

```python
for name in chain(ctx.request.blueprints, (None,)):
    if name in self.after_request_funcs:
```

I ran this against both trees. A blueprint `bp` has `before_request` returning `"denied", 403`, plus a route `@bp.get("/x")`:

```pycon
# main
>>> c.options("/bp/x")
OPTIONS /bp/x -> 403 None
# this PR
>>> c.options("/bp/x")
OPTIONS /bp/x -> 200 GET, OPTIONS, HEAD
```

The finders saw the same thing elsewhere:
- Headers that a blueprint's `after_request` adds, such as CORS headers on a preflight, are missing.
- Blueprint error handlers are not used.
- Any code keyed on `request.endpoint` now sees `_automatic_options` instead of the matched route.

> 🔧 **Fix:** An automatic OPTIONS request must keep the matched route's endpoint and blueprint identity, so that blueprint hooks and error handlers run exactly as they did on base; GET, POST and other methods must behave as before.

---

### 🔴 2 · Every route's OPTIONS rule shares one endpoint, so Werkzeug redirects OPTIONS to an unrelated route

`src/flask/sansio/app.py:660` · A CORS preflight to one URL can get a 308 redirect to a different route that only happens to use the same argument names.

The same `endpoint="_automatic_options"` puts every route's OPTIONS rule under one Werkzeug endpoint. Werkzeug's `redirect_defaults` looks for a rule with the same endpoint whose defaults fit, and it now finds rules from unrelated routes. I ran this with `add_url_rule("/a/", endpoint="a", defaults={"n": 1})` and `add_url_rule("/b/<int:n>", endpoint="b")`:

```pycon
# main
>>> c.options("/b/1")
OPTIONS /b/1  -> 200 None
# this PR
>>> c.options("/b/1")
OPTIONS /b/1  -> 308 http://localhost/a/
```

GET `/b/1` still returns 200, so only OPTIONS is affected. Browsers do not follow a redirect on a preflight, so the request fails.

> 🔧 **Fix:** Automatic OPTIONS rules for different routes must not share a Werkzeug endpoint; OPTIONS to a URL must answer for that URL's own route, and a route's own `defaults` redirect must still work.

---

### 🔴 3 · Setting `provide_automatic_options=True` no longer forces automatic OPTIONS, despite the docs

`src/flask/sansio/app.py:632` · Views that rely on the documented "force enable" now receive the OPTIONS request themselves, and the response has no `Allow` header.

Base used to decide two things in dispatch, after the rule had matched: whether to answer OPTIONS automatically, and which methods to merge in. The diff now merges `required_methods` before computing the default, and leaves OPTIONS inside the user's own rule:

```python
methods |= set(getattr(view_func, "required_methods", ()))

if provide_automatic_options is None:
    provide_automatic_options = getattr(
        view_func, "provide_automatic_options", None
    )

    if provide_automatic_options is None:
        provide_automatic_options = (
            "OPTIONS" not in methods   # ← now sees required_methods → a view requiring OPTIONS loses automatic OPTIONS
```

`docs/api.rst:658` documents this flag as one that will "force enable or disable the automatic implementation". I ran it with `@app.route("/f", methods=["GET", "OPTIONS"], provide_automatic_options=True)`:

```pycon
# main
>>> c.options("/f")
OPTIONS /f    -> 200 b'' GET, HEAD, OPTIONS
# this PR
>>> c.options("/f")
OPTIONS /f    -> 200 b'view ran: OPTIONS' None
```

The user's rule matches first because it was added first, so the `_automatic_options` rule is never reached. A finder also confirmed that a view with `required_methods=["OPTIONS"]` changed from an automatic response to running the view.

> 🔧 **Fix:** When the flag is true, or when OPTIONS arrives only through `required_methods`, the response must still be automatic; an explicit `provide_automatic_options=False` must still hand OPTIONS to the view.

---

### 🟡 4 · `flask routes` writes OPTIONS into the live rule and changes how requests are dispatched

`src/flask/cli.py:1078` · After the routes command runs in a process, that process's app sends OPTIONS to the user's view instead of the automatic response.

The CLI takes Werkzeug's own `rule.methods` set by reference and adds to it:

```python
methods = rule.methods or set()

if getattr(rule, "provide_automatic_options", False):
    methods.add("OPTIONS")
```

Both finders confirmed the effect on the same app object. Before the command, `rule.methods` was `['GET', 'HEAD']`; afterwards it was `['GET', 'HEAD', 'OPTIONS']`, and `OPTIONS /m` returned `200 b'VIEW'` with no `Allow` header. This happens in any test suite that uses `test_cli_runner` and `test_client` on one app.

> 🔧 **Fix:** The routes listing must only read the URL map; each rule's `methods` must be identical before and after the command.

---

### 🟡 5 · The sansio layer adds rules whose view only the `Flask` subclass registers

`src/flask/app.py:362` · Any framework built on `sansio.App` without `Flask.__init__`, Quart for example, now gets `_automatic_options` rules with no view function behind them.

The view is registered only in the WSGI subclass:

```python
self.view_functions["_automatic_options"] = _options_view
```

The rule itself is added in `sansio/app.py`, which is the layer shared by other frameworks. A finder ran a plain `sansio.App` subclass. On head, the matched rule's endpoint was `_automatic_options`, `provide_automatic_options` was `None`, and `view_functions` had no entry for that endpoint. On base the matched rule carried the flag. So a subclass that keeps the old check in its own dispatch would never see the flag and would look up a view that does not exist. I did not run Quart itself.

> 🔧 **Fix:** The layer that adds the automatic-OPTIONS rule must also guarantee a view for it, or the rule must stay in the Flask layer; other sansio subclasses must keep working without changes.

---

### 🟡 6 · `url_map` changes shape and the internal endpoint name leaks to every consumer

`src/flask/cli.py:1075` · Extensions and user code that walk `url_map` or build URLs now see one extra `_automatic_options` rule per route, and rules whose `methods` no longer include OPTIONS.

The CLI had to learn about the internal name to hide it:

```python
if rule.endpoint == "_automatic_options":
    continue
```

The same string is also written in `src/flask/sansio/app.py:666` and `src/flask/app.py:362`. Any other code that iterates the map, such as API spec generators, sitemaps and CORS helpers, has to learn the same filter. The finders confirmed one consumer that breaks: `url_for("u", _method="OPTIONS")` returned `/u` on base and raises `BuildError` on head. The PR description mentions the CLI filter, but it does not say who else reads `rule.methods` or `iter_rules()`.

> 🔧 **Fix:** Either keep the internal rules out of the public `url_map` and `rule.methods` surface, or document the shape change as a breaking change in CHANGES with the one name consumers should filter on.

---

### 🟡 7 · The rerouted OPTIONS path has no test that fails on base

`src/flask/sansio/app.py`, `src/flask/cli.py` and `src/flask/app.py` change behaviour. The only new test, `test_options_view_args`, passes on base (`1 passed`, run against base `src`), so nothing would fail if the change were reverted. Cases #1–#3 are already pinned by their Fix lines; the cases below have no test at all:

| Case | Input | Expected |
|---|---|---|
| A route registered twice on one URL | `@app.get("/d")` and `@app.post("/d")` | exactly one automatic-OPTIONS rule for `/d` (head currently adds 2) |
| Endpoint seen during OPTIONS | app `before_request` records `request.endpoint`; `OPTIONS /e` | `request.endpoint == "e"` |
| Config disables automatic OPTIONS | `PROVIDE_AUTOMATIC_OPTIONS=False`, plain `@app.get` | OPTIONS returns 405 |
| CLI output for an opted-out rule | `provide_automatic_options=False` rule with `routes --all-methods` | no OPTIONS for that rule and no `_automatic_options` row |

> 🔧 **Fix:** Each row gets a test that fails with the change reverted or broken.

---

Out of scope, but worth a look: `_static_view` now serves the folder of whichever app is current rather than the app it was registered on. I only saw this matter when one app's view is called inside another app's request.
