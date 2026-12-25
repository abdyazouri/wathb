"""«رسالة الترحيب» («الناس»): the message every new worker finds in the bell (notifications.welcome).

What is typed is kept when a field is refused. Saving changes the message for whoever registers from then on; what was
already sent stays as it was, and the page says how to reach the workers who have an account.
"""
from django.shortcuts import render
from django.urls import reverse

from adminweb.confirm import done as _done
from adminweb.views import panel_page
from notifications import welcome
from yawmiyati.request_ip import client_ip


@panel_page("welcome", section="people")
def message(request, admin, ctx):
    t = ctx["t"]
    current = welcome.current()
    values = {"enabled": current.enabled, "title": current.title, "body": current.body}
    errors = {}
    if request.method == "POST":
        values = {"enabled": request.POST.get("enabled") == "1", "title": request.POST.get("title", "").strip(),
                  "body": request.POST.get("body", "").replace("\r\n", "\n").strip()}
        for field, limit in (("title", welcome.TITLE_MAX), ("body", welcome.BODY_MAX)):
            if not values[field]:
                errors[field] = t["welcome_empty"]
            elif len(values[field]) > limit:
                errors[field] = t["too_long"].format(n=ctx["fmt"].n(limit))
        if not errors:
            changed = welcome.change(admin, ip=client_ip(request), **values)
            here = reverse("adminweb:welcome")
            return _done(request, here, t["welcome_saved"]) if changed else _done(request, here, t["settings_same"], "warn")
    ctx.update(kind="welcome", values=values, errors=errors, title_max=welcome.TITLE_MAX, body_max=welcome.BODY_MAX)
    return render(request, "adminweb/welcome.html", ctx, status=400 if errors else 200)
