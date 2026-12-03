## 🔴 Wrong shape. Talk before more code.

Don't merge this. Sending OPTIONS to one shared `_automatic_options` endpoint means a preflight request loses the matched route's endpoint and blueprint, and it makes Werkzeug redirect OPTIONS to unrelated URLs (#1 and #2). Those can't be fixed by small edits, so the dispatch design needs another look before #3–#7 matter.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Preflight requests skip blueprint hooks and see the internal endpoint | `src/flask/sansio/app.py:660` |
| 2 | 🔴 BLOCKER | One shared endpoint lets Werkzeug redirect OPTIONS to an unrelated route | `src/flask/sansio/app.py:666` |
| 3 | 🔴 BLOCKER | `flask routes` writes OPTIONS into the live rules, so later OPTIONS requests run the user's view | `src/flask/cli.py:1078` |
| 4 | 🟡 DESIGN | The sansio layer registers a rule whose view only `Flask` provides | `src/flask/app.py:362` |
| 5 | 🟡 DESIGN | User rules no longer list OPTIONS, so `url_for(..., _method="OPTIONS")` raises | `src/flask/sansio/app.py:645` |
| 6 | 🟡 DESIGN | `required_methods` now changes the automatic-OPTIONS default | `src/flask/sansio/app.py:632` |
| 7 | 🟡 DESIGN | No test goes red if the dispatch change is reverted | `src/flask/sansio/app.py` |

---

### 🔴 1 · Preflight requests skip blueprint hooks and see the internal endpoint

`src/flask/sansio/app.py:660` · Any app that handles CORS preflight in a blueprint's `after_request` or `before_request` stops sending those headers, and app-level hooks that check `request.endpoint` see `_automatic_options` instead of the route.

The diff adds a second rule for every route, and every one of these rules uses the same endpoint, at `src/flask/sansio/app.py:660`:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",  # ← every OPTIONS match now has this endpoint
                        **options,
                    )
                )
```

Flask works out the blueprint from the endpoint name, in `Request.blueprint` at `src/flask/wrappers.py:173`. An endpoint with no dot has no blueprint, so `preprocess_request`, `process_response` and teardown skip every blueprint-level function:

```python
        endpoint = self.endpoint

        if endpoint is not None and "." in endpoint:
            return endpoint.rpartition(".")[0]
```

I ran the same app against both trees. It has a blueprint `bp` with a `url_value_preprocessor`, a `before_request` and the route `/bp/thing/<int:id>`, and an app-level `before_request` that records `request.endpoint` and the rule's methods. These are the hooks that ran for `OPTIONS /bp/thing/3`:

```pycon
# main
[('bp_uvp', 'bp.thing', {'id': 3}), ('app_before', 'bp.thing', ['GET', 'HEAD', 'OPTIONS'], {'id': 3}), ('bp_before', 'bp.thing', 'bp')]
# this PR
[('app_before', '_automatic_options', ['OPTIONS'], {'id': 3})]
```

In a second run, a blueprint `after_request` that sets `Access-Control-Allow-Origin: *` sent the header on main and sent nothing on this PR. The PR description does not mention this change.

> 🔧 **Fix:** an automatic OPTIONS response must still report the matched route's endpoint and blueprint, and still run its blueprint hooks, as it did before this change. Plain GET/POST dispatch must keep working.

---

### 🔴 2 · One shared endpoint lets Werkzeug redirect OPTIONS to an unrelated route

`src/flask/sansio/app.py:666` · An OPTIONS request to one route can get a 308 redirect to a different route. A redirected CORS preflight fails in the browser.

Werkzeug treats rules with the same endpoint as the same resource. `Rule.provides_defaults_for` in `werkzeug/routing/rules.py:855` only compares the endpoint and the argument names:

```python
    def provides_defaults_for(self, rule: Rule) -> bool:
        """Check if this rule has defaults for a given rule.

        :internal:
        """
        return bool(
            not self.build_only
            and self.defaults
            and self.endpoint == rule.endpoint  # ← every automatic-OPTIONS rule is now "the same endpoint"
            and self != rule
            and self.arguments == rule.arguments
        )
```

The diff copies `**options`, including `defaults`, onto every `endpoint="_automatic_options"` rule. That lets a route's `defaults` reach the OPTIONS rule of any other route with the same argument names. The test app has `/a/` (endpoint `a`, `defaults={"page": 1}`), `/a/<int:page>` and an unrelated `/b/<int:page>`. Werkzeug's `alias=True` builds its redirect from the same shared endpoint, so a third case breaks the same way:

```pycon
# main
OPTIONS /b/1  200  Allow: HEAD, OPTIONS, GET
OPTIONS /old  308  http://localhost/new
# this PR
OPTIONS /b/1  308  http://localhost/a/
OPTIONS /old  308  http://localhost/z
```

`GET /b/1` returns 200 in both trees, so only OPTIONS is affected. On Werkzeug 3.1.9 nothing removes duplicate internal rules, so this endpoint's rule list grows with every route registered, and Werkzeug scans that list on each OPTIONS match.

> 🔧 **Fix:** a route's defaults or alias must never send another route's OPTIONS request somewhere else. `OPTIONS /b/1` returns 200 with the Allow header for `b`, and `/a/`'s own defaults redirect keeps working.

---

### 🔴 3 · `flask routes` writes OPTIONS into the live rules, so later OPTIONS requests run the user's view

`src/flask/cli.py:1078` · After `flask routes` runs in a process, OPTIONS requests in that process call the user's view instead of the automatic response, and the Allow header is gone. This hits any test suite that uses `test_cli_runner()` and then `test_client()`.

The new code in `routes_command` at `src/flask/cli.py:1078` takes the rule's own `methods` set, not a copy, and adds to it:

```python
        methods = rule.methods or set()

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")  # ← adds to Rule.methods, which Werkzeug's matcher reads
```

The test app has a view at `/x` that returns `"view:" + request.method`. I ran `routes_command` through `CliRunner` and then sent `OPTIONS /x`:

```pycon
# main
before routes ['GET', 'HEAD', 'OPTIONS']
after routes ['GET', 'HEAD', 'OPTIONS']
OPTIONS /x after routes 200 b'' GET, HEAD, OPTIONS []
# this PR
before routes ['GET', 'HEAD']
after routes ['GET', 'HEAD', 'OPTIONS']
OPTIONS /x after routes 200 b'view:OPTIONS' None ['OPTIONS']
```

The CLI needs this patch only because #5 took OPTIONS out of `Rule.methods`. Now the CLI has its own copy of the rule for which methods a route allows.

> 🔧 **Fix:** listing routes must not change any rule. OPTIONS still appears in `--all-methods` output and still dispatches to the automatic response after `routes` has run.

---

### 🟡 4 · The sansio layer registers a rule whose view only `Flask` provides

`src/flask/app.py:362` · Any other app built on `flask.sansio.app.App` (Quart is the known one) now matches OPTIONS to an endpoint it has no view for.

The view for the internal endpoint is registered only in `Flask.__init__`, at `src/flask/app.py:362`:

```python
        self.view_functions["_automatic_options"] = _options_view
```

The rule itself is added in the shared sansio `add_url_rule` (snippet in #1), so every sansio subclass gets it. A minimal `App` subclass with Flask's default config, a route `/z` and an OPTIONS match against its URL map:

```pycon
# main
sansio view_functions ['z']
sansio OPTIONS match z True <function z at 0x10b247a60>
# this PR
sansio view_functions ['z']
sansio OPTIONS match _automatic_options None None
```

The matched rule has no `provide_automatic_options` attribute and no view, so a subclass that still uses the old `getattr(rule, "provide_automatic_options")` check fails when it looks the view up. Quart isn't installed here, so I couldn't run its end-to-end 500. The string `"_automatic_options"` is now written separately in three source files: `app.py`, `sansio/app.py` and `cli.py`.

> 🔧 **Fix:** the rule and the view for automatic OPTIONS must live in the same layer, with the name defined once. A sansio subclass must either get both or neither.

---

### 🟡 5 · User rules no longer list OPTIONS, so `url_for(..., _method="OPTIONS")` raises

`src/flask/sansio/app.py:645` · Code that reads `Rule.methods` stops seeing OPTIONS on user routes: URL building for OPTIONS, `iter_rules()` walkers, OpenAPI or CORS tooling. It also starts seeing an extra `_automatic_options` rule for every route.

The user's rule is now built from `methods` without the `OPTIONS` that the deleted `required_methods.add("OPTIONS")` used to add, at `src/flask/sansio/app.py:645`:

```python
        rule_obj = self.url_rule_class(
            rule, methods=methods, endpoint=endpoint, **options
        )
```

The test app has a route `/r/<int:n>` with endpoint `r`. Inside a request context I ran `url_for("r", n=2, _method="OPTIONS")`:

```pycon
# main
/r/2
# this PR
BuildError
```

The 405 Allow header and `MapAdapter.allowed_methods()` still include OPTIONS through the internal rule. The PR edits `tests/test_cli.py:488` to filter out `_automatic_options`, which shows the internal rule already showing up in `iter_rules()`.

> 🔧 **Fix:** a route that gets automatic OPTIONS keeps reporting OPTIONS in its public rule, so URL building with `_method="OPTIONS"` and `iter_rules()` consumers keep working. The internal rule stays out of what `iter_rules()` shows users.

---

### 🟡 6 · `required_methods` now changes the automatic-OPTIONS default

`src/flask/sansio/app.py:632` · A view with `required_methods = ["OPTIONS"]` and no explicit `provide_automatic_options` used to get the automatic response. It now has its own body called for OPTIONS, with no Allow header.

The diff moves the `required_methods` merge to before the default is computed, at `src/flask/sansio/app.py:632`:

```python
        methods |= set(getattr(view_func, "required_methods", ()))

        if provide_automatic_options is None:
            provide_automatic_options = getattr(
                view_func, "provide_automatic_options", None
            )

            if provide_automatic_options is None:
                provide_automatic_options = (
                    "OPTIONS" not in methods  # ← now also sees required_methods
                    and self.config["PROVIDE_AUTOMATIC_OPTIONS"]
                )
```

On main, `OPTIONS /y` for such a view returned `200 b''` with `Allow: OPTIONS, HEAD, GET`. On this PR it returned the view's own body (`b'yview:OPTIONS'`) and no Allow header. The behavior change is hidden inside what reads as a tidy-up of the same function, and neither the description nor a test mentions it.

> 🔧 **Fix:** either keep the old default (computed from the declared methods only) or state the change and pin it with a test. Explicit `provide_automatic_options=True/False` keeps working as it does now.

---

### 🟡 7 · No test goes red if the dispatch change is reverted

`src/flask/sansio/app.py`, `src/flask/app.py` and `src/flask/cli.py` change. The added `test_options_view_args` also passes on the base commit: `OPTIONS /1/2` returned `200` with `['GET', 'HEAD', 'OPTIONS']` there. These cases have no test:

| Case | Input | Expected |
|---|---|---|
| the issue this change fixes (#5916) | the reproducing input from #5916 | fails on `d8eaaba8`, passes on this branch |
| `required_methods` containing OPTIONS | view with `required_methods = ["OPTIONS"]`, no `provide_automatic_options`, `OPTIONS /y` | the default this PR decides on, stated in the assertion |
| sansio subclass | `App` subclass with a route `/z`, match `OPTIONS /z` | the matched endpoint has a registered view, or no internal rule exists |
| URL building for OPTIONS | `url_for("r", n=2, _method="OPTIONS")` | returns `/r/2` |

> 🔧 **Fix:** each row has a test that fails with the change reverted, or that pins the new behavior on purpose. The existing `test_options_*` and `test_provide_automatic_options_*` tests keep passing.
