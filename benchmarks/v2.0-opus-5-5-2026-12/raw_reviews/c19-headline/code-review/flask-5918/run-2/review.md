7 findings (5 🔴 Important, 2 🟡 Nit):

1. 🔴 Important `src/flask/sansio/app.py:660`: Blueprint `before_request`, `after_request`, URL value preprocessors and error handlers no longer run for automatic OPTIONS requests. Every OPTIONS request now matches the shared `_automatic_options` rule, so `request.endpoint` is `_automatic_options` and `request.blueprint` is None. Any OPTIONS request to a blueprint route triggers this. Fix: keep the original endpoint on the OPTIONS rule, or handle OPTIONS during dispatch for the matched endpoint as before.

   Failure scenario: Repro: a blueprint has an `after_request` that sets `X-BP` and a `before_request` that records calls. `client.options('/bp/x')` returns 200 with no `X-BP` header and the `before_request` never runs. Blueprint CORS/auth hooks silently stop applying to preflight requests.

2. 🔴 Important `src/flask/cli.py:1078`: `flask routes` changes the live URL map. `methods = rule.methods or set()` is the rule's own set, and `methods.add("OPTIONS")` changes it in place. Afterwards OPTIONS requests go to the user's view instead of the automatic handler. Fix: copy the set first, e.g. `methods = set(rule.methods or ())`.

   Failure scenario: Repro: an app has `@app.get('/q')` returning 'q'. Before calling `routes_command`, `rule.methods` is {GET, HEAD}; after, it is {GET, HEAD, OPTIONS}. A later `client.options('/q')` returns body 'q' instead of the automatic OPTIONS response. This hits any process that calls the command, such as tests or a shell.

3. 🔴 Important `src/flask/sansio/app.py:645`: The route's own rule no longer includes OPTIONS in `rule.methods`, which changes public behavior. `url_for(endpoint, _method="OPTIONS")` now raises BuildError, and extensions that inspect `rule.methods` no longer see OPTIONS. This comes from removing the `required_methods.add("OPTIONS")` step. Fix: keep OPTIONS in the rule's methods, or document the change and handle building.

   Failure scenario: Repro: `url_for('bp.x', _method='OPTIONS')` raises "Could not build url for endpoint 'bp.x' ('OPTIONS'). Did you mean to use methods ['GET', 'HEAD']?". The same call worked before this change.

4. 🔴 Important `src/flask/sansio/app.py:670`: The shared sansio `App.add_url_rule` now adds `_automatic_options` rules, but only `flask.app.Flask.__init__` registers a view for that endpoint. Other subclasses of `sansio.App`, such as Quart, will route OPTIONS to an endpoint they have no view for. Fix: register the `_automatic_options` view in the sansio layer, or add the rule only in `Flask`.

   Failure scenario: A framework built on `flask.sansio.app.App` (for example Quart) receives an OPTIONS request. The router matches `_automatic_options`, and `self.view_functions['_automatic_options']` raises KeyError, so the client gets a 500 instead of an Allow response.

5. 🔴 Important `src/flask/sansio/app.py:670`: `except Exception: pass` hides every error raised while building or adding the automatic OPTIONS rule. If it fails, the route quietly loses OPTIONS support and nothing reports it. Fix: remove the try/except, or catch only the specific expected exception and log or re-raise the rest.

   Failure scenario: Example: a custom `url_rule_class` or extra rule options (such as `redirect_to` or `merge_slashes`) make `url_rule_class(..., endpoint='_automatic_options')` or `url_map.add` raise. The route registers without an OPTIONS handler, and OPTIONS requests get 405 with no error at startup.

6. 🟡 Nit `src/flask/app.py:362`: `_automatic_options` is a normal entry in `view_functions` and has no reserved-name check. A user endpoint with that name replaces the automatic OPTIONS handler for the whole app. A rule registered with that endpoint name is also hidden from `flask routes`. Fix: use a name that cannot collide, or raise an error when a user registers `_automatic_options`.

   Failure scenario: `app.add_url_rule('/foo', endpoint='_automatic_options', view_func=f)` raises an AssertionError for overwriting the mapping, or, after `app.view_functions` is updated directly, every OPTIONS request in the app goes to `f`.

7. 🟡 Nit `src/flask/cli.py:1101`: `flask routes -s match` no longer shows the real matching order. The `_automatic_options` rules take part in matching but are skipped in the output, and the test was changed to filter them out the same way. Users cannot see that an automatic OPTIONS rule might take priority over a custom OPTIONS route. Fix: document this, or show the automatic rules when `--all-methods` is passed.

   Failure scenario: An app has `GET /<int:i>` with automatic options plus a separate `OPTIONS /<int:i>` custom endpoint. `client.options('/1')` returns an empty automatic response, but the routes listing gives no sign that the automatic rule is matched.
