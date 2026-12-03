## 🟠 Ship after #1, #2, #3.

Three things must be fixed before merge. OPTIONS requests now skip blueprint hooks, OPTIONS on one route can redirect to an unrelated route, and running `flask routes` changes how the running app answers OPTIONS. #4–#8 can be fixed in this PR or in a follow-up.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | OPTIONS requests no longer belong to their blueprint, so blueprint auth and CORS hooks stop running | `src/flask/sansio/app.py:660` |
| 2 | 🔴 BLOCKER | All automatic-options rules share one endpoint, so OPTIONS on one route can redirect to another | `src/flask/sansio/app.py:660` |
| 3 | 🔴 BLOCKER | `flask routes` writes OPTIONS into the live rules and reroutes later OPTIONS requests to the user's view | `src/flask/cli.py:1078` |
| 4 | 🟡 DESIGN | `except Exception: pass` turns any failure to add the internal rule into a silent 405 at runtime | `src/flask/sansio/app.py:660` |
| 5 | 🟡 DESIGN | `rule.methods` no longer includes OPTIONS, and only `flask routes` re-derives it | `src/flask/sansio/app.py:645` |
| 6 | 🟡 DESIGN | The sansio layer registers a rule whose view only the `Flask` subclass provides | `src/flask/app.py:362` |
| 7 | 🟡 DESIGN | An explicit OPTIONS method together with `provide_automatic_options=True` now runs the user's view | `src/flask/sansio/app.py:632` |
| 8 | 🟡 DESIGN | The new routing path has no test that fails without it | `src/flask/sansio/app.py`, `src/flask/cli.py` |

---

### 🔴 1 · OPTIONS requests no longer belong to their blueprint, so blueprint auth and CORS hooks stop running

`src/flask/sansio/app.py:660` · Any app that guards or decorates a blueprint with `before_request` or `after_request` hooks now has its OPTIONS requests skip those hooks: a CORS preflight loses its headers, and a blueprint auth check no longer refuses OPTIONS.

The diff adds a second rule for every route, and every such rule uses the same endpoint:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",   # ← every OPTIONS request now matches this endpoint
                        **options,
                    )
                )
```

Flask works out the request's blueprint from the matched endpoint, in `Request.blueprint` at `src/flask/wrappers.py:172`:

```python
        endpoint = self.endpoint

        if endpoint is not None and "." in endpoint:   # ← "_automatic_options" has no "api." prefix
            return endpoint.rpartition(".")[0]

        return None
```

The test app has a blueprint `api` whose `before_request` aborts with 403 when `X-Token` is missing and whose `after_request` sets `Access-Control-Allow-Origin: *`. Sending `OPTIONS /api/items` (`status, ACAO header`) gives:

```pycon
# main
blueprint OPTIONS: 403 *
# this PR
blueprint OPTIONS: 200 None
```

The same mechanism also changes `request.endpoint` during OPTIONS. It is now `"_automatic_options"` instead of the view's endpoint, so an app-level allowlist keyed on endpoint names now rejects preflight requests (a finder observed 200 → 401). Blueprint `url_value_preprocessor`s and error handlers are skipped too.

> 🔧 **Fix:** an automatic OPTIONS request still resolves to the original rule's endpoint and blueprint, so blueprint and app hooks see what they saw before; the automatic `Allow` response stays unchanged.

---

### 🔴 2 · All automatic-options rules share one endpoint, so OPTIONS on one route can redirect to another

`src/flask/sansio/app.py:660` · Werkzeug treats every rule with the same endpoint as a URL for the same view. With one `_automatic_options` endpoint for the whole app, an OPTIONS request to one view can get a 308 to another view's URL, and a CORS preflight cannot follow a redirect.

When a rule matches, Werkzeug checks all the other rules with the same endpoint to see whether one of them provides defaults, at `werkzeug/routing/map.py:729` (installed 3.1.9):

```python
        for r in self.map._rules_by_endpoint[rule.endpoint]:   # ← now holds every route's internal rule
            # every rule that comes after this one, including ourself
            # has a lower priority for the defaults.  We order the ones
            # with the highest priority up for building.
            if r is rule:
                break
            if r.provides_defaults_for(rule) and r.suitable_for(values, method):
                values.update(r.defaults)  # type: ignore
                domain_part, path = r.build(values)  # type: ignore
                return self.make_redirect_url(path, query_args, domain_part=domain_part)
```

The test app has a common pagination setup: view `a` at `/a/` with `defaults={"page": 1}` and at `/a/page/<int:page>`, and an unrelated view `b` at `/b/page/<int:page>`. Sending `OPTIONS /b/page/1` (`status, Location, Allow`) gives:

```pycon
# main
200 None ['GET', 'HEAD', 'OPTIONS']
# this PR
308 http://localhost/a/ []
```

The shared endpoint also means `url_for("_automatic_options", ...)` now builds a URL for whichever internal rule happens to match first.

> 🔧 **Fix:** no rule added for automatic OPTIONS takes part in the redirect-defaults or URL-building behaviour of another view; GET and OPTIONS on `/b/page/1` both answer 200 again.

---

### 🔴 3 · `flask routes` writes OPTIONS into the live rules and reroutes later OPTIONS requests to the user's view

`src/flask/cli.py:1078` · After `flask routes` runs in a process, every automatic-options route in that process sends OPTIONS to its GET view instead of the automatic response. This hits tests that use `CliRunner` and then make requests on the same app, and any long-lived process that runs the command.

The display loop takes a reference to the rule's own method set and adds to it:

```python
        methods = rule.methods or set()          # ← the Rule's own set, not a copy

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")               # ← changes the rule the matcher reads
```

The test app has a view at `/m` that returns `"GET view"`. Sending `OPTIONS /m` before and after invoking `routes_command` (`status, body, Allow`) gives:

```pycon
# main
before flask routes: 200 b'' ['GET', 'HEAD', 'OPTIONS']
after flask routes:  200 b'' ['GET', 'HEAD', 'OPTIONS']
# this PR
before flask routes: 200 b'' ['GET', 'HEAD', 'OPTIONS']
after flask routes:  200 b'GET view' []
```

`test_all_methods` already runs `routes` twice on the same app and goes through this path. It only checks the printed text, so it stays blind to the change.

> 🔧 **Fix:** listing routes leaves every `Rule` exactly as it was; OPTIONS still shows in the listing for automatic-options routes.

---

### 🟡 4 · `except Exception: pass` turns any failure to add the internal rule into a silent 405 at runtime

`src/flask/sansio/app.py:660` · If a custom `url_rule_class` rejects the OPTIONS-only rule, or `Map.add` fails for any reason, the route silently loses OPTIONS support. The app starts without error and later answers OPTIONS with 405 and `Allow: GET, HEAD`, while `flask routes` still lists OPTIONS for it.

The guard is in the same block:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",
                        **options,
                    )
                )
            except Exception:
                pass                 # ← the error is swallowed; nobody learns the rule is missing
```

The description says this guard is meant to catch `DuplicateRuleError`. Werkzeug 3.1.9 has no such class, and `pyproject.toml` allows `werkzeug>=3.1.0`. On every supported version, then, `Map.add` does not refuse duplicates: a finder counted three identical internal rules after three registrations on `/d`. The only errors this `except` can catch today are real ones. A finder used a `Rule` subclass that rejects OPTIONS-only rules: main answered 200 with `Allow: GET, HEAD, OPTIONS`, and this PR answered 405 with `Allow: GET, HEAD`.

> 🔧 **Fix:** only a known duplicate is ignored; any other failure to register the automatic-options rule fails at registration time, and registering the same URL more than once keeps working.

---

### 🟡 5 · `rule.methods` no longer includes OPTIONS, and only `flask routes` re-derives it

`src/flask/sansio/app.py:645` · Any code that reads `Rule.methods` now loses OPTIONS for every route: extensions that build `Access-Control-Allow-Methods` or API docs from `iter_rules()`, and `url_for(endpoint, _method="OPTIONS")`, which used to return the URL and now raises `BuildError`.

The rule is now built from the user's methods only:

```python
        rule_obj = self.url_rule_class(
            rule, methods=methods, endpoint=endpoint, **options
        )
        rule_obj.provide_automatic_options = provide_automatic_options  # type: ignore[attr-defined]
```

The diff fixes this for one reader by adding a second copy of the rule "automatic options means OPTIONS is allowed", in the routes command at `src/flask/cli.py:1078`:

```python
        methods = rule.methods or set()

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")
```

Every reader outside Flask now has to learn that same rule. The documented parameter in `src/flask/sansio/scaffold.py:436` still says "Add the `OPTIONS` method and respond to `OPTIONS` requests automatically", which this change no longer does.

> 🔧 **Fix:** either `Rule.methods` keeps reporting OPTIONS for automatic-options routes, or the change is announced as a breaking change in the changelog and the parameter docs; the routes listing and `url_for(..., _method="OPTIONS")` agree with whichever is chosen.

---

### 🟡 6 · The sansio layer registers a rule whose view only the `Flask` subclass provides

`src/flask/app.py:362` · Any framework built on `flask.sansio.App` other than `Flask`, Quart being the one the sansio split exists for, now gets an `_automatic_options` rule on every route and no view function for it.

The view is registered only in the WSGI subclass's constructor:

```python
        self.view_functions["_automatic_options"] = _options_view
```

The rule pointing at that view is added unconditionally in the shared base class, `src/flask/sansio/app.py:660` (see #1). A finder built an `App` subclass directly. Under this PR, `add_url_rule("/s", ...)` produces `('/s','s',['GET','HEAD'])` plus `('/s','_automatic_options',['OPTIONS'])`, and `"_automatic_options" in view_functions` is `False`. An OPTIONS request in such a framework would match a rule with no view. Its own automatic-options check would never fire either, because the user's rule no longer lists OPTIONS. I did not run this against Quart itself.

> 🔧 **Fix:** the layer that adds the internal rule also guarantees its view exists, or the sansio contract states what a subclass must register; a non-`Flask` `App` subclass still answers OPTIONS automatically.

---

### 🟡 7 · An explicit OPTIONS method together with `provide_automatic_options=True` now runs the user's view

`src/flask/sansio/app.py:632` · A route that lists OPTIONS (directly, through `required_methods`, or through a `MethodView` with an `options()` method) and also sets `provide_automatic_options=True` used to get the automatic response. Now its own view runs, and the response has no `Allow` header.

The removed dispatch check used to override the matched rule whenever the flag was set. Now the user's rule already matches OPTIONS and comes before the internal one. `required_methods` is also merged into `methods` before the default is computed:

```python
        methods |= set(getattr(view_func, "required_methods", ()))

        if provide_automatic_options is None:
            provide_automatic_options = getattr(
                view_func, "provide_automatic_options", None
            )

            if provide_automatic_options is None:
                provide_automatic_options = (
                    "OPTIONS" not in methods          # ← required OPTIONS now turns the automatic response off
                    and self.config["PROVIDE_AUTOMATIC_OPTIONS"]
```

Two finders measured this independently. On main, `methods=["GET","OPTIONS"], provide_automatic_options=True` answers `200 b''` with `Allow: HEAD, GET, OPTIONS`; under this PR it answers `200 b'VIEW'` with no `Allow`. A view with `required_methods=["OPTIONS"]` changes the same way.

> 🔧 **Fix:** `provide_automatic_options=True` keeps meaning "Flask answers OPTIONS" whatever methods are listed, or the changelog records the new precedence; the default (flag unset, no OPTIONS listed) is unchanged.

---

### 🟡 8 · The new routing path has no test that fails without it

`src/flask/sansio/app.py` and `src/flask/cli.py` change. A finder reverted all three source files and ran `test_options_view_args`, `TestRoutes::test_all_methods` and `test_app_freed_on_zero_refcount`: all three passed against the old code. None of the edited or added tests pins the new mechanism, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| subdomain / host routes get their own OPTIONS rule | a `subdomain="api"` route and a `host=` route, OPTIONS on the matching and on a non-matching subdomain/host | 200 with the route's `Allow` on the match, 404 elsewhere |
| explicit OPTIONS with the automatic flag | `methods=["GET","OPTIONS"], provide_automatic_options=True` | the agreed precedence (#7) is asserted |
| mixed flags on one URL | one rule with `provide_automatic_options=False` (POST) and one default (GET) on the same path | OPTIONS answers 200 with `Allow` listing GET, HEAD, OPTIONS, POST |
| the internal rule cannot be added | a `url_rule_class` that rejects OPTIONS-only rules | the outcome agreed in #4 (registration fails, or something visible), never a silent 405 |

> 🔧 **Fix:** each row has a test that goes red with the change reverted, and the existing OPTIONS and `routes` tests keep passing.

---

Out of scope, but look at this: `_static_view` now serves the static folder of whichever app is current, not the app that registered it, so one app's `view_functions["static"]` called under another app's context serves the other app's files. The description announces the change, and no realistic caller was found.
