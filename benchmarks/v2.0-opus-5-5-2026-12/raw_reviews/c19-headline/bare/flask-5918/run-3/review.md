I found four problems in this change, and three of them change behaviour that users can see. All four were reproduced with small scripts run against `src/`, comparing `d8eaaba` with `HEAD`; I did not run the full test suite.

## Findings

### 1. `flask routes` changes the app's actual routing (bug) — `src/flask/cli.py:1078-1081`
```python
methods = rule.methods or set()
if getattr(rule, "provide_automatic_options", False):
    methods.add("OPTIONS")
```
`rule.methods` is the rule's own set, not a copy, so this line permanently adds `OPTIONS` to every rule that has automatic options. After `routes_command` has run, the user's rule matches `OPTIONS` before the `_automatic_options` rule does, so the user's view function handles the OPTIONS request.

I reproduced it: before the command, rule `x` had `['GET', 'HEAD']` and OPTIONS was answered automatically. After invoking `routes_command`, it had `['GET', 'HEAD', 'OPTIONS']` and `OPTIONS /x` called the user's view. This matters wherever the CLI and the app share a process, such as tests or `app.cli.invoke`. Fix: `methods = set(rule.methods or ())`.

### 2. Automatic OPTIONS requests lose the blueprint context and `request.endpoint` (regression) — `src/flask/sansio/app.py:660-671`
OPTIONS requests now match an app-wide rule whose endpoint is `_automatic_options`. As a result:
- **`request.endpoint`** is `"_automatic_options"` instead of the real endpoint. Before: `['x']`; after: `['_automatic_options']`. Any `before_request` code that checks endpoints, such as auth exemption lists or per-endpoint logic, now sees a different value.
- **`request.blueprint`** is `None`, so the blueprint's `before_request`, `after_request`, `url_value_preprocessor` and error handlers no longer run for automatic OPTIONS. Before, `full_dispatch_request` ran them because the endpoint was `bp.y`. In the reproduction, a blueprint `before_request` was not called for `OPTIONS /y`.

The second point is a real risk for CORS-style `after_request` handlers on a blueprint, which commonly add headers to preflight responses. The description doesn't mention either change, and no test covers them.

### 3. `rule.methods` no longer includes `OPTIONS` (compatibility break) — `src/flask/sansio/app.py:645-649`
`OPTIONS` used to be added to the rule's methods and now isn't. Effects:
- `url_for("x", _method="OPTIONS")` now raises `BuildError` (it returned `/x` before; reproduced).
- Code or extensions that read `rule.methods` will see OPTIONS disappear. That includes API doc and spec generators, CORS extensions, and the test the PR itself had to change in `test_cli.py`.

This needs at least a `CHANGES.rst` entry, and probably a deliberate decision about whether it's acceptable.

### 4. `except Exception: pass` hides real errors (robustness) — `src/flask/sansio/app.py:670`
The block is only meant to ignore duplicate rules, but it swallows every error from `Rule` construction or `url_map.add`. If one of those fails, OPTIONS support for that URL silently disappears. Until `DuplicateRuleError` is available in Werkzeug 3.2, consider narrowing the catch or at least leaving a `TODO` pointing at it.

## Minor notes
- The internal rule is built with the same `**options` as the user's rule. If the user's rule sets `redirect_to=`, the `_automatic_options` rule redirects too, instead of answering OPTIONS.
- `view_functions["_automatic_options"]` is only registered in `flask.Flask.__init__`, but `sansio.App.add_url_rule` adds the rule. Other subclasses of `sansio.App`, such as Quart, will get the rule with no matching view and fail with `KeyError` on OPTIONS.
- Replacing the static view (`_static_view` using `app_ctx`) is fine and removes the weakref workaround.
- Test coverage: nothing tests OPTIONS on a blueprint route, `request.endpoint` during an automatic OPTIONS request, or running `flask routes` twice / followed by a request. Any one of those would have caught findings 1 or 2.
