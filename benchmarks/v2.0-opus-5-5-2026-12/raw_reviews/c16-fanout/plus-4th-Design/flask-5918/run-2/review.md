I asked the finders to stay targeted, but the Pass 2 finder ran the project's full test suite anyway. It ran in the scratch copies of base and head, not in your checkout, and those copies have now been deleted. Your repository has only its original worktree left.

## 🔴 Wrong shape. Talk before more code.

Moving automatic OPTIONS into its own route makes every OPTIONS request lose the identity of the route it belongs to, so blueprint hooks, endpoint checks and `defaults` redirects now behave differently. Agree on how OPTIONS keeps that identity before fixing anything else.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Automatic OPTIONS no longer runs the route's blueprint hooks | `src/flask/sansio/app.py:660` |
| 2 | 🔴 BLOCKER | One shared endpoint sends other views' OPTIONS requests to a `defaults` rule | `src/flask/sansio/app.py:663` |
| 3 | 🟡 DESIGN | `flask routes` writes OPTIONS into the live rule it is displaying | `src/flask/cli.py:1078` |
| 4 | 🟡 DESIGN | The sans-IO layer registers an endpoint that only `Flask` can serve | `src/flask/app.py:362` |
| 5 | 🟡 DESIGN | `except Exception: pass` hides every failure, and Werkzeug 3.1 never raises for the duplicates it was meant to absorb | `src/flask/sansio/app.py:670` |
| 6 | 🟡 DESIGN | User rules quietly stop listing OPTIONS in their methods | `src/flask/sansio/app.py:645` |
| 7 | 🔵 QUESTION | `required_methods` now decides whether automatic OPTIONS applies | `src/flask/sansio/app.py:630` |
| 8 | 🟡 DESIGN | The rerouted OPTIONS path has no test that goes red | `src/flask/sansio/app.py` |

---

### 🔴 1 · Automatic OPTIONS no longer runs the route's blueprint hooks

`src/flask/sansio/app.py:660` · Any blueprint that sets headers in `after_request` (CORS is the common case), or checks things in `before_request` or `url_value_preprocessor`, silently stops doing so for OPTIONS requests.

Every automatic OPTIONS request now matches this second rule. Its endpoint has no blueprint prefix:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",   # ← no "bp." prefix, the same name for every route
                        **options,
                    )
                )
```

`Request.blueprint` takes the blueprint name from the endpoint, at `src/flask/wrappers.py:174`:

```python
        if endpoint is not None and "." in endpoint:
            return endpoint.rpartition(".")[0]
```

`preprocess_request` picks which hooks to run from that name, at `src/flask/app.py:1370`, so for these requests only the app-level hooks run:

```python
        names = (None, *reversed(req.blueprints))   # ← now (None,) for every automatic OPTIONS
```

I ran an OPTIONS request against blueprint `api` (`url_prefix="/api"`) with route `/x/<int:id>`, a `url_value_preprocessor`, and an app-level `before_request` that prints the request's identity:

```pycon
# main
bp url_value_preprocessor ran api.x {'id': 5}
endpoint= api.x blueprint= api view_args= {'id': 5}
# this PR
endpoint= _automatic_options blueprint= None view_args= {'id': 5}
```

With a blueprint `after_request` that sets `Access-Control-Allow-Origin: *`, the OPTIONS response had the header on main and lost it on this PR (`*` → `None`). Nested blueprints lose their parents' hooks in the same way. The fix has to happen in the mechanism itself, because a single internal endpoint cannot carry each route's identity.

> 🔧 **Fix:** An automatic OPTIONS request must keep the matched route's `request.endpoint` and `request.blueprint`, and run that blueprint's hooks as it does on main. Allow headers and `provide_automatic_options=False` must keep behaving as they do today.

---

### 🔴 2 · One shared endpoint sends other views' OPTIONS requests to a `defaults` rule

`src/flask/sansio/app.py:663` · Werkzeug now treats every automatic-OPTIONS rule in the app as belonging to the same endpoint. A route registered with `defaults=` therefore "provides defaults for" unrelated routes, and their OPTIONS requests get a 308 redirect to the wrong URL.

The internal rule copies the user's `defaults`, `host` and `subdomain` options but gives every route the same endpoint name:

```python
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",
                        **options,   # ← defaults={"x": 1} copied onto a rule shared by all endpoints
                    )
```

I registered `/a/` with `defaults={"x": 1}` and `/a/<int:x>` on view `a`, and a separate view `b` at `/b/<int:x>`:

```pycon
# main
GET /b/1 200 OPTIONS /b/1 200 None
# this PR
GET /b/1 200 OPTIONS /b/1 308 http://localhost/a/
```

The same shared name also means `url_for("_automatic_options")` now builds an arbitrary user URL (main raised `BuildError`). It also means `_automatic_options` is now reserved: a user view with that name raises the "overwriting an existing endpoint" `AssertionError`.

> 🔧 **Fix:** An OPTIONS request must never redirect differently from a GET to the same URL, and no internal rule may be buildable with `url_for` or share an endpoint across user routes.

---

### 🟡 3 · `flask routes` writes OPTIONS into the live rule it is displaying

`src/flask/cli.py:1078` · Running `routes` in the same process as the app (`FlaskCliRunner` in tests, or any embedded CLI) changes routing. Afterwards, OPTIONS requests go to the user's view and get no `Allow` header.

The CLI now has to rebuild a fact the router no longer stores, and it does that on the rule's own set rather than a copy:

```python
        methods = rule.methods or set()

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")   # ← mutates Rule.methods in place
```

Finders ran this on head: `methods ['GET','HEAD']` before `routes`, `['GET','HEAD','OPTIONS']` after (same object id), and then `OPTIONS /a` returned the view body `b'a'` with `Allow: None`. On main it stayed `b''` with `OPTIONS, HEAD, GET`. `tests/test_cli.py::test_all_methods` calls `invoke` twice on one app, so its second call already sees the rules the first call changed. What a rule accepts now has to be stitched together from the endpoint string and the attribute, in `cli.py` as well as in sansio.

> 🔧 **Fix:** Listing routes must not change the URL map. The methods `flask routes` shows for a rule must come from one place that the router also uses.

---

### 🟡 4 · The sans-IO layer registers an endpoint that only `Flask` can serve

`src/flask/app.py:362` · Alternative frameworks built on `flask.sansio.App` (Quart is the one named in `src/flask/sansio/README.md`) get `_automatic_options` rules that point at a view that doesn't exist, so automatic OPTIONS fails with `KeyError` and a 500.

The rule is added in `sansio/app.py:660-671`, but its view is bound only in `Flask.__init__`:

```python
        self.view_functions["_automatic_options"] = _options_view
```

A finder removed that entry from `view_functions` to simulate a non-`Flask` subclass: main answered `OPTIONS /a 200`, this PR raised `KeyError: '_automatic_options'` and returned 500. Quart is not installed here, so real Quart was not run. On main, any subclass that answered OPTIONS in `dispatch_request` by reading the user rule's `provide_automatic_options` now finds that rule never matches OPTIONS. The rule and the view it needs now live in different layers, and the sans-IO layer documents neither the endpoint name nor the requirement.

> 🔧 **Fix:** Every rule the sans-IO `App` adds must be servable by any subclass of it, so the rule and the view behind it belong to one layer.

---

### 🟡 5 · `except Exception: pass` hides every failure, and Werkzeug 3.1 never raises for the duplicates it was meant to absorb

`src/flask/sansio/app.py:670` · When the internal rule can't be built, OPTIONS support for that route disappears without a trace: requests get 405. Meanwhile duplicate internal rules pile up, because Werkzeug 3.1.9 never rejects them.

The new handler drops whatever is raised:

```python
            except Exception:
                pass
```

In the installed Werkzeug 3.1.9, `Map.add` (`routing/map.py:170-181`) has no duplicate check. Registering `/z` with both `app.get` and `app.post` produced two identical `_automatic_options` rules, and the handler caught nothing. The only errors it can actually catch are real ones. With a custom `url_rule_class` that rejects the internal rule, a finder got `OPTIONS /k` → 200 on main and 405 on this PR, while `flask routes` still lists OPTIONS for that route. Every other `except Exception` in `src/` re-raises, logs or reports the error. This is the only one that discards it.

> 🔧 **Fix:** A failure to register automatic OPTIONS must surface at registration time, not as a 405 later. Registering two views for one URL must leave the map with the same rules as registering one.

---

### 🟡 6 · User rules quietly stop listing OPTIONS in their methods

`src/flask/sansio/app.py:645` · Code that reads `rule.methods` or builds URLs per method sees a different answer, and nothing in the change tells users.

OPTIONS is no longer added to the user's rule:

```python
        rule_obj = self.url_rule_class(
            rule, methods=methods, endpoint=endpoint, **options
        )
```

Finders found that `url_for("bp.item", id=1, _method="OPTIONS")` returned `/bp/1` on main and raises `BuildError ... Did you mean to use methods ['GET', 'HEAD']?` on this PR. During OPTIONS, `request.url_rule` is now the internal rule: its methods are only `{"OPTIONS"}` and it has no `provide_automatic_options` attribute. The commit adds no `CHANGES.rst` entry. The `url_map` output shown at `docs/blueprints.rst:99-101` (`(HEAD, OPTIONS, GET)`) is now wrong.

> 🔧 **Fix:** Either `rule.methods` and `url_for(_method="OPTIONS")` keep their current meaning, or the change ships with a changelog entry and corrected docs that say what replaced them.

---

### 🔵 7 · `required_methods` now decides whether automatic OPTIONS applies

`src/flask/sansio/app.py:630` · A view whose `required_methods` includes OPTIONS now handles OPTIONS itself, where on main Flask answered automatically. This change sits inside what looks like a tidy-up.

`required_methods` is now merged into `methods` before the automatic-OPTIONS decision reads it:

```python
        methods = {item.upper() for item in methods}
        # Methods that should always be added
        methods |= set(getattr(view_func, "required_methods", ()))

        if provide_automatic_options is None:
```

A finder ran this on both trees: main `pao True OPTIONS -> b''`, this PR `pao False OPTIONS -> b'view-body'`. Arguably the new behavior is more correct, but the description doesn't mention it and no test pins it. Was this intended, and does it belong in this change or a separate one?

> 🔧 **Fix:** Whichever behavior is intended is stated in the changelog and pinned by a test, and comes in a change separate from the routing restructure.

---

### 🟡 8 · The rerouted OPTIONS path has no test that goes red

`src/flask/sansio/app.py`, `src/flask/app.py` and `src/flask/cli.py` change, and no test reaches these cases. The new `test_options_view_args` was run on main and gave the same `GET, HEAD, OPTIONS` result, so it would stay green if this change were reverted:

| Case | Input | Expected |
|---|---|---|
| OPTIONS served for a URL with converters goes through the intended mechanism | `app.add_url_rule("/<a>/<b>", endpoint="add")`, then `OPTIONS /1/2` | an assertion that fails on main and passes here, not only `Allow` |
| one URL registered with two views | `@app.get("/d")` and `@app.post("/d")` with different functions | the URL map holds one automatic-OPTIONS entry, and `Allow` is `GET, HEAD, OPTIONS, POST` |
| `flask routes` leaves the map untouched | invoke `routes` once on a fresh app, then send `OPTIONS` to a GET route | `rule.methods` is unchanged and the response body is empty |
| `flask routes` for a rule with automatic OPTIONS turned off | `provide_automatic_options=False` on a route, `routes --all-methods` | OPTIONS is not listed for that endpoint |

> 🔧 **Fix:** Each row has a test that goes red with the change reverted, and the existing OPTIONS and routes tests keep passing.
