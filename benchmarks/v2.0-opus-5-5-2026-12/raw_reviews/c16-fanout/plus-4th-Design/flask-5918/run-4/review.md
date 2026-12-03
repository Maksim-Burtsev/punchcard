## 🔴 Wrong shape. Talk before more code.

All automatic-OPTIONS rules now share one synthetic endpoint, `_automatic_options`. That is the root cause of #1 and #2: an OPTIONS request loses its own endpoint and blueprint, and can be redirected to an unrelated route. Fixing them means changing the mechanism, not patching it, so settle the approach before fixing #3–#6.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | OPTIONS requests stop belonging to their blueprint, so blueprint hooks and CORS headers vanish from preflights | `src/flask/sansio/app.py:660` |
| 2 | 🔴 BLOCKER | A route with `defaults` now redirects OPTIONS requests for an unrelated route | `src/flask/sansio/app.py:660` |
| 3 | 🔴 BLOCKER | `flask routes` adds OPTIONS to the live rules, so later OPTIONS requests run the user's view | `src/flask/cli.py:1078` |
| 4 | 🟡 DESIGN | The sans-IO layer adds a rule whose view only the WSGI `Flask` class registers | `src/flask/app.py:362` |
| 5 | 🟡 DESIGN | The rule and endpoint shapes that consumers read changed without a migration | `src/flask/sansio/app.py:660` |
| 6 | 🟡 DESIGN | The new OPTIONS routing has no test for subdomain, host or required-method cases | `src/flask/sansio/app.py` |

---

### 🔴 1 · OPTIONS requests stop belonging to their blueprint, so blueprint hooks and CORS headers vanish from preflights

`src/flask/sansio/app.py:660` · Any app that puts guards, URL-value preprocessors or CORS headers on a blueprint loses them for every OPTIONS request.

Every auto-options route now gets a second rule, and they all share one endpoint name:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",   # ← same name for every route, no blueprint prefix
                        **options,
                    )
                )
```

`request.endpoint` comes from the matched rule, and `request.blueprint` comes from the endpoint name. So for an OPTIONS request the endpoint is `_automatic_options` and the blueprint is `None`. I ran a blueprint that adds `Access-Control-Allow-Origin` in `after_request`, plus an app hook that prints what it sees:

```pycon
# main
endpoint: api.items blueprint: api
200 ACAO: *
# this PR
endpoint: _automatic_options blueprint: None
200 ACAO: None
```

A finder also confirmed that a blueprint `before_request` calling `abort(403)` answered 403 to OPTIONS on main and 200 on this PR, and that blueprint URL-value preprocessors no longer run. The `url_rule.methods` that hooks see is now just `{'OPTIONS'}`, and `provide_automatic_options` is missing from it.

> 🔧 **Fix:** an OPTIONS request must still report the user's endpoint, blueprint and rule, so blueprint and app hooks behave as they did before; the automatic `Allow` response must keep working.

---

### 🔴 2 · A route with `defaults` now redirects OPTIONS requests for an unrelated route

`src/flask/sansio/app.py:660` · A CORS preflight to one route can get a 308 redirect to a different route's URL.

The internal rules all share one endpoint, and each copies the original rule's `**options`, including `defaults`. Werkzeug uses the endpoint to decide when to redirect to a default URL, in `Rule.provides_defaults_for` (`werkzeug/routing/rules.py:855`):

```python
    def provides_defaults_for(self, rule: Rule) -> bool:
        """Check if this rule has defaults for a given rule.

        :internal:
        """
        return bool(
            not self.build_only
            and self.defaults
            and self.endpoint == rule.endpoint   # ← now true for every pair of auto-options rules
            and self != rule
            and self.arguments == rule.arguments
```

I registered `/x/` with `defaults={"page": 1}` and an unrelated `/y/<int:page>`:

```pycon
# main
GET /y/1 -> 200 None None
OPTIONS /y/1 -> 200 None HEAD, OPTIONS, GET
# this PR
GET /y/1 -> 200 None None
OPTIONS /y/1 -> 308 http://localhost/x/ None
```

A finder saw the same with `alias=True`: an OPTIONS request to the alias was redirected to the first registered route (`/canon`), not to the alias's own target.

> 🔧 **Fix:** the OPTIONS response for a URL must never depend on rules registered for other endpoints; default and alias redirects for each endpoint must keep working as on main.

---

### 🔴 3 · `flask routes` adds OPTIONS to the live rules, so later OPTIONS requests run the user's view

`src/flask/cli.py:1078` · A test suite or tool that runs `flask routes` in-process and then sends OPTIONS gets the user's view body and no `Allow` header.

The new row-building code in `routes_command` takes the rule's own `methods` set and adds to it, instead of working on a copy:

```python
        methods = rule.methods or set()

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")   # ← adds to the routing rule's own set
```

Werkzeug reads `rule.methods` when it matches, so after the command the user's rule matches OPTIONS before the internal rule does:

```pycon
# main
200 b'' Allow: OPTIONS, GET, HEAD
# this PR
200 b'view ran for OPTIONS' Allow: None
```

> 🔧 **Fix:** `flask routes` must not change the app's routing state; the methods it displays, with and without `--all-methods`, stay as they are now.

---

### 🟡 4 · The sans-IO layer adds a rule whose view only the WSGI `Flask` class registers

`src/flask/app.py:362` · Any other framework built on `flask.sansio.App` gets a rule whose endpoint has no view, so OPTIONS requests in that framework hit a missing view.

`sansio/App.add_url_rule` adds the `_automatic_options` rule (`src/flask/sansio/app.py:660`), but the matching view is registered only in `Flask.__init__`:

```python
        self.view_functions["_automatic_options"] = _options_view
```

`src/flask/sansio/README.md` says this folder is "code that can be used by alternative Flask implementations, for example Quart". A finder subclassed `App` directly: on this PR an OPTIONS request matched `_automatic_options`, and that endpoint was not in `view_functions` (`False ['q']`). Quart is not installed, so I didn't run the downstream failure. The contract between the two layers is now just a shared string.

> 🔧 **Fix:** whichever layer adds the internal rule must also own its view, or state the contract explicitly for every `App` subclass; OPTIONS must keep working for `Flask` itself.

---

### 🟡 5 · The rule and endpoint shapes that consumers read changed without a migration

`src/flask/sansio/app.py:660` · Extensions, sitemap or API-spec generators, and any app code that reads `url_map` or `view_functions` see a different shape on this PR.

Three things change:
- `rule.methods` no longer contains OPTIONS, so `url_for(..., _method="OPTIONS")` now raises `BuildError`.
- `iter_rules()` now lists internal rules, one per registration, and they are duplicated because Werkzeug 3.1.9 has no duplicate check.
- `url_for("_automatic_options")` now builds a URL.

```pycon
# main
['GET', 'HEAD', 'OPTIONS']
['static', 'a']
/a
BuildError
# this PR
['GET', 'HEAD']
['static', '_automatic_options', '_automatic_options', 'a']
BuildError
/a
```

On this PR the third line is `url_for("a", _method="OPTIONS")` failing, and the fourth is `url_for("_automatic_options")` succeeding. `flask routes` had to add a filter for the new name, and every other consumer of `iter_rules()` will need the same. The name is also reserved now: a finder confirmed that a user endpoint called `_automatic_options` raises the "overwriting an existing endpoint" `AssertionError`.

> 🔧 **Fix:** state which parts of `url_map`, `rule.methods` and `view_functions` are public, and keep them stable for existing readers, or document the change with a changelog entry.

---

### 🟡 6 · The new OPTIONS routing has no test for subdomain, host or required-method cases

`src/flask/sansio/app.py` changes OPTIONS routing, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| Subdomain blueprint | blueprint with `subdomain="api"`, `SERVER_NAME="ex.com"`; `client.options("/y", base_url="http://api.ex.com")` | 200 with `Allow` of GET, HEAD, OPTIONS |
| `host_matching` and `static_host` | `Flask(host_matching=True, static_host="cdn")`; OPTIONS to a static file on `cdn` | 200 with an `Allow` header; 404 on the wrong host |
| View with `required_methods={"OPTIONS"}` | OPTIONS to that route | The automatic empty response as on main. On this PR the view runs instead, and the PR description doesn't say whether that is intended |

> 🔧 **Fix:** each row has a test that fails if the internal rule stops inheriting the original rule's options, or if `required_methods` handling changes; the existing OPTIONS tests keep passing.

---

Out of scope, but worth knowing: `except Exception: pass` never catches a duplicate on the installed Werkzeug 3.1.9 (its `Map.add` has no duplicate check), so every route keeps its own internal rule until Werkzeug 3.2. The PR description already accepts this.
